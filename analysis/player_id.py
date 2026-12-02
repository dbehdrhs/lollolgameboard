"""#34 선수 자동 식별 — 기준 측정(1회차).

baseline Q...  쿼터마다 지금 추적기(기본: IoU max_lost 10, 확장: iou+dist max_lost 25)로 사람 트랙을 다시 만들고 잰다.
  - 트랙 수, 길이(초), 분당 새 트랙 수
  - ID 끊김 대리 지표(restart_proxy): 끊긴 트랙 마지막 위치 근처(카메라 보정 30 px)에서 0.6초 안에 새 트랙이 시작한 수
  - 판독 가능 후보 표본: 상자 높이 ≥ LEGIBLE_H px이고 다른 사람 상자와 IoU < OVERLAP_MAX(가림 아님)
  - 번호를 붙일 수 있는 상한: 판독 가능 표본이 MIN_VOTES개 이상인 트랙이 차지하는 사람-프레임 비율
    (번호를 읽을 수 있어도 트랙이 끊기면 그 뒤로는 이어지지 않는다)
  → analysis/work/issue34/baseline-q{Q}.json
홀드아웃 ±10초·보호 구간은 측정에서 빼지 않는다(튜닝이 아니라 현황 측정). 튜닝·판독 실험 때는 뺀다.
"""
from __future__ import annotations

import json
import math
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from analysis.board_export import load_chunks, EXT_TRACKER  # noqa: E402
from analysis.track import Tracker, iou, restart_proxy  # noqa: E402

OUT = ROOT / 'analysis/work/issue34'
FPS = 25.0
LEGIBLE_H, OVERLAP_MAX, MIN_VOTES, MIN_SCORE = 100.0, 0.1, 3, 0.3


def frames_of(q):
    fr = load_chunks(ROOT / f'analysis/work/full/q{q}/persons')
    for f in fr:
        f['persons'] = [dict(c) for c in f['modes']['full']['candidates'] if c['raw_class'] == 'person']
    return fr


def run_tracker(fr, **kw):
    tr = Tracker('person', **kw)
    for f in fr:
        tr.step(f['index'], [dict(d) for d in f['persons']], f.get('motion') or {})
    return tr.close(), tr


def legible(det, others):
    b = det['bbox_px']
    if b[3] - b[1] < LEGIBLE_H or det['score'] < MIN_SCORE:
        return False
    return all(iou(b, o['bbox_px']) < OVERLAP_MAX for o in others if o['bbox_px'] != b)   # 자기 자신(같은 좌표)은 뺀다(트랙은 복사본을 들고 있다)


def measure(fr, tracks, label):
    motions = {f['index']: f.get('motion') or {} for f in fr}
    by_frame = {f['index']: f['persons'] for f in fr}
    minutes = len(fr) / FPS / 60
    lens = sorted((t['last'] - t['start'] + 1) / FPS for t in tracks)
    proxy = restart_proxy(tracks, motions)
    leg = Counter(); pf = Counter()
    for t in tracks:
        for fi, d in zip(t['frames'], t['dets']):
            if d['score'] < MIN_SCORE:
                continue
            pf[t['id']] += 1
            # 같은 프레임 원 검출 목록에서 이 상자와 같은 것을 찾아 겹침을 본다
            if legible(d, by_frame.get(fi, [])):
                leg[t['id']] += 1
    total_pf = sum(pf.values())
    voted = {k for k, v in leg.items() if v >= MIN_VOTES}
    n = len(lens)
    return {'tracker': label, 'tracks': n, 'tracks_per_min': round(n / minutes, 1),
            'len_s_median': round(lens[n // 2], 2), 'len_s_p90': round(lens[int(n * .9)], 2),
            'restart_proxy': proxy, 'restart_proxy_per_min': round(proxy / minutes, 1),
            'end_reasons': dict(Counter(t['end_reason'] for t in tracks)),
            'legible_samples': sum(leg.values()), 'tracks_with_legible': len(leg), 'tracks_with_votes_ge_min': len(voted),
            'person_frames': total_pf, 'person_frames_in_voted_tracks': sum(pf[k] for k in voted),
            'identity_coverage_upper_bound': round(sum(pf[k] for k in voted) / max(1, total_pf), 3)}


def baseline(qs):
    OUT.mkdir(parents=True, exist_ok=True)
    for q in qs:
        fr = frames_of(q)
        res = {'quarter': q, 'frames': len(fr), 'minutes': round(len(fr) / FPS / 60, 1),
               'rule': {'legible_h_px': LEGIBLE_H, 'overlap_iou_max': OVERLAP_MAX, 'min_votes': MIN_VOTES, 'min_score': MIN_SCORE}}
        for label, kw in (('base', {}), ('ext', EXT_TRACKER)):
            tracks, _ = run_tracker(fr, **kw)
            res[label] = measure(fr, tracks, label)
            print(q, json.dumps(res[label], ensure_ascii=False), flush=True)
        (OUT / f'baseline-q{q}.json').write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding='utf-8')


# ---------------------------------------------------------------------------
# 앱 자료(1회차, PM 결정 댓글: 영상 픽셀 박스·영상↔경기장 변환을 새 파일로 먼저): app/auto-v5/players-q{Q}.json
# 기존 auto·field·balltrack·teams 자료(md5)는 바꾸지 않는다.
# - 트랙 키 = 앱이 이미 쓰는 키(auto-board의 'coord_seg:id', field-qN·teams-qN과 같음). 작전판·팀 색·영상 표시가 같은 선수를 가리킨다.
#   (확장 추적기는 끊김이 적지만 키가 달라 작전판·팀 자료와 이어지지 않는다. 이번 회차에는 쓰지 않는다.)
# - 픽셀 박스 = auto-board 사람(src det)을 같은 프레임 원 검출(analysis/work/full/qN/persons)과 점수로 짝지어 찾은 bbox_px(1280×720).
# - 표본 = 5프레임(0.2초)마다 [프레임, x0, y0, x1, y1, 겹침, 판X, 판Y, 지면X, 지면Y].
#     겹침 = 다른 사람 상자와 IoU 최대값(가림·경합 신호). 판X·Y = field-qN과 같은 판 좌표 m(거리 표시용, 보정 의심·대응 없음이면 null).
#     지면X·Y = 카메라 모델의 지면 좌표 m(판 좌표의 y 보정 전). 아래 호모그래피로 영상에 다시 그릴 때 쓴다.
# - 변환 h = {프레임: [9]} 지면 → 영상(1280×720) 3×3 호모그래피(행 우선). 5프레임마다, 카메라 모델 격자 점으로 맞추고
#   되투영 오차 중앙값 ≤ H_ERR_PX일 때만 둔다. sus = 보정 의심 표본 프레임 목록(이때 거리·원근 링을 쓰지 않는다).
# - 신원은 만들지 않는다: number·position = null, status = 'unconfirmed'(판독·명단·사람 보정이 채운다).
SAMPLE = 5
H_ERR_PX = 3.0


def ground_mapper(q, hdr):
    """BD.mapper와 같은 대응이지만 판 y 보정(y_map) 전의 지면 좌표 m를 돌려준다."""
    from analysis import ball_data as BD
    from analysis.field_export import ground
    mp = json.loads((ROOT / 'analysis/work/field' / BD.MAPS[q]).read_text(encoding='utf-8'))
    anc = {int(k): (v['cam'] if 'cam' in v else {'Hg': v['Hg']}) for k, v in mp['anchors'].items()}
    fr = {int(k): v for k, v in mp['frames'].items() if v.get('a') is not None}

    def f(i, p):
        r = fr.get(i)
        return None if not r else ground(anc[r['a']], r['T'], p)
    return f


def fit_h(i, gmap):
    """지면 → 영상 호모그래피(DLT). 격자 점을 지면으로 보내 짝을 만든다. (H 9개, 오차 중앙값) 또는 None."""
    src, dst = [], []
    for y in (260, 340, 420, 500, 580, 660, 715):
        for x in (20, 230, 440, 640, 840, 1050, 1260):
            g = gmap(i, (x, y))
            if g is not None:
                src.append(g); dst.append((x, y))
    if len(src) < 8:
        return None
    # h33 = 1로 두고 8개 미지수 최소제곱(정규방정식 + 가우스 소거, numpy 없이). 조건수를 낮추려고 지면 /100, 화면 /1000으로 정규화한다.
    A, bvec = [], []
    for (X, Y), (u, v) in zip(src, dst):
        X, Y, u, v = X / 100, Y / 100, u / 1000, v / 1000
        A.append([X, Y, 1, 0, 0, 0, -u * X, -u * Y]); bvec.append(u)
        A.append([0, 0, 0, X, Y, 1, -v * X, -v * Y]); bvec.append(v)
    n = 8
    M = [[sum(r[a] * r[b] for r in A) for b in range(n)] + [sum(r[a] * y for r, y in zip(A, bvec))] for a in range(n)]
    for c in range(n):
        piv = max(range(c, n), key=lambda r: abs(M[r][c]))
        if abs(M[piv][c]) < 1e-12:
            return None
        M[c], M[piv] = M[piv], M[c]
        for r in range(n):
            if r != c:
                k = M[r][c] / M[c][c]
                M[r] = [x - k * y for x, y in zip(M[r], M[c])]
    hn = [M[r][n] / M[r][r] for r in range(n)] + [1.0]
    # 정규화 풀기: H = diag(1000,1000,1) · Hn · diag(0.01,0.01,1)
    h = [hn[0] * 10, hn[1] * 10, hn[2] * 1000, hn[3] * 10, hn[4] * 10, hn[5] * 1000, hn[6] * 0.01, hn[7] * 0.01, 1.0]
    H = [h[0:3], h[3:6], h[6:9]]
    err = []
    for (X, Y), (u, v) in zip(src, dst):
        w = H[2][0] * X + H[2][1] * Y + 1
        err.append(math.hypot((H[0][0] * X + H[0][1] * Y + H[0][2]) / w - u, (H[1][0] * X + H[1][1] * Y + H[1][2]) / w - v))
    err.sort()
    return [round(v, 9) for v in h], err[len(err) // 2]


def export(qs):
    from analysis import ball_data as BD
    import glob
    import hashlib
    import time
    out_dir = ROOT / 'app/auto-v5'
    rep = {}
    for q in qs:
        fr = {f['index']: f['persons'] for f in frames_of(q)}
        teams = json.loads((ROOT / f'app/auto/teams-q{q}.json').read_text(encoding='utf-8'))['teams']
        # 판 좌표(field-qN): (프레임, 키) → (X, Y)
        board = {}
        for fn in sorted(glob.glob(str(ROOT / f'app/auto-v5/field-q{q}-*.json'))):
            for f in json.loads(Path(fn).read_text(encoding='utf-8'))['frames']:
                for o in f['o']:
                    if o.get('k') == 'p' and o.get('key'):
                        board[(f['i'], o['key'])] = (o['X'], o['Y'], f.get('sus', 0))
        _, hdr = BD.app_frames(q)
        gmap = ground_mapper(q, hdr)
        tracks, matched, unmatched = {}, 0, 0
        for fn in sorted(glob.glob(str(ROOT / f'app/auto/auto-q{q}-full-*.json'))):
            for seg in json.loads(Path(fn).read_text(encoding='utf-8'))['segments']:
                cs = seg['coord_seg']
                for f in seg['frames']:
                    i = f['i']
                    if i % SAMPLE:
                        continue
                    dets = fr.get(i, [])
                    for o in f['o']:
                        if o.get('k') != 'p' or o.get('src') != 'det' or o.get('id') is None:
                            continue
                        cand = [d for d in dets if abs(d['score'] - o['s']) < 6e-4]
                        if len(cand) != 1:
                            unmatched += 1; continue
                        matched += 1
                        bb = cand[0]['bbox_px']
                        occ = max([iou(bb, d['bbox_px']) for d in dets if d is not cand[0] and d['score'] >= MIN_SCORE] or [0.0])
                        key = f'{cs}:{o["id"]}'
                        bx = board.get((i, key))
                        g = gmap(i, ((bb[0] + bb[2]) / 2, bb[3]))
                        tracks.setdefault(key, []).append([i, round(bb[0], 1), round(bb[1], 1), round(bb[2], 1), round(bb[3], 1), round(occ, 2),
                                                           None if not bx or bx[2] else bx[0], None if not bx or bx[2] else bx[1],
                                                           None if g is None else round(g[0], 2), None if g is None else round(g[1], 2)])
        sus = sorted({i for (i, _), v in board.items() if v[2]})
        frames_with_people = sorted({r[0] for v in tracks.values() for r in v})
        hs, herr = {}, []
        for i in frames_with_people:
            r = fit_h(i, gmap)
            if r and r[1] <= H_ERR_PX:
                hs[str(i)] = r[0]; herr.append(r[1])
        rows = []
        for key, smp in tracks.items():
            smp.sort()
            t = teams.get(key) or {}
            rows.append({'key': key, 'team': t.get('team', 'unknown'), 'team_guess': t.get('guess'), 'team_conf': t.get('conf'),
                         'start': smp[0][0], 'end': smp[-1][0], 'number': None, 'position': None, 'status': 'unconfirmed', 's': smp})
        doc = {'schema': 'lollolfc-players/1', 'quarter': q, 'generated': time.strftime('%Y-%m-%d'), 'issue': 'GitHub #34 (round 1)',
               'label': 'EXPERIMENT: player tracks for the video overlay. key = the app track key (auto-board coord_seg:id, same as field-qN/teams-qN), '
                        'a temporary tracker id, NOT a jersey number. team = automatic color estimate from teams-qN (not human judgment). '
                        'number/position are not generated: null + status unconfirmed until read from video, given by a roster or fixed by a person.',
               'sample_every_frames': SAMPLE, 'image_size': [1280, 720],
               'columns': ['frame', 'x0', 'y0', 'x1', 'y1', 'max_iou_with_other_person', 'board_X_m', 'board_Y_m', 'ground_X_m', 'ground_Y_m'],
               'h_note': f'ground(m) -> image(px) homography per sampled frame (row-major 3x3), fitted to the camera model; kept when median reprojection error <= {H_ERR_PX} px',
               'h': hs, 'sus_frames': sus, 'tracks': rows}
        pth = out_dir / f'players-q{q}.json'
        pth.write_text(json.dumps(doc, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
        herr.sort()
        rep[q] = {'tracks': len(rows), 'samples': sum(len(r['s']) for r in rows), 'matched': matched, 'unmatched': unmatched,
                  'h_frames': len(hs), 'h_err_median_px': round(herr[len(herr) // 2], 2) if herr else None, 'frames_with_people': len(frames_with_people),
                  'teams': dict(Counter(r['team'] for r in rows)), 'bytes': pth.stat().st_size, 'md5': hashlib.md5(pth.read_bytes()).hexdigest()}
        print(q, rep[q], flush=True)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / 'export.json').write_text(json.dumps(rep, indent=1), encoding='utf-8')


# #34 포지션 추정(관측만, docs/research/player-id-34.md 10절, 계산 전에 고정). players-q{Q}.json에 position·position_source·position_conf를 적는다.
POS_MIN_SAMPLES, POS_T, POS_CONF, DIR_MIN, TEAM_MIN, BOX = 10, 6.0, 0.6, 0.6, 4, 16.5


def _median(v):
    v = sorted(v); n = len(v)
    return (v[(n - 1) // 2] + v[n // 2]) / 2


def positions(qs, write=True):
    import glob
    rep = {}
    for q in qs:
        path = ROOT / f'app/auto-v5/players-q{q}.json'
        doc = json.loads(path.read_text(encoding='utf-8'))
        L = json.loads(Path(sorted(glob.glob(str(ROOT / f'app/auto-v5/field-q{q}-*.json')))[0]).read_text(encoding='utf-8'))['dims_assumed']['length']
        sus = set(doc.get('sus_frames', []))
        by_frame = {}   # 프레임 → [(추적, 팀, X)]
        for t in doc['tracks']:
            for s in t['s']:
                if s[8] is None or s[0] in sus:
                    continue
                by_frame.setdefault(s[0], []).append((t['key'], t['team'], s[8]))
        # 1. 팀별 지키는 골문: 낮은 X 비교와 높은 X 비교의 표
        votes = {'team1_low': 0, 'team2_low': 0}
        for f, ps in by_frame.items():
            a = [x for _, tm, x in ps if tm == 'team1']; b = [x for _, tm, x in ps if tm == 'team2']
            if len(a) < TEAM_MIN or len(b) < TEAM_MIN:
                continue
            if min(a) != min(b):
                votes['team1_low' if min(a) < min(b) else 'team2_low'] += 1
            if max(a) != max(b):
                votes['team2_low' if max(a) > max(b) else 'team1_low'] += 1
        tot = sum(votes.values()); major = max(votes, key=votes.get) if tot else None
        share = votes[major] / tot if tot else 0
        low = None if share < DIR_MIN else ('team1' if major == 'team1_low' else 'team2')
        depth_of = (lambda team, x: x if team == low else L - x) if low else None
        # 2·3. 바깥 선수
        rel = {}
        if low:
            for f, ps in by_frame.items():
                for team in ('team1', 'team2'):
                    mates = [(k, depth_of(team, x)) for k, tm, x in ps if tm == team]
                    if len(mates) < TEAM_MIN:
                        continue
                    med = _median([d for _, d in mates])
                    for k, d in mates:
                        rel.setdefault(k, []).append(d - med)
        cls = lambda v: 'DF' if v < -POS_T else 'FW' if v > POS_T else 'MF'
        out = {'GK': 0, 'DF': 0, 'MF': 0, 'FW': 0}; confs = []; eligible = 0; dropped_conf = 0
        for t in doc['tracks']:
            for k in ('position', 'position_source', 'position_conf'):
                if k == 'position':
                    t[k] = None
                else:
                    t.pop(k, None)
            if t['team'] in ('team1', 'team2'):
                r = rel.get(t['key'], [])
                if len(r) < POS_MIN_SAMPLES:
                    continue
                eligible += 1
                g = cls(sum(r) / len(r)); c = sum(1 for v in r if cls(v) == g) / len(r)
                if c < POS_CONF:
                    dropped_conf += 1
                    continue
            elif t['team'] == 'gk':
                xs = [s[8] for s in t['s'] if s[8] is not None and s[0] not in sus]
                if len(xs) < POS_MIN_SAMPLES:
                    continue
                eligible += 1
                ds = [min(x, L - x) for x in xs]
                if _median(ds) > BOX:
                    continue
                g, c = 'GK', sum(1 for d in ds if d <= BOX) / len(ds)
            else:
                continue
            t['position'], t['position_source'], t['position_conf'] = g, 'observed', round(c, 2)
            out[g] += 1; confs.append(c)
        confs.sort()
        rep[q] = {'direction_votes': votes, 'direction_share': round(share, 3), 'defends_low_x': low, 'pitch_length': L,
                  'eligible_tracks': eligible, 'estimated': sum(out.values()), 'by_position': out, 'dropped_low_conf': dropped_conf,
                  'conf_quartiles': [round(confs[int(p * (len(confs) - 1))], 2) for p in (0, .25, .5, .75, 1)] if confs else None}
        doc['position_note'] = ('position = observed estimate (docs/research/player-id-34.md section 10): relative depth to visible teammates on the ground model, '
                                'GK from gk-colour tracks inside the box. Accuracy NOT verified. A human fix overrides it.')
        if write:
            path.write_text(json.dumps(doc, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
    print(json.dumps(rep, ensure_ascii=False))
    return rep


# ---- #34 등번호 판독 규칙 2판(docs/research/player-id-34.md 8절, 11절 P2 확인 뒤 PM 12-02 09:33Z 결정으로 앱 자료에 넣음) ----
# 입력: analysis/work/issue34/reads-q{Q}.json(표본별 판독, analysis/work/train/jersey_read.py · PARSeq 숫자, 1판 규칙으로 고정한 표본)
# '1' 판독(글자 확률 ≥0.8)만 영상에서 몸통을 다시 잘라 줄무늬·가장자리 거르기를 한다(CPU, opencv 필요 → 학습 venv로 실행).
# 결과: players-q{Q}.json 트랙의 number·number_source('ocr')·number_conf·number_rule·number_votes, 번호를 낸 트랙은 status 'estimated'.
# 정확도: 사람 확인 P2에서 판정 가능한 10개 모두 맞음(표본 작음). 실험 기능(기본 꺼짐)에서만 보인다.
P2D, P1D, P1 = 0.5, 0.6, 0.8                          # 8.1 한 장 기준(두 자리, 한 자리, '1')
ONE_MIN_READS, ONE_SPAN_F, ONE_MEAN_P = 3, 25, 0.8    # 8.2-3 '1'로 정하려면


def torso(img, bb):
    """jersey_read.py와 같은 몸통 자르기(원본 조각만 쓴다)."""
    x0, y0, x1, y1 = bb; w, h = x1 - x0, y1 - y0
    a, b = int(max(0, x0 + 0.18 * w)), int(min(1280, x1 - 0.18 * w))
    c, d = int(max(0, y0 + 0.12 * h)), int(min(720, y0 + 0.55 * h))
    crop = img[c:d, a:b]
    return crop if crop.size else None


def strokes(crop):
    """8.1 줄무늬·가장자리 거르기. 반환: (통과?, 이유)"""
    import cv2
    g = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
    h, w = g.shape
    best = None
    for inv in (False, True):
        _, b = cv2.threshold(g, 0, 255, (cv2.THRESH_BINARY_INV if inv else cv2.THRESH_BINARY) + cv2.THRESH_OTSU)
        frac = (b > 0).mean()
        if best is None or frac < best[0]:
            best = (frac, b)
    n, _, st, cent = cv2.connectedComponentsWithStats(best[1], 8)
    tall = [i for i in range(1, n) if st[i, cv2.CC_STAT_HEIGHT] >= 0.4 * h and st[i, cv2.CC_STAT_WIDTH] <= 0.25 * w]
    if not tall:
        return False, 'no_stroke'
    if len(tall) >= 2:
        return False, 'stripes'
    cx = cent[tall[0]][0] / w
    return (False, 'edge') if cx < 0.15 or cx > 0.85 else (True, 'ok')


def read_valid(r, one_ok):
    """8.1 한 장이 유효한가. one_ok: '1' 판독이 줄무늬 거르기를 통과했는가."""
    t = r['text']
    if not t or len(t) > 2 or not t.isdigit():
        return False
    if len(t) == 2:
        return r['pmin'] >= P2D
    if t != '1':
        return r['pmin'] >= P1D
    return r['pmin'] >= P1 and one_ok


def vote_v2(reads):
    """8.2 트랙 투표. reads: 유효한 판독만(dict: text, f, pmin)."""
    if not reads:
        return {'status': 'none', 'valid': 0}
    nums = [int(r['text']) for r in reads]
    two = Counter(n for n in nums if n >= 10)
    if two:
        top, k = two.most_common(1)[0]
        if k >= 2 and k >= sum(two.values()) / 2:
            digits = set(str(top))
            partial = sum(1 for n in nums if n < 10 and str(n) in digits)
            return {'status': 'estimated', 'number': top, 'conf': round(k / max(1, len(nums) - partial), 2), 'valid': len(nums), 'votes': dict(Counter(nums)), 'rule': 'two_digit_first'}
    c = Counter(nums)
    top, k = c.most_common(1)[0]
    if len(nums) == 1:
        return {'status': 'unconfirmed_single', 'valid': 1, 'top': top}
    if k / len(nums) < 2 / 3:
        return {'status': 'unconfirmed_conflict', 'valid': len(nums), 'votes': dict(c)}
    if top == 1:
        fs = sorted({r['f'] for r in reads})
        if not (len(fs) >= ONE_MIN_READS and fs[-1] - fs[0] >= ONE_SPAN_F and sum(r['pmin'] for r in reads) / len(reads) >= ONE_MEAN_P):
            return {'status': 'unconfirmed_one_weak', 'valid': len(nums), 'votes': dict(c)}
    return {'status': 'estimated', 'number': top, 'conf': round(k / len(nums), 2), 'valid': len(nums), 'votes': dict(c), 'rule': 'majority'}


def one_filter(q, reads):
    """'1' 판독(글자 확률 ≥0.8)의 줄무늬 거르기 결과 {(key, f, bb): 통과?}. 영상은 읽기만 한다."""
    import cv2
    import glob
    need = {}
    for r in reads:
        if r['text'] == '1' and r['pmin'] >= P1:
            need.setdefault(r['f'], []).append(r)
    res = {}
    if not need:
        return res
    cap = cv2.VideoCapture(glob.glob(str(ROOT / 'video' / f'*{q}Q*.mp4'))[0])
    i, last = 0, max(need)
    while i <= last:
        if not cap.grab():
            break
        if i in need:
            img = cap.retrieve()[1]
            for r in need[i]:
                crop = torso(img, r['bb'])
                res[(r['key'], r['f'], tuple(r['bb']))] = strokes(crop)[0] if crop is not None else False
        i += 1
    cap.release()
    return res


def numbers(qs, write=True):
    rep = {}
    for q in qs:
        src = OUT / f'reads-q{q}.json'
        path = ROOT / f'app/auto-v5/players-q{q}.json'
        if not src.exists():
            rep[q] = {'skipped': f'no {src.name} (run analysis/work/train/jersey_read.py {q} first)'}
            continue
        reads = json.loads(src.read_text(encoding='utf-8'))['reads']
        ok1 = one_filter(q, reads)
        by = {}
        for r in reads:
            if read_valid(r, ok1.get((r['key'], r['f'], tuple(r['bb'])), False)):
                by.setdefault(r['key'], []).append(r)
        doc = json.loads(path.read_text(encoding='utf-8'))
        st = Counter()
        nums = Counter()
        for t in doc['tracks']:
            for k in ('number_source', 'number_conf', 'number_rule', 'number_votes'):
                t.pop(k, None)
            t['number'] = None
            if t.get('status') == 'estimated':
                t['status'] = 'unconfirmed'
            v = vote_v2(by.get(t['key'], []))
            st[v['status']] += 1
            if v['status'] == 'estimated':
                t.update(number=v['number'], status='estimated', number_source='ocr', number_conf=v['conf'], number_rule='v2-' + v['rule'], number_votes=v['votes'])
                nums[v['number']] += 1
        doc['number_note'] = ('number = jersey read, rule v2 (docs/research/player-id-34.md sections 8 and 11): status estimated, source ocr. '
                              'Human check P2: 10/10 correct where judgeable (small sample). Reads skip holdout and protected ranges. A human fix overrides it.')
        rep[q] = {'reads': len(reads), 'valid_reads': sum(len(v) for v in by.values()), 'one_reads_checked': len(ok1), 'one_reads_passed': sum(ok1.values()),
                  'track_status': dict(st), 'numbers': dict(nums.most_common())}
        if write:
            path.write_text(json.dumps(doc, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
    print(json.dumps(rep, ensure_ascii=False))
    return rep


if __name__ == '__main__':
    if sys.argv[1] == 'baseline':
        baseline([int(x) for x in sys.argv[2:]] or [1, 3])
    elif sys.argv[1] == 'positions':
        positions([int(x) for x in sys.argv[2:] if x != '--dry'] or [1, 2, 3, 4], write='--dry' not in sys.argv)
    elif sys.argv[1] == 'numbers':
        numbers([int(x) for x in sys.argv[2:] if x != '--dry'] or [1, 2, 3, 4], write='--dry' not in sys.argv)
    elif sys.argv[1] == 'export':
        export([int(x) for x in sys.argv[2:]] or [1, 2, 3, 4])
