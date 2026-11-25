"""채점(정답 체크)용 공통 코드: holdout 프레임 선정, 정답 파일 검증, 채점, 판정자 일치율.

- 정답은 모델과 무관한 형태로 저장한다(공 위치 점·없음·불확실, 선수 박스 목록). 그래서 B2든 이후 학습 모델이든 같은 정답으로 채점한다.
- 화면에 보인 자동 검출(B2 공, 사람 박스)에 누른 판정(맞음/틀림/불확실)도 그대로 남긴다(기록용, B2 버튼 집계).
- 선정 기준: analysis/work/req-label-tool.md 끝 'PM 확정' 절. 프레임 번호는 25fps, 영상 앞에서부터 0번.
"""
from __future__ import annotations

import json
import random
import re
from datetime import datetime, timezone
from pathlib import Path

FPS = 25
W, H = 1280, 720
PROTECTED = ((7500, 7750), (15000, 15250))      # 300–310·600–610초(평가 전용)
DEV_SELECT = (22500, 24000)                      # 900–960초(dev 선택용 valid)
MARGIN = 10 * FPS                                # ±10초
BIN = 120 * FPS                                  # 120초 칸
MIN_GAP = 20 * FPS                               # 고른 프레임 사이 20초 이상
STEP = 5                                         # B2 공 검출이 5프레임마다 있으므로 5의 배수만
SCENES = ('left_goal', 'halfway', 'right_goal', 'unknown')
SCENE_KO = {'left_goal': '왼쪽 골', 'halfway': '하프라인', 'right_goal': '오른쪽 골', 'unknown': '판단 불가'}
RATERS = ('user', 'reviewer', 'dev-test')
VERDICTS = ('correct', 'wrong', 'uncertain')
BALL_STATES = ('visible', 'absent', 'uncertain')
NAME_RE = re.compile(r'^q([1-4])_(\d{6})\.json$')


# ---------------------------------------------------------------- 선정

def excluded_windows(tuning_frames=()):
    """학습·채점 어디에도 겹치면 안 되는 구간(끝 미포함). 보호·dev 선택·tuning 모두 ±10초."""
    win = [(a - MARGIN, b + MARGIN) for a, b in PROTECTED]
    win.append((DEV_SELECT[0] - MARGIN, DEV_SELECT[1] + MARGIN))
    win += [(t - MARGIN, t + MARGIN + 1) for t in tuning_frames]
    return win


def candidates(n_frames, tuning_frames=()):
    """쿼터 하나의 후보 프레임(5의 배수). 처음·끝 10초, 보호·dev·tuning ±10초 제외."""
    win = excluded_windows(tuning_frames)
    lo, hi = MARGIN, n_frames - MARGIN
    return [i for i in range(lo - lo % STEP + (STEP if lo % STEP else 0), hi, STEP)
            if not any(a <= i < b for a, b in win)]


def allocate(counts, total):
    """칸별 후보 수에 비례해 total장을 나눈다(최대 나머지 방식, 동점은 앞 칸)."""
    s = sum(counts)
    raw = [c * total / s for c in counts]
    out = [int(r) for r in raw]
    order = sorted(range(len(counts)), key=lambda k: (-(raw[k] - out[k]), k))
    for k in order[:total - sum(out)]:
        out[k] += 1
    return out


def scene_of_view(view):
    """경기장 맞춤 자료의 화면 시야 다각형(판 좌표 m) → 카메라 방향.
    판 안으로 자른 시야의 무게중심 X: X=0이 화면 오른쪽 골, 길이 95. 시야 없음 → 판단 불가."""
    if not view:
        return 'unknown'
    poly = clip_rect(view, 0, 95, -28, 28)
    if len(poly) < 3:
        return 'unknown'
    a = cx = 0.0
    for (x0, y0), (x1, y1) in zip(poly, poly[1:] + poly[:1]):
        c = x0 * y1 - x1 * y0
        a += c; cx += (x0 + x1) * c
    if abs(a) < 1e-9:
        return 'unknown'
    x = cx / (3 * a)
    return 'right_goal' if x < 95 / 3 else 'left_goal' if x > 95 * 2 / 3 else 'halfway'


def clip_rect(poly, x0, x1, y0, y1):
    """Sutherland–Hodgman: 다각형을 축 정렬 사각형으로 자른다."""
    def clip(pts, inside, inter):
        out = []
        for k, p in enumerate(pts):
            q = pts[k - 1]
            if inside(p):
                if not inside(q):
                    out.append(inter(q, p))
                out.append(p)
            elif inside(q):
                out.append(inter(q, p))
        return out

    def ix(xv):
        return lambda p, q: (xv, p[1] + (q[1] - p[1]) * (xv - p[0]) / (q[0] - p[0]))

    def iy(yv):
        return lambda p, q: (p[0] + (q[0] - p[0]) * (yv - p[1]) / (q[1] - p[1]), yv)
    pts = [tuple(p) for p in poly]
    for inside, inter in ((lambda p: p[0] >= x0, ix(x0)), (lambda p: p[0] <= x1, ix(x1)),
                          (lambda p: p[1] >= y0, iy(y0)), (lambda p: p[1] <= y1, iy(y1))):
        if not pts:
            break
        pts = clip(pts, inside, inter)
    return pts


def select_quarter(cands, scene, n=50, seed=20261120, min_each=8, max_tries=5000):
    """120초 칸 비례 배분 + 칸 안 seed 무작위 + 20초 간격. 왼쪽 골·하프라인·오른쪽 골이 각각 min_each장 이상이 될 때까지
    전체를 다시 뽑는다(시도 번호 기록). scene: frame -> 장면 종류. 모델 출력은 쓰지 않는다."""
    bins = {}
    for i in cands:
        bins.setdefault(i // BIN, []).append(i)
    keys = sorted(bins)
    alloc = allocate([len(bins[k]) for k in keys], n)
    for attempt in range(max_tries):
        rng = random.Random(f'{seed}:{attempt}')
        picks = []
        ok = True
        for k, m in zip(keys, alloc):
            pool = bins[k][:]
            rng.shuffle(pool)
            got = 0
            for i in pool:
                if got == m:
                    break
                if all(abs(i - j) >= MIN_GAP for j in picks):
                    picks.append(i); got += 1
            if got < m:
                ok = False; break
        if not ok:
            continue
        cnt = {s: 0 for s in SCENES}
        for i in picks:
            cnt[scene(i)] += 1
        if all(cnt[s] >= min_each for s in SCENES[:3]):
            return {'attempt': attempt, 'frames': sorted(picks), 'scene_counts': cnt,
                    'bins': [{'bin_s': [k * BIN // FPS, (k + 1) * BIN // FPS], 'candidates': len(bins[k]), 'picked': m}
                             for k, m in zip(keys, alloc)]}
    raise RuntimeError(f'{max_tries}번 다시 뽑아도 장면 조건(각 {min_each}장)을 못 맞춤')


def holdout_ranges(holdout):
    """holdout.json → {쿼터: [(시작, 끝)]} 학습 제외 구간(±10초, 끝 미포함)."""
    out = {}
    for f in holdout['frames']:
        out.setdefault(int(f['quarter']), []).append((f['frame'] - MARGIN, f['frame'] + MARGIN + 1))
    return out


def in_ranges(i, ranges):
    return any(a <= i < b for a, b in ranges)


# ---------------------------------------------------------------- 정답 파일 검증

def _num(v, lo, hi, what):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not (lo <= v <= hi):
        raise ValueError(f'{what} 값이 잘못됐습니다: {v!r}')
    return float(v)


def _bbox(b, what):
    if not isinstance(b, list) or len(b) != 4:
        raise ValueError(f'{what} 박스는 [x0,y0,x1,y1]이어야 합니다.')
    x0, y0, x1, y1 = (_num(b[0], 0, W, what), _num(b[1], 0, H, what), _num(b[2], 0, W, what), _num(b[3], 0, H, what))
    if x1 - x0 < 1 or y1 - y0 < 1:
        raise ValueError(f'{what} 박스 크기가 너무 작습니다.')
    return [round(x0, 1), round(y0, 1), round(x1, 1), round(y1, 1)]


def validate_label(doc, allowed_frames=None):
    """POST 본문 → 저장할 정답 dict. 모르는 키는 버린다. allowed_frames: {(q, frame)} (holdout 밖 거부)."""
    if not isinstance(doc, dict):
        raise ValueError('JSON 객체여야 합니다.')
    q, fr = doc.get('quarter'), doc.get('frame')
    if not isinstance(q, int) or isinstance(q, bool) or q not in (1, 2, 3, 4):
        raise ValueError('quarter는 1–4입니다.')
    if not isinstance(fr, int) or isinstance(fr, bool) or not (0 <= fr < 999999):
        raise ValueError('frame이 잘못됐습니다.')
    if any(a <= fr < b for a, b in PROTECTED):
        raise ValueError('평가 전용 보호 구간 프레임은 저장하지 않습니다.')
    if allowed_frames is not None and (q, fr) not in allowed_frames:
        raise ValueError('holdout.json에 없는 프레임입니다.')
    rater = doc.get('rater')
    if rater not in RATERS:
        raise ValueError(f'rater는 {RATERS} 중 하나입니다.')
    pas = doc.get('pass', 1)
    if pas not in (1, 2):
        raise ValueError('pass는 1(첫 판정) 또는 2(두 번째 판정자)입니다.')
    status = doc.get('status', 'done')
    if status not in ('done', 'skip'):
        raise ValueError('status는 done 또는 skip입니다.')
    note = doc.get('note', '')
    if not isinstance(note, str) or len(note) > 1000:
        raise ValueError('note는 1000자 이하 문자열입니다.')
    if status == 'skip' and not note.strip():
        raise ValueError('채우지 못한 프레임(skip)은 이유(note)를 적어야 합니다.')
    ball = doc.get('ball') or {}
    if not isinstance(ball, dict):
        raise ValueError('ball은 객체입니다.')
    st = ball.get('state')
    if status == 'done' and st not in BALL_STATES:
        raise ValueError('공 상태(보임/없음/불확실)를 고르세요.')
    xy = ball.get('xy')
    if st == 'visible':
        if not isinstance(xy, list) or len(xy) != 2:
            raise ValueError('공이 보이면 위치(xy)가 필요합니다.')
        xy = [round(_num(xy[0], 0, W, '공 x'), 1), round(_num(xy[1], 0, H, '공 y'), 1)]
    else:
        xy = None
    det_v = ball.get('det_verdict')
    if det_v is not None and det_v not in VERDICTS:
        raise ValueError('공 검출 판정이 잘못됐습니다.')
    det_xy = ball.get('det_xy')
    if det_xy is not None:
        det_xy = [round(_num(det_xy[0], 0, W, '검출 공 x'), 1), round(_num(det_xy[1], 0, H, '검출 공 y'), 1)]
    persons = doc.get('persons', [])
    if not isinstance(persons, list) or len(persons) > 300:
        raise ValueError('persons는 300개 이하 목록입니다.')
    out_p = []
    for k, p in enumerate(persons):
        if not isinstance(p, dict):
            raise ValueError('선수 항목은 객체입니다.')
        v = p.get('verdict')
        if v not in VERDICTS + ('added',):
            if status == 'done':
                raise ValueError(f'선수 {k + 1}번 판정이 비어 있습니다.')
            v = None
        det = p.get('det')
        if det is not None and (not isinstance(det, int) or isinstance(det, bool) or det < 0):
            raise ValueError('det 번호가 잘못됐습니다.')
        if v == 'added' and det is not None:
            raise ValueError('추가한 박스에는 det 번호가 없습니다.')
        item = {'det': det, 'verdict': v, 'bbox': _bbox(p.get('bbox'), f'선수 {k + 1}')}
        if isinstance(p.get('score'), (int, float)) and not isinstance(p.get('score'), bool):
            item['score'] = round(float(p['score']), 4)
        out_p.append(item)
    edits = doc.get('edits', [])
    if not isinstance(edits, list) or len(edits) > 500 or not all(isinstance(e, str) and len(e) <= 200 for e in edits):
        raise ValueError('edits는 200자 이하 문자열 목록입니다.')
    return {'schema': 'lollolfc-label/1', 'quarter': q, 'frame': fr, 'time_s': round(fr / FPS, 2), 'pass': pas,
            'rater': rater, 'status': status, 'note': note,
            'ball': {'state': st, 'xy': xy, 'det_verdict': det_v, 'det_xy': det_xy},
            'persons': out_p, 'edits': edits}


def label_path(labels_dir: Path, q, frame, pas=1):
    base = labels_dir if pas == 1 else labels_dir / 'second'
    return base / f'q{q}_{frame:06d}.json'


def save_label(doc, labels_dir: Path, allowed_frames=None, now=None):
    """검증 후 저장. 같은 프레임을 다시 저장하면 이전 파일을 history/에 남긴다(수정 기록)."""
    lab = validate_label(doc, allowed_frames)
    lab['saved_at'] = (now or datetime.now(timezone.utc)).isoformat(timespec='seconds')
    path = label_path(labels_dir, lab['quarter'], lab['frame'], lab['pass'])
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        hist = labels_dir / 'history'
        hist.mkdir(exist_ok=True)
        stamp = re.sub(r'[^0-9]', '', lab['saved_at'])[:14]
        (hist / f'{path.stem}-p{lab["pass"]}-{stamp}.json').write_bytes(path.read_bytes())
        lab['revision'] = int(json.loads(path.read_text(encoding='utf-8')).get('revision', 1)) + 1
    else:
        lab['revision'] = 1
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(lab, ensure_ascii=False, indent=1), encoding='utf-8')
    tmp.replace(path)
    return path, lab


def load_labels(labels_dir: Path, pas=1):
    base = labels_dir if pas == 1 else labels_dir / 'second'
    out = {}
    if base.is_dir():
        for p in sorted(base.iterdir()):
            if NAME_RE.match(p.name):
                d = json.loads(p.read_text(encoding='utf-8'))
                out[(d['quarter'], d['frame'])] = d
    return out


# ---------------------------------------------------------------- 채점

def iou(a, b):
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0])); iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    u = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / u if u > 0 else 0.0


def truth_of(lab):
    """정답 파일 → (공 상태, 공 xy, 확실한 선수 박스, 불확실 선수 박스)."""
    sure = [p['bbox'] for p in lab['persons'] if p['verdict'] in ('correct', 'added')]
    unsure = [p['bbox'] for p in lab['persons'] if p['verdict'] == 'uncertain']
    return lab['ball']['state'], lab['ball']['xy'], sure, unsure


def match_persons(preds, sure, unsure, thr=0.5):
    """점수 높은 예측부터 확실한 정답 박스와 IoU≥thr 탐욕 매칭. 남은 예측이 불확실 박스와 겹치면 '불확실'로 따로 센다."""
    used = set(); tp = fp = unc = 0
    for b in sorted(preds, key=lambda b: -b[4] if len(b) > 4 else 0):
        best, bi = thr, None
        for k, t in enumerate(sure):
            if k not in used:
                v = iou(b, t)
                if v >= best:
                    best, bi = v, k
        if bi is not None:
            used.add(bi); tp += 1
        elif any(iou(b, t) >= thr for t in unsure):
            unc += 1
        else:
            fp += 1
    return tp, fp, len(sure) - len(used), unc


def ratio(a, b):
    return round(a / b, 4) if b else None


def score(labels, dets, ball_thr=0.3, person_thr=0.3, ball_r=12.0, iou_thr=0.5):
    """labels: {(q, f): 정답}, dets: {(q, f): {'ball': [[x, y, score]...], 'persons': [[x0,y0,x1,y1,score]...]}}.
    공: 프레임당 점수 최고 1개(≥ball_thr). 정답 점에서 ball_r px 안이면 맞음. 정답 공 불확실 프레임은 따로 센다."""
    b = dict(tp=0, fp=0, fn=0, tn=0, uncertain_frames=0, uncertain_with_pred=0)
    p = dict(tp=0, fp=0, fn=0, uncertain_preds=0, uncertain_truth=0)
    frames = skipped = missing = 0
    for key, lab in sorted(labels.items()):
        if lab['status'] != 'done':
            skipped += 1; continue
        if key not in dets:
            missing += 1; continue
        frames += 1
        d = dets[key]
        st, xy, sure, unsure = truth_of(lab)
        bp = [c for c in d.get('ball', []) if c[2] >= ball_thr]
        bp = max(bp, key=lambda c: c[2]) if bp else None
        if st == 'uncertain':
            b['uncertain_frames'] += 1; b['uncertain_with_pred'] += bp is not None
        elif st == 'visible':
            if bp and ((bp[0] - xy[0]) ** 2 + (bp[1] - xy[1]) ** 2) ** .5 <= ball_r:
                b['tp'] += 1
            else:
                b['fn'] += 1; b['fp'] += bp is not None
        else:
            b['fp' if bp else 'tn'] += 1
        pp = [c for c in d.get('persons', []) if c[4] >= person_thr]
        tp, fp, fn, unc = match_persons(pp, sure, unsure, iou_thr)
        p['tp'] += tp; p['fp'] += fp; p['fn'] += fn; p['uncertain_preds'] += unc; p['uncertain_truth'] += len(unsure)
    b['precision'] = ratio(b['tp'], b['tp'] + b['fp']); b['recall'] = ratio(b['tp'], b['tp'] + b['fn'])
    p['precision'] = ratio(p['tp'], p['tp'] + p['fp']); p['recall'] = ratio(p['tp'], p['tp'] + p['fn'])
    return {'frames_scored': frames, 'frames_skipped': skipped, 'frames_without_dets': missing,
            'params': {'ball_thr': ball_thr, 'person_thr': person_thr, 'ball_r_px': ball_r, 'iou': iou_thr},
            'ball': b, 'person': p}


def button_counts(labels):
    """화면에 보인 자동 검출에 누른 판정 집계(B2 화면 기준)."""
    out = {'ball': {v: 0 for v in VERDICTS}, 'person': {v: 0 for v in VERDICTS}, 'person_added': 0, 'ball_clicked_new': 0}
    for lab in labels.values():
        if lab['status'] != 'done':
            continue
        if lab['ball']['det_verdict']:
            out['ball'][lab['ball']['det_verdict']] += 1
        if lab['ball']['state'] == 'visible' and lab['ball']['det_verdict'] != 'correct':
            out['ball_clicked_new'] += 1
        for p in lab['persons']:
            if p['verdict'] == 'added':
                out['person_added'] += 1
            elif p['verdict'] in VERDICTS:
                out['person'][p['verdict']] += 1
    return out


def agreement(first, second, ball_r=12.0, iou_thr=0.5):
    """두 판정자가 모두 'done'으로 저장한 프레임의 일치율."""
    keys = sorted(k for k in second if k in first and first[k]['status'] == second[k]['status'] == 'done')
    st_same = xy_same = both_vis = 0; f1s = []; det_same = det_n = 0
    for k in keys:
        a, b = first[k], second[k]
        st_same += a['ball']['state'] == b['ball']['state']
        if a['ball']['state'] == b['ball']['state'] == 'visible':
            both_vis += 1
            xy_same += ((a['ball']['xy'][0] - b['ball']['xy'][0]) ** 2 + (a['ball']['xy'][1] - b['ball']['xy'][1]) ** 2) ** .5 <= ball_r
        sa = [p['bbox'] + [1] for p in a['persons'] if p['verdict'] in ('correct', 'added')]
        sb = [p['bbox'] for p in b['persons'] if p['verdict'] in ('correct', 'added')]
        tp, fp, fn, _ = match_persons(sa, sb, [], iou_thr)
        f1s.append(2 * tp / (2 * tp + fp + fn) if (tp + fp + fn) else 1.0)
        va = {p['det']: p['verdict'] for p in a['persons'] if p['det'] is not None}
        for p in b['persons']:
            if p['det'] is not None and p['det'] in va:
                det_n += 1; det_same += va[p['det']] == p['verdict']
    return {'frames': len(keys), 'ball_state_agree': ratio(st_same, len(keys)),
            'ball_xy_agree_when_both_visible': ratio(xy_same, both_vis),
            'person_box_f1_mean': round(sum(f1s) / len(f1s), 4) if f1s else None,
            'person_verdict_agree': ratio(det_same, det_n)}
