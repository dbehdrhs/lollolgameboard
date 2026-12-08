"""작전판 팀 구분(자동 추정) — 작업 qitem-20261117093547-e5b0d49ec7fe0338 1단계.

1) items: 작전판(auto-board-v4)과 똑같이 기본 추적(IoU, max_lost 10)을 다시 돌려 (좌표 구간, 추적 ID)별 박스를 모으고,
   ID마다 상체 색을 잴 표본 프레임을 고른다(점수≥0.6, 키≥30px, 다른 사람과 겹침 없음, 화면 가장자리 아님, 수명에 고르게 최대 5장).
   작전판 JSON의 det 점 ID와 프레임마다 맞는지 확인한다(어긋나면 중단).
2) (브라우저) scripts/analysis_probe.py feats → 표본 박스의 상체 색 특징(frame_probe.js torsoFeat).
3) cluster: 특징(색상 12칸 + 무채색 3칸 비율, 제곱근)으로 k-평균. 큰 두 군집 = 팀1/팀2(크기 순, 어느 쪽이 우리 팀인지는 모름),
   나머지 = 기타(심판·골키퍼 후보). 표본별 가까운 군집으로 ID 단위 다수결, 확신이 낮으면 '불명'.
결과: app/auto/teams-q{n}.json (기존 auto-*.json은 바꾸지 않는다). 모두 '자동 추정', 사람 판정 아님.

numpy 없이 표준 라이브러리만 쓴다.
"""
from __future__ import annotations

import argparse
import json
import math
import random
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from analysis.board_export import PERSON_MIN, load_chunks, segments  # noqa: E402
from analysis.track import Tracker, iou  # noqa: E402

W, H = 1280, 720
SAMPLE_MIN_SCORE, SAMPLE_MIN_H, SAMPLES_PER_TRACK, MIN_DET = 0.6, 30.0, 5, 10
PROTECTED = ((7500, 7750), (15000, 15250))
MATCH = None   # #64 원스FC 밖 경기 id(--match): 검출 analysis/work/full/<id>/qN, 작전판 app/auto/<id>/. 평가 보호 구간·원스FC 팀 이름 없음


def full_dir(quarter):
    return ROOT / (f'analysis/work/full/{MATCH}/q{quarter}' if MATCH else f'analysis/work/full/q{quarter}')


def board_dir():
    return ROOT / 'app/auto' / MATCH if MATCH else ROOT / 'app/auto'
SCHEMA = 'lollolfc-auto-teams/1'


def replay(quarter):
    """(좌표 구간 번호, ID) → [(frame, bbox, score)], 프레임별 사람 박스 전체, 프레임별 det ID 집합."""
    frames = load_chunks(full_dir(quarter) / 'persons')
    motions = {f['index']: {**f['motion'], 'histL1': f['motion'].get('histL1', 0)} for f in frames if f.get('motion')}
    tracks, boxes_by_frame, ids_by_frame, seg_start = {}, {}, {}, {}
    for seg_no, (seg_frames, _) in enumerate(segments(frames, motions)):
        seg_start[seg_no] = seg_frames[0]['index']
        tr = Tracker('person')
        for k, f in enumerate(seg_frames):
            persons = [dict(c) for c in f['modes']['full']['candidates'] if c['raw_class'] == 'person']
            tr.step(f['index'], persons, motions.get(f['index']) if k else None)
            boxes_by_frame[f['index']] = [c['bbox_px'] for c in persons if c['score'] >= PERSON_MIN]
            ids = set()
            for c in persons:
                if c['score'] >= PERSON_MIN:
                    ids.add(c.get('track_id'))
                    if c.get('track_id') is not None:
                        tracks.setdefault((seg_no, c['track_id']), []).append((f['index'], c['bbox_px'], c['score']))
            ids_by_frame[f['index']] = ids
    return tracks, boxes_by_frame, ids_by_frame, seg_start


def check_against_board(quarter, ids_by_frame):
    """작전판 JSON(det 점)의 ID 집합과 다시 돌린 추적의 ID 집합이 프레임마다 같은지."""
    idx = json.loads((board_dir() / 'index.json').read_text(encoding='utf-8'))
    bad = checked = 0
    for c in idx['clips']:
        if c['quarter'] != quarter or c.get('kind') != 'full':
            continue
        doc = json.loads((board_dir() / c['file']).read_text(encoding='utf-8'))
        for sg in doc['segments']:
            for fr in sg['frames']:
                got = {o['id'] for o in fr['o'] if o['k'] == 'p' and o['src'] == 'det'}
                checked += 1
                if got != ids_by_frame.get(fr['i']):
                    bad += 1
    return checked, bad


def coord_seg_of(quarter):
    """작전판 JSON 좌표 구간 번호(coord_seg) → 시작 프레임. replay 구간 번호와 같은지 확인용."""
    idx = json.loads((board_dir() / 'index.json').read_text(encoding='utf-8'))
    out = {}
    for c in idx['clips']:
        if c['quarter'] == quarter and c.get('kind') == 'full':
            for sg in json.loads((board_dir() / c['file']).read_text(encoding='utf-8'))['segments']:
                out.setdefault(sg['coord_seg'], sg['coord_start_frame'])
    return out


def pick_samples(dets, boxes_by_frame, n=None):
    n = n or SAMPLES_PER_TRACK
    ok = []
    for fi, b, s in dets:
        if s < SAMPLE_MIN_SCORE or b[3] - b[1] < SAMPLE_MIN_H or b[0] < 2 or b[1] < 2 or b[2] > W - 2 or b[3] > H - 2:
            continue
        if any(a is not b and iou(a, b) > 0.02 for a in boxes_by_frame.get(fi, [])):
            continue
        if not MATCH and any(lo <= fi < hi for lo, hi in PROTECTED):
            continue
        ok.append((fi, b))
    if len(ok) <= n:
        return ok
    return [ok[round(k * (len(ok) - 1) / (n - 1))] for k in range(n)]


def make_items(quarter, out):
    t0 = time.time()
    tracks, boxes_by_frame, ids_by_frame, seg_start = replay(quarter)
    checked, bad = check_against_board(quarter, ids_by_frame)
    board_seg = coord_seg_of(quarter)
    seg_bad = sum(1 for s, f0 in board_seg.items() if seg_start.get(s) != f0)
    if bad or seg_bad:
        raise SystemExit(f'작전판과 다시 돌린 추적이 다르다(ID {bad}/{checked} 프레임, 구간 시작 {seg_bad}/{len(board_seg)}) — 중단')
    per_frame, plan = {}, {}
    for (seg, tid), dets in tracks.items():
        info = {'det': len(dets), 'first': dets[0][0], 'last': dets[-1][0], 'samples': []}
        if len(dets) >= MIN_DET:
            for fi, b in pick_samples(dets, boxes_by_frame):
                per_frame.setdefault(fi, []).append((f'{seg}:{tid}', b))
                info['samples'].append(fi)
        plan[f'{seg}:{tid}'] = info
    items = [{'index': fi, 'boxes': [b for _, b in v], 'keys': [k for k, _ in v]} for fi, v in sorted(per_frame.items())]
    out = Path(out); out.mkdir(parents=True, exist_ok=True)
    (out / f'items-q{quarter}.json').write_text(json.dumps([{'index': it['index'], 'boxes': it['boxes']} for it in items]), encoding='utf-8')
    (out / f'plan-q{quarter}.json').write_text(json.dumps({'quarter': quarter, 'board_id_check': {'frames': checked, 'mismatch': bad},
                                                          'items': [{'index': it['index'], 'keys': it['keys']} for it in items], 'tracks': plan}), encoding='utf-8')
    print(json.dumps({'quarter': quarter, 'tracks': len(tracks), 'tracks_sampled': sum(1 for v in plan.values() if v['samples']),
                      'frames': len(items), 'boxes': sum(len(it['boxes']) for it in items), 'board_id_check': [checked, bad], 'segments': len(board_seg),
                      'seconds': round(time.time() - t0, 1)}))


# ---------- 군집 ----------
def vec(feat):
    return [math.sqrt(x) for x in feat['hist']]


def dist(a, b):
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b)))


def kmeans(xs, ws, k, iters=60, seed=7, restarts=8):
    best = None
    rnd = random.Random(seed)
    for _ in range(restarts):
        cs = [list(xs[rnd.randrange(len(xs))])]
        while len(cs) < k:   # k-means++
            d2 = [min(dist(x, c) ** 2 for c in cs) * w for x, w in zip(xs, ws)]
            r, acc = rnd.random() * sum(d2), 0.0
            for x, d in zip(xs, d2):
                acc += d
                if acc >= r:
                    cs.append(list(x)); break
        for _ in range(iters):
            lab = [min(range(k), key=lambda j: dist(x, cs[j])) for x in xs]
            new = []
            for j in range(k):
                m = [(x, w) for x, w, l in zip(xs, ws, lab) if l == j]
                tw = sum(w for _, w in m)
                new.append([sum(x[d] * w for x, w in m) / tw for d in range(len(xs[0]))] if tw else cs[j])
            if new == cs:
                break
            cs = new
        sse = sum(w * dist(x, cs[l]) ** 2 for x, w, l in zip(xs, ws, lab))
        if best is None or sse < best[0]:
            best = (sse, cs, lab)
    return best


WHITE_SLEEVE = 0.3   # 빨강(team1)으로 판정된 표본이라도 흰색 비율이 이 이상이면 흰 상의 + 빨강 소매로 보고 team2로 센다(dev 표본 12장 중 약 10장, 2026-11-18)


def sleeve_fix(label, x):
    return 'team2' if label == 'team1' and x[14] * x[14] >= WHITE_SLEEVE else label


SPLIT_MARGIN, SPLIT_MIN_RUN = 0.15, 3   # 구간 분리: 표본 여유 0.15 미만은 애매(제외), 같은 판정 연속 3개 이상만 구간으로 인정
GK_RULES = {'yellow': lambda h: h[1] >= 0.35, 'blue': lambda h: h[7] + h[8] >= 0.5 and h[14] < 0.15 and h[0] + h[11] < 0.1}


def gk_color(hist):
    """ID 평균 색 비율(15칸)이 노랑(30–60°) 우세 또는 파랑(210–270°) 우세·흰색 적음이면 그 색 이름. 1Q 대조 이미지에서 노랑·검정, 파랑 상의가 골키퍼로 보였다."""
    for name, rule in GK_RULES.items():
        if rule(hist):
            return name
    return None


def split_runs(seq, first, last, min_run=2):
    """시간순 표본 판정 [(frame, label)] → 팀이 바뀌는 구간 [{from, to, team, n}] 또는 None(나눌 근거 없음).
    서로 다른 라벨의 '연속 min_run개 이상' 묶음이 2개 이상일 때만 나눈다. 1개짜리 튀는 판정은 앞 묶음에 붙인다(잡음).
    경계 = 두 묶음의 마지막·첫 표본 프레임의 가운데. 첫 구간은 ID 첫 프레임부터, 마지막 구간은 ID 마지막 프레임까지."""
    runs = []
    for f, lab in seq:
        if runs and runs[-1]['team'] == lab:
            runs[-1]['n'] += 1; runs[-1]['last'] = f
        else:
            runs.append({'team': lab, 'n': 1, 'first': f, 'last': f})
    solid = [r for r in runs if r['n'] >= min_run]
    if len({r['team'] for r in solid}) < 2:
        return None
    merged = []
    for r in solid:
        if merged and merged[-1]['team'] == r['team']:
            merged[-1]['n'] += r['n']; merged[-1]['last'] = r['last']
        else:
            merged.append(dict(r))
    segs = []
    for i, r in enumerate(merged):
        lo = first if i == 0 else (merged[i - 1]['last'] + r['first']) // 2 + 1
        hi = last if i == len(merged) - 1 else (r['last'] + merged[i + 1]['first']) // 2
        segs.append({'from': lo, 'to': hi, 'team': r['team'], 'n': r['n']})
    return segs


def cluster(quarters, feats_dir, out_dir, k=3, vote_min=0.6, margin_min=0.08, split=False):
    """쿼터를 함께 군집(같은 경기·같은 유니폼). 팀1 = 표본이 더 많은 군집(우리 팀 여부 모름)."""
    tracks, frames_of, spans = {}, {}, {}
    for q in quarters:
        plan = json.loads((Path(feats_dir) / f'plan-q{q}.json').read_text(encoding='utf-8'))
        rows = {r['index']: r for r in json.loads((Path(feats_dir) / f'feats-q{q}.json').read_text(encoding='utf-8'))['rows']}
        for it in plan['items']:
            r = rows.get(it['index'])
            if not r or not r['aligned']:
                continue
            for key, f in zip(it['keys'], r['feats']):
                if f and f['hist'] and f['nonGrass'] >= 0.3:
                    tracks.setdefault((q, key), []).append(vec(f)); frames_of.setdefault((q, key), []).append(it['index'])
        spans.update({(q, key): (v['first'], v['last']) for key, v in plan['tracks'].items()})
        for key in plan['tracks']:
            tracks.setdefault((q, key), [])
    keys = [kk for kk, v in tracks.items() if v]
    xs = [[sum(c) / len(tracks[kk]) for c in zip(*tracks[kk])] for kk in keys]
    ws = [len(tracks[kk]) for kk in keys]
    sse, cs, lab = kmeans(xs, ws, k)
    size = [sum(w for w, l in zip(ws, lab) if l == j) for j in range(k)]
    order = sorted(range(k), key=lambda j: -size[j])
    name = {order[0]: 'team1', order[1]: 'team2', **{j: 'other' for j in order[2:]}}
    # 팀 번호 고정: 빨강 계열 군집이 항상 team1(v1과 같음). 사용자 '우리 팀'·수동 팀 지정의 뜻이 바뀌지 않게 한다.
    _h = lambda j: [v * v for v in cs[j]]
    if (_h(order[1])[0] + _h(order[1])[10] + _h(order[1])[11]) > (_h(order[0])[0] + _h(order[0])[10] + _h(order[0])[11]):
        name[order[0]], name[order[1]] = 'team2', 'team1'
        order[0], order[1] = order[1], order[0]
    teams = {q: {} for q in quarters}
    stats = {'votes': [], 'margins': []}
    for kk, samples in tracks.items():
        q, key = kk
        if not samples:
            teams[q][key] = {'team': 'unknown', 'why': 'no_samples'}
            continue
        votes = {}
        for x in samples:
            j = min(range(k), key=lambda j: dist(x, cs[j]))
            lab_ = sleeve_fix(name[j], x)
            votes[lab_] = votes.get(lab_, 0) + 1
        top, n = max(votes.items(), key=lambda t: t[1])
        ratio = n / len(samples)
        m = [sum(c) / len(samples) for c in zip(*samples)]
        ds = sorted(dist(m, c) for c in cs)
        margin = (ds[1] - ds[0]) / max(1e-9, ds[1] + ds[0])
        stats['votes'].append(ratio); stats['margins'].append(margin)
        conf = round(ratio * min(1.0, margin / 0.3), 3)
        sure = len(samples) >= 2 and ratio >= vote_min and margin >= margin_min
        rec = {'team': top if sure else 'unknown', 'guess': top, 'samples': len(samples), 'vote': round(ratio, 3),
               'margin': round(margin, 3), 'conf': conf, **({} if sure else {'why': 'low_confidence'})}
        gk = gk_color([v * v for v in m])
        if gk and len(samples) >= 2:   # 골키퍼 후보: 양 팀(빨강/흰색)과 다른 단색 상의. 어느 팀 골키퍼인지는 모른다.
            rec.update(team='gk', gk_color=gk, why=None); rec.pop('why')
        if split and len(samples) >= 4:
            # 표본별 판정(골키퍼 색은 표본 단위로도 본다) → 같은 ID 안에서 팀이 바뀌면 시간 구간으로 나눈다
            labs = []
            for f_, x in sorted(zip(frames_of[kk], samples)):
                g_ = gk_color([v * v for v in x])
                if g_:
                    labs.append((f_, 'gk')); continue
                dd = sorted((dist(x, cs[j]), j) for j in range(k))
                if (dd[1][0] - dd[0][0]) / max(1e-9, dd[1][0] + dd[0][0]) < SPLIT_MARGIN:
                    continue                       # 애매한 표본은 구간 판단에서 뺀다
                labs.append((f_, sleeve_fix(name[dd[0][1]], x)))
            segs = split_runs(labs, *spans[kk], min_run=SPLIT_MIN_RUN)
            if segs:
                rec = {**rec, 'team': 'split', 'segments': segs, 'why': 'mixed_split'}
            elif not sure:
                cnt = sorted((sum(1 for _, l in labs if l == t) for t in {l for _, l in labs}), reverse=True)
                if len(cnt) > 1 and cnt[1] / len(labs) >= 0.3:
                    rec['why'] = 'mixed_suspect'
        teams[q][key] = rec
    out = Path(out_dir)
    sep = dist(cs[order[0]], cs[order[1]])
    cname = {j: name[j] if name[j] != 'other' else f'other{n}' for n, j in enumerate(order)}
    centers = {cname[j]: {'size': size[j], 'center_hist': [round(v * v, 4) for v in cs[j]]} for j in order}
    # 팀 이름(사용자 답 2026-11-17: 롤롤FC = 빨강, 분홍 조끼 = 빨강 팀). 중심 색이 빨강 계열인 군집에만 붙인다.
    def reddish(j):
        h = [v * v for v in cs[j]]
        return h[0] + h[10] + h[11] > h[14]
    red = [j for j in order[:2] if reddish(j)]
    names = {}
    if len(red) == 1 and not MATCH:   # 원스FC에서 받은 사용자 답. 다른 경기는 어느 쪽이 롤롤FC인지 모른다
        rt = name[red[0]]; ot = 'team2' if rt == 'team1' else 'team1'
        names = {rt: '롤롤FC(빨강 · 분홍 조끼 포함, 사용자 확인)', ot: '상대(흰색)'}
    for q in quarters:
        doc = {'schema': SCHEMA, 'quarter': q, 'names': names, **({'match': MATCH} if MATCH else {'vest': 'pink vest = red team (user confirmed 2026-11-17)'}), 'key': 'coord_seg:id (baseline tracker id of auto-board-v4)',
               'label': 'automatic estimate, not human judgment; team1/team2 are color clusters (which one is ours is unknown); other = referee/staff/others; gk = goalkeeper candidate by distinct jersey color (yellow/blue; team unknown)',
               'method': f'torso color (12 hue + 3 achromatic bins, grass removed), k-means k={k} over all quarters, per-track majority vote of up to {SAMPLES_PER_TRACK} samples; unknown if vote<{vote_min} or margin<{margin_min} or <2 samples',
               'limit': 'a broken track gets a new id and is classified again; the same person can change team label across ids',
               'centers': centers, 'team_separation': round(sep, 3), 'generated': time.strftime('%Y-%m-%d'),
               'teams': teams[q]}
        (out / f'teams-q{q}.json').write_text(json.dumps(doc, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
    summary = {}
    for q in quarters:
        c = {}
        for v in teams[q].values():
            c[v['team']] = c.get(v['team'], 0) + 1
        summary[q] = c
    def qs(xs):
        xs = sorted(xs)
        return [round(xs[int(p * (len(xs) - 1))], 3) for p in (.1, .25, .5, .75, .9)] if xs else None
    weighted = {}
    for q in quarters:
        plan = json.loads((Path(feats_dir) / f'plan-q{q}.json').read_text(encoding='utf-8'))
        for key, info in plan['tracks'].items():
            t = teams[q].get(key, {}); lab = t.get('team', 'unknown') + ('/' + t['why'] if t.get('why') else '')
            weighted[lab] = weighted.get(lab, 0) + info['det']
    tot = sum(weighted.values())
    reasons = {}
    for q in quarters:
        for t in teams[q].values():
            lab = t['team'] + ('/' + t['why'] if t.get('why') else '')
            reasons[lab] = reasons.get(lab, 0) + 1
    rep = {'k': k, 'sse': round(sse, 3), 'cluster_sizes': {cname[j]: size[j] for j in order},
           'tracks_by_label': reasons, 'det_points_share_by_label': {k2: round(v / tot, 3) for k2, v in sorted(weighted.items())}, 'team_separation': round(sep, 3),
           'vote_ratio_p10_25_50_75_90': qs(stats['votes']), 'margin_p10_25_50_75_90': qs(stats['margins']),
           'vote_ratio_1.0_share': round(sum(1 for v in stats['votes'] if v == 1) / max(1, len(stats['votes'])), 3), 'per_quarter': summary,
           'centers': centers}
    print(json.dumps(rep, ensure_ascii=False, indent=1))
    return rep


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('mode', choices=['items', 'cluster'])
    ap.add_argument('--quarters', default='1,2,3,4')
    ap.add_argument('--work', default=str(ROOT / 'analysis/work/teams'))
    ap.add_argument('--out', default=str(ROOT / 'app/auto'))
    ap.add_argument('--k', type=int, default=3)
    ap.add_argument('--split', action='store_true', help='cluster: ID 안 팀 바뀜을 시간 구간으로 나눈다(v2)')
    ap.add_argument('--match', default=None, help='#64 원스FC 밖 경기 id(analysis/work/full/<id>, app/auto/<id>). --work·--out도 따로 준다')
    ap.add_argument('--samples', type=int, default=SAMPLES_PER_TRACK, help='items: ID당 최대 표본 수')
    a = ap.parse_args()
    qs = [int(x) for x in a.quarters.split(',')]
    globals()['MATCH'] = a.match
    if a.match and (a.work == ap.get_default('work') or a.out == ap.get_default('out')):
        raise SystemExit('--match에는 --work·--out을 따로 준다(원스FC 자료를 덮지 않게)')
    globals()['SAMPLES_PER_TRACK'] = a.samples
    if a.mode == 'items':
        for q in qs:
            make_items(q, a.work)
    else:
        rep = cluster(qs, a.work, a.out, k=a.k, split=a.split)
        Path(a.work, 'cluster-report.json').write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding='utf-8')


if __name__ == '__main__':
    main()
