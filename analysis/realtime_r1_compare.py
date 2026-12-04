"""#56 실시간 R1: 화면 공유 검출(analysis/browser/realtime_r1.mjs 결과)을 같은 장면의 오프라인 원검출과 비교한다.

  python3 -m analysis.realtime_r1_compare analysis/work/tab-capture/<run>/r1.json → 같은 폴더 compare.json

- 기준: 오프라인 1Q 원검출(analysis/work/full/q1/persons: full 모드 매 프레임, ball: sq420 5프레임마다). 같은 모델·같은 후처리다.
- 캡처 프레임의 내용 시각 = 재생기 시각 + δ. δ는 −1.52–+1.00초(0.04초 간격)에서 사람 상자 F1 평균이 가장 큰 값으로 찾는다.
- 지연(재생 시각 → 결과 시각) = 처리 시간 − δ. 결과가 나온 순간의 재생 시각에서 분석한 내용의 시각을 뺀 값이다.
- 위치(m): 발 점(상자 아래 가운데)을 players-q1의 지면→영상 h 역행렬로 지면에 되돌려 비교한다.
"""
import glob
import json
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from analysis.track import iou  # noqa: E402

FPS = 25
PERSON_MIN, BALL_MIN = 0.5, 0.3
DELTAS = [round(0.04 * k, 2) for k in range(-38, 26)]   # −1.52–+1.00초, 0 포함
FULL = ROOT / 'analysis/work/full/q1'


def load_offline(kind, lo, hi):
    out = {}
    for f in sorted(glob.glob(str(FULL / kind / 'chunk_*/detections.json'))):
        a, b = (int(x) for x in Path(f).parent.name.split('_')[1:])
        if b < lo or a > hi:
            continue
        for fr in json.loads(Path(f).read_text(encoding='utf-8'))['frames']:
            if lo <= fr['index'] <= hi:
                out[fr['index']] = next(iter(fr['modes'].values()))['candidates']
    return out


def match(caps, refs, thr=0.5):
    """탐욕 IoU 짝짓기 → (짝 목록, 캡처 수, 기준 수)"""
    pairs, used = [], set()
    for c in sorted(caps, key=lambda c: -c[4]):
        best, bj = thr, None
        for j, r in enumerate(refs):
            if j not in used and iou(c[:4], r) > best:
                best, bj = iou(c[:4], r), j
        if bj is not None:
            used.add(bj)
            pairs.append((c, refs[bj]))
    return pairs


def f1(pairs, nc, nr):
    return 0.0 if nc + nr == 0 else 2 * len(pairs) / (nc + nr)


def inv3(H):
    a, b, c, d, e, f, g, h, i = H
    m = [e * i - f * h, -(b * i - c * h), b * f - c * e, -(d * i - f * g), a * i - c * g, -(a * f - c * d), d * h - e * g, -(a * h - b * g), a * e - b * d]
    return m


def to_ground(Hi, x, y):
    w = Hi[6] * x + Hi[7] * y + Hi[8]
    return ((Hi[0] * x + Hi[1] * y + Hi[2]) / w, (Hi[3] * x + Hi[4] * y + Hi[5]) / w)


def med(xs):
    return round(statistics.median(xs), 3) if xs else None


def pct(xs, p):
    s = sorted(xs)
    return round(s[min(len(s) - 1, int(p * len(s)))], 3) if s else None


def b2t_samples(lo, hi):
    """오프라인 B2t 공(field-q1-* 공 점, 0.2초 표본) → {프레임: (지면 X, 지면 Y) | None}. 보정 없는 프레임은 넣지 않는다."""
    from analysis.quality_report import ground_y
    out = {}
    for f in sorted(glob.glob(str(ROOT / 'app/auto-v5/field-q1-*.json'))):
        d = json.loads(Path(f).read_text(encoding='utf-8'))
        if d['end_frame'] < lo or d['start_frame'] > hi:
            continue
        ym, sh = d.get('y_map'), d.get('y_shift', 0.0)
        for fr in d['frames']:
            if lo <= fr['i'] <= hi and fr['i'] % 5 == 0:
                b = next((o for o in fr['o'] if o['k'] == 'b'), None)
                out[fr['i']] = (b['X'], ground_y(b['Y'], ym, sh)) if b else None
    return out


def ball57(its, delta, b2t, hs, seconds):
    """#57 B4–B7: 공 결과를 오프라인 B2t와 비교(docs/research/realtime-ball-57.md 0.3)"""
    att = [it for it in its if 'b' in it]
    if not att:
        return None
    rows, both_m, cap_shown, off_shown = [], [], 0, 0
    for it in att:
        f = int(round((it['pt'] + delta) * FPS))
        s = f - f % 5 if f % 5 < 3 else f - f % 5 + 5
        if s not in b2t:
            continue
        g = None
        if it['b']:
            H = hs.get(str(s))
            if H:
                g = to_ground(inv3(H), it['b'][0], it['b'][1])
        rows.append((it['pt'] + delta, g))
        cap_shown += it['b'] is not None
        off_shown += b2t[s] is not None
        if g and b2t[s]:
            both_m.append(((g[0] - b2t[s][0]) ** 2 + (g[1] - b2t[s][1]) ** 2) ** 0.5)
    jumps = sum(1 for (ta, ga), (tb, gb) in zip(rows, rows[1:]) if ga and gb and tb > ta
                and ((ga[0] - gb[0]) ** 2 + (ga[1] - gb[1]) ** 2) ** 0.5 / (tb - ta) > 40)
    lat = [it['ms'] / 1000 - delta for it in att]
    n = len(rows)
    return {'attempts': len(att), 'ball_fps': round(len(att) / seconds, 2), 'compared': n,
            'capture_shown': round(cap_shown / n, 3) if n else None, 'b2t_shown': round(off_shown / n, 3) if n else None,
            'shown_diff_pp': round(100 * (cap_shown - off_shown) / n, 1) if n else None,
            'pos_m_median': med(both_m), 'pos_m_p90': pct(both_m, 0.9), 'both': len(both_m),
            'jumps_over_40': jumps, 'jumps_per_min': round(jumps / (seconds / 60), 2),
            'latency_s_median': med(lat), 'latency_s_p90': pct(lat, 0.9)}


def main(path):
    r1 = json.loads(json.loads(Path(path).read_text(encoding='utf-8'))['result']['result']['value'])
    iters = [(p['name'], it) for p in r1['phases'] for it in p['iters']]
    pts = [it['pt'] for _, it in iters]
    lo, hi = int((min(pts) - 2) * FPS), int((max(pts) + 2) * FPS)
    persons = {i: [c['bbox_px'] for c in cs if c['raw_class'] == 'person' and c['score'] >= PERSON_MIN] for i, cs in load_offline('persons', lo, hi).items()}
    balls = {}
    for i, cs in load_offline('ball', lo, hi).items():
        ok = [c for c in cs if c['raw_class'] == 'sports_ball' and c['score'] >= BALL_MIN and not c.get('in_ignore_region')]
        balls[i] = max(ok, key=lambda c: c['score']) if ok else None
    hs = json.loads((ROOT / 'app/auto-v5/players-q1.json').read_text(encoding='utf-8'))['h']
    b2t = b2t_samples(lo, hi)
    with_p = [(n, it) for n, it in iters if it.get('p') is not None]

    def frame(pt, d):
        return int(round((pt + d) * FPS))

    scores = {}
    for d in DELTAS:
        vals = [f1(match(it['p'], persons.get(frame(it['pt'], d), [])), len(it['p']), len(persons.get(frame(it['pt'], d), []))) for _, it in with_p]
        scores[d] = statistics.mean(vals)
    best = max(scores, key=scores.get)
    res = {'run': str(path), 'delta_s': best, 'delta_f1': round(scores[best], 4), 'f1_at_0': round(scores[0.0], 4),
           'delta_curve': {str(d): round(v, 3) for d, v in scores.items() if abs(d - best) <= 0.4}, 'phases': {}}
    for p in r1['phases']:
        its = p['iters']
        ph = {'iters': len(its), 'detect_fps': p.get('detectFps'), 'ms_median': p.get('msMedian'), 'ms_p90': p.get('msP90'),
              'frame_age_median_ms': med([it['age'] for it in its]), 'capture': p.get('capture'), 'video_advance_s': p.get('videoAdvance'), 'error': p.get('error')}
        if its:
            lat = [it['ms'] / 1000 - best for it in its]
            ph['latency_s_median'], ph['latency_s_p90'] = med(lat), pct(lat, 0.9)
        pi = [it for it in its if it.get('p') is not None]
        if pi:
            tp = nc = nr = 0
            dpx, dm, dcount = [], [], []
            for it in pi:
                f = frame(it['pt'], best)
                refs = persons.get(f, [])
                pairs = match(it['p'], refs)
                tp += len(pairs); nc += len(it['p']); nr += len(refs)
                dcount.append(len(it['p']) - len(refs))
                key = str(f - f % 5)
                H = hs.get(key) or hs.get(str(f - f % 5 + 5))
                Hi = inv3(H) if H else None
                for c, r in pairs:
                    fc, fr = ((c[0] + c[2]) / 2, c[3]), ((r[0] + r[2]) / 2, r[3])
                    dpx.append(((fc[0] - fr[0]) ** 2 + (fc[1] - fr[1]) ** 2) ** 0.5)
                    if Hi:
                        gc, gr = to_ground(Hi, *fc), to_ground(Hi, *fr)
                        dm.append(((gc[0] - gr[0]) ** 2 + (gc[1] - gr[1]) ** 2) ** 0.5)
            ph['person'] = {'recall': round(tp / nr, 4) if nr else None, 'precision': round(tp / nc, 4) if nc else None,
                            'count_diff_median': med(dcount), 'count_abs_diff_mean': round(statistics.mean(abs(x) for x in dcount), 2),
                            'foot_px_median': med(dpx), 'foot_px_p90': pct(dpx, 0.9), 'foot_m_median': med(dm), 'foot_m_p90': pct(dm, 0.9)}
        bi = [it for it in its if 'b' in it]
        if bi:
            agree = both = cap_only = off_only = none = 0
            dist = []
            for it in bi:
                f = frame(it['pt'], best)
                ref = balls.get(f - f % 5) if (f - f % 5) in balls else None
                c = it['b']
                if c and ref:
                    both += 1
                    rx, ry = (ref['bbox_px'][0] + ref['bbox_px'][2]) / 2, (ref['bbox_px'][1] + ref['bbox_px'][3]) / 2
                    dist.append(((c[0] - rx) ** 2 + (c[1] - ry) ** 2) ** 0.5)
                elif c:
                    cap_only += 1
                elif ref:
                    off_only += 1
                else:
                    none += 1
            agree = both + none
            ph['ball'] = {'samples': len(bi), 'both': both, 'capture_only': cap_only, 'offline_only': off_only, 'neither': none,
                          'presence_agree': round(agree / len(bi), 3), 'center_px_median': med(dist),
                          'center_within_10px': round(sum(1 for d in dist if d <= 10) / len(dist), 3) if dist else None,
                          'note': '오프라인 공은 sq420(12칸) 기준. 내용 시각을 가장 가까운 5프레임 표본으로 맞춤(최대 0.08초 차)'}
        b57 = ball57(its, best, b2t, hs, p.get('seconds') or 30)
        if b57:
            ph['ball57'] = {**b57, 'person_fps': round(sum(1 for it in its if it.get('p') is not None) / (p.get('seconds') or 30), 2),
                            'gpu_busy': p.get('gpuBusy'), 'modes': p.get('ballModes')}
        res['phases'][p['name']] = ph
    out = Path(path).with_name('compare.json')
    out.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps(res, ensure_ascii=False)[:3000])


if __name__ == '__main__':
    main(sys.argv[1])
