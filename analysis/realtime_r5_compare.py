"""#60 실시간 R5 판정(docs/research/realtime-r5-60.md 0.2–0.3절, 2판 2.2–2.3절): r5.json(앱 실시간 기록·rAF·힙) + 오프라인 검출 상자 비교.

  python3 scripts/tab_capture_spike.py steps … --out analysis/work/tab-capture/r60-150 | tail -1 > analysis/work/tab-capture/r60-150/run.json
  python3 -m analysis.realtime_r5_compare analysis/work/tab-capture/r60-150
  → 같은 폴더 r5-eval.json
"""
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from analysis.board_export import load_chunks  # noqa: E402
from analysis.realtime_r3 import hungarian  # noqa: E402

YT_HOSTS = ('www.youtube.com', 'youtube.com', 'www.youtube-nocookie.com', 'googlevideo.com', 'i.ytimg.com', 's.ytimg.com', 'yt3.ggpht.com',
            'fonts.gstatic.com', 'www.gstatic.com', 'jnn-pa.googleapis.com')   # scripts/analysis_probe.py YT_EXCLUDE와 같은 목록


def med(v):
    s = sorted(v)
    return s[len(s) // 2] if s else None


def pct(v, p):
    s = sorted(v)
    return s[min(len(s) - 1, int(len(s) * p))] if s else None


def inv(h):
    a, b, c, d, e, f, g, i, k = h
    A, B, C = e * k - f * i, -(d * k - f * g), d * i - e * g
    det = a * A + b * B + c * C
    return [A / det, -(b * k - c * i) / det, (b * f - c * e) / det, B / det, (a * k - c * g) / det, -(a * f - c * d) / det,
            C / det, -(a * i - b * g) / det, (a * e - b * d) / det]


def foot(hi, box):
    x, y = (box[0] + box[2]) / 2, box[3]
    w = hi[6] * x + hi[7] * y + hi[8]
    X, Y = (hi[0] * x + hi[1] * y + hi[2]) / w, (hi[3] * x + hi[4] * y + hi[5]) / w
    return (X, Y) if abs(X) < 150 and abs(Y) < 100 else None


def main(folder):
    folder = Path(folder)
    raw = json.loads((folder / 'r5.json').read_text(encoding='utf-8-sig'))['result']['result']['value']
    r = json.loads(raw)
    log = r['log']
    q = log[0]['q'] if log else 1
    hs = json.loads((ROOT / f'app/auto-v5/players-q{q}.json').read_text(encoding='utf-8'))
    step, H = hs.get('sample_every_frames', 5), hs['h']
    frames = {f['index']: [c['bbox_px'] for c in f['modes']['full']['candidates'] if c['raw_class'] == 'person' and c['score'] >= .5]
              for f in load_chunks(ROOT / f'analysis/work/full/q{q}/persons')}
    # 2판 기록은 회차 종류 k(p 사람 / b 공)가 있다. 1판 기록(k 없음)은 모든 회차가 사람 회차다
    plog = [e for e in log if e.get('k', 'p') == 'p']

    def agree(shift):
        dists, counts = [], []
        for e in plog:
            f = e['f'] + shift
            h = H.get(str(round(f / step) * step))
            if e['cal'] != 'offline' or not h or f not in frames:
                continue
            hi = inv(h)
            off = [g for g in (foot(hi, b) for b in frames[f]) if g]
            rt = [p[1] for p in e['p'] if p[1]]
            counts.append(abs(len(e['p']) - len(frames[f])))
            if off and rt:
                pairs = hungarian([[math.dist(a, b) for b in off] for a in rt])
                dists += [math.dist(rt[i], off[j]) for i, j in pairs]
        return dists, counts

    dists, counts = agree(0)
    r3 = lambda v: round(med(v), 3) if v else None
    shifts = {s: r3(agree(s)[0]) for s in (-3, -2, -1, 0, 1, 2)}   # 참고(판정 밖): 기준 프레임 밀기
    protected = sum(1 for e in log if 300 <= e['vt'] < 310 or 600 <= e['vt'] < 610)
    stage = {k: {s: med([e['ms'][s] for e in log if e.get('k') == k and s in e.get('ms', {})]) for s in ('det', 'col', 'draw')} for k in ('p', 'b')}
    t = [e['t'] for e in log]
    dur = (t[-1] - t[0]) / 1000 if len(t) > 1 else None
    heap = [(a, b) for a, b in r['heap'] if b]
    h1 = [b for a, b in heap if a < heap[0][0] + 60000] if heap else []
    h3 = [b for a, b in heap if a >= heap[0][0] + 120000] if heap else []
    run = json.loads((folder / 'run.json').read_text(encoding='utf-8')) if (folder / 'run.json').exists() else {}   # tab_capture_spike가 마지막에 찍는 실행 기록
    hosts = run.get('external_hosts', [])
    bad_hosts = [h for h in hosts if not any(h == y or h.endswith('.' + y) for y in YT_HOSTS)]
    res = {'iterations': len(log), 'seconds': round(dur, 1) if dur else None, 'status': r['status'], 'layer_points_at_end': r['layerPoints'],
           'cal': {c: sum(1 for e in log if e['cal'] == c) for c in ('offline', 'none')},
           'R1_latency_s_median': med([e['lat'] for e in log]), 'latency_s_p95': pct([e['lat'] for e in log], .95),
           'R2_person_fps': round((len(plog) - 1) / dur, 2) if dur else None,
           'R2_ball_fps': round(sum(1 for e in log if e.get('k') == 'b' or e.get('bd')) / dur, 2) if dur else None,
           'vt_range': [min(e['vt'] for e in log), max(e['vt'] for e in log)] if log else None, 'protected_iterations': protected, 'stage_ms_median': stage,
           'R3_raf_p95_ms': pct(r['gaps'], .95), 'raf_over_100ms': sum(1 for g in r['gaps'] if g > 100), 'raf_frames': len(r['gaps']),
           'R4_heap_min1_mb': round(sum(h1) / len(h1) / 2**20, 1) if h1 else None, 'R4_heap_min3_mb': round(sum(h3) / len(h3) / 2**20, 1) if h3 else None,
           'R5_offline_path_agreement_m': round(med(dists), 3) if dists else None, 'R5_shift_ref_m': dict(sorted(shifts.items())), 'pos_m_p90': round(pct(dists, .9), 3) if dists else None, 'pairs': len(dists),
           'R6_count_diff_median': med(counts), 'count_frames': len(counts),
           'R7_external_hosts': hosts, 'R7_non_youtube': bad_hosts,
           'teams': {k: sum(1 for e in plog for p in e['p'] if p[0] == k) for k in ('team1', 'team2', 'other', 'unknown')}}
    (folder / 'r5-eval.json').write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps(res, ensure_ascii=False))


if __name__ == '__main__':
    main(sys.argv[1])
