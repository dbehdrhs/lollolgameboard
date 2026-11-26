"""#22 E: 공을 놓친 동안(추정 중)만 예측 위치 주변을 매프레임(25fps) 확대 재검출하고, 그 후보를 넣어 다시 추적한다.

단계:
  plan  q → analysis/work/issue22/e/q{q}-items.json  (추정(est) 프레임마다 예측 위치를 화면 px로 바꿔 정사각 영역 하나)
  (detect) python3 scripts/analysis_probe.py roidetect --quarter q --wasm-files default --items <items> --detect-out analysis/work/issue22/e/q{q}
  merge q → analysis/work/issue22/track-q{q}.json  (표본 + E 프레임 최종 상태)
영역 크기: 추정 반경을 화면 px로 바꾼 값의 2배를 200–300 px로 자른다(모델 입력 560이라 1.9–2.8배 확대).
원래 검출 자료는 바꾸지 않는다. E 결과는 analysis/work/issue22/e/에만 쓴다.
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from analysis import ball_data as D  # noqa: E402
from analysis import ball_track as BT  # noqa: E402
from analysis.board_export import load_chunks, struct_reason  # noqa: E402

WORK = ROOT / 'analysis/work/issue22'
F_PX = 1525.0
ROI_MIN, ROI_MAX = 200, 300


def solve_px(to_board, i, XY, px0):
    """판 좌표 XY → 그 프레임 화면 px(뉴턴 반복, 유한 차분). 실패하면 None."""
    x, y = px0
    for _ in range(12):
        g = to_board(i, (x, y))
        if g is None:
            return None
        ex, ey = g[0] - XY[0], g[1] - XY[1]
        if math.hypot(ex, ey) < 0.02:
            return (x, y)
        gx, gy = to_board(i, (x + 2, y)), to_board(i, (x, y + 2))
        if gx is None or gy is None:
            return None
        a, b, c, d = (gx[0] - g[0]) / 2, (gy[0] - g[0]) / 2, (gx[1] - g[1]) / 2, (gy[1] - g[1]) / 2
        det = a * d - b * c
        if abs(det) < 1e-9:
            return None
        dx, dy = (d * ex - b * ey) / det, (-c * ex + a * ey) / det
        x, y = x - max(-200, min(200, dx)), y - max(-200, min(200, dy))
    g = to_board(i, (x, y))
    return (x, y) if g and math.hypot(g[0] - XY[0], g[1] - XY[1]) < 0.3 else None


def plan(q):
    d = D.build(q)
    app, hdr = D.app_frames(q)
    to_board = D.mapper(q, hdr)
    frames = D.track_frames(d['samples'])
    st = BT.track(frames, d['dims'])
    keys = sorted(st)
    pxs = {k: st[k].get('px') for k in keys if st[k]['st'] == 'obs' and st[k].get('px')}
    pk = sorted(pxs)
    import bisect
    items, fail, off = [], 0, 0
    for i in range(keys[0], keys[-1] + 1):
        if i not in app or app[i]['sus'] or D.protected(i):
            continue
        x = BT.display_at(st, i, keys)
        if not x or x['st'] != 'est':
            continue
        j = bisect.bisect_left(pk, i)
        near = [pk[k] for k in (j - 1, j) if 0 <= k < len(pk)]
        if not near:
            continue
        px0 = pxs[min(near, key=lambda k: abs(k - i))]
        px = solve_px(to_board, i, (x['X'], x['Y']), px0)
        if px is None:
            fail += 1; continue
        if not (-10 <= px[0] < 1290 and -10 <= px[1] < 730):   # 예측이 화면 밖이면 찾을 곳이 없다
            off += 1; continue
        dist = math.sqrt((x['X'] - d['camera'][0]) ** 2 + (x['Y'] - d['camera'][1]) ** 2 + d['camera'][2] ** 2)
        side = max(ROI_MIN, min(ROI_MAX, 2 * F_PX * x['r'] / dist))
        items.append({'index': i, 'rois': [{'id': 'e', 'x': round(px[0] - side / 2), 'y': round(px[1] - side / 2), 'w': round(side), 'h': round(side)}],
                      'pred': [x['X'], x['Y'], x['r']], 'pred_px': [round(px[0], 1), round(px[1], 1)]})
    (WORK / 'e').mkdir(parents=True, exist_ok=True)
    p = WORK / 'e' / f'q{q}-items.json'
    p.write_text(json.dumps(items), encoding='utf-8')
    print(q, 'items', len(items), 'px_fail', fail, 'offscreen', off, p.relative_to(ROOT))
    return items


def load_e(q):
    p = WORK / 'e' / f'q{q}' / 'detections.json'
    if not p.exists():
        return None
    return {f['index']: f for f in json.loads(p.read_text(encoding='utf-8'))['frames']}


def frames_with_e(q, e=None):
    """표본 프레임 + E 프레임(후보를 판 좌표로). 반환 (frames, dims)."""
    d = D.build(q)
    frames = D.track_frames(d['samples'])
    e = e if e is not None else load_e(q)
    if not e:
        return frames, d['dims']
    app, hdr = D.app_frames(q)
    to_board = D.mapper(q, hdr)
    cam = d['camera']
    persons = {f['index']: [c['bbox_px'] for c in f['modes']['full']['candidates'] if c['raw_class'] == 'person' and c['score'] >= .3]
               for f in load_chunks(ROOT / f'analysis/work/full/q{q}/persons') if f['index'] in e and 'full' in f.get('modes', {})}
    by_i = {f['i']: f for f in frames}
    extra = []
    for i, fr in e.items():
        if not fr.get('aligned', True):
            continue
        pool = []
        for c in fr['candidates']:
            if c.get('in_ignore_region') or c['score'] < 0.05:
                continue
            if c['score'] < 0.3 and struct_reason(c, persons.get(i, [])):
                continue
            b = c['bbox_px']; px = ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)
            g = to_board(i, px)
            if g is None:
                continue
            dist = math.sqrt((g[0] - cam[0]) ** 2 + (g[1] - cam[1]) ** 2 + cam[2] ** 2)
            pool.append({'X': round(g[0], 2), 'Y': round(g[1], 2), 's': c['score'], 'size': max(b[2] - b[0], b[3] - b[1]), 'dist': dist, 'px': px, 'src': 'E'})
        if i in by_i:
            by_i[i]['pool'] = by_i[i]['pool'] + pool
        elif i in app:
            extra.append({'i': i, 'sus': bool(app[i]['sus']), 'reset_before': False, 'b2t': None, 'pool': pool, 'persons': persons.get(i, []), 'kind': 'extra'})
    return frames + extra, d['dims']


def merge(q):
    frames, dims = frames_with_e(q)
    st = BT.track(frames, dims)
    out = WORK / f'track-q{q}.json'
    out.write_text(json.dumps({'quarter': q, 'params': dict(BT.P), 'e_frames': sum(1 for f in frames if f['kind'] == 'extra'),
                               'states': {str(k): v for k, v in sorted(st.items())}}, ensure_ascii=False), encoding='utf-8')
    from collections import Counter
    print(q, dict(Counter(v['st'] for v in st.values())), 'E obs', sum(1 for v in st.values() if v['st'] == 'obs' and v.get('src') == 'E'), out.relative_to(ROOT))
    return st


if __name__ == '__main__':
    cmd, qs = sys.argv[1], [int(x) for x in sys.argv[2:]]
    for q in qs:
        (plan if cmd == 'plan' else merge)(q)
