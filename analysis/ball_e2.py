"""#25 E2: 공 재탐색을 '위치 불명' 표본까지 넓힌다(화면 기준). #22 E는 추정(est) 프레임만 다시 찾았다.

대상: 5fps 표본 가운데 관측(B2t·추적 obs)이 없는 프레임. 앞이나 뒤 3초 안에 화면 위치를 아는 관측이 있어야 한다(sus·굴절 의심·2초 초과·경기장 좌표 없음 포함).
예측 위치: 가장 가까운 앞·뒤 관측의 화면 점을 카메라 움직임으로 옮긴다(컷·큰 팬·움직임 없음에서 멈춤). 양쪽이 있으면 시간 비례로 섞는다.
영역: 관측까지 시간 τ ≤ 0.4초면 280 px 하나, 그보다 길면 예측 위치 둘레 2×2(280 px 넷, 560×560).
받아들이기(화면 기준, accept): 점수 ≥ S_MIN, 예측에서 G0 + GV·τ px 안, 크기비(기준 관측 대비) SIZE 안, 점수 < 0.3이면 몸통 중심부 규칙 통과. 그 가운데 최고 점수.
매개변수는 B 가리기 구간(holdout ±10초 밖)의 양성(예측 주변)·음성(공에서 멀리 옮긴 영역)으로만 정한다(tune_b). holdout은 마지막 채점에만 쓴다.
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from analysis import ball_data as D  # noqa: E402
from analysis.board_export import load_chunks, struct_reason  # noqa: E402
from analysis.track import move_point, is_reset  # noqa: E402
from analysis.ball_temporal import unmove_point  # noqa: E402

WORK = ROOT / 'analysis/work/issue25'
FPS = 25.0
REACH_S = 3.0
TILE = 280
A = dict(S_MIN=0.3, G0=30.0, GV=150.0, SIZE=(0.5, 2.2))   # B 가리기 338쌍 격자(tune): 음성 받아들임 ≤2.5%·양성 오선택 0 가운데 재현율 최대(65.4%, 음성 2.1%)


def motions_of(q):
    fr = load_chunks(ROOT / f'analysis/work/full/q{q}/persons')
    mo = {f['index']: {**f['motion'], 'histL1': f['motion'].get('histL1', 0)} for f in fr if f.get('motion')}
    persons = {f['index']: [c['bbox_px'] for c in f['modes']['full']['candidates'] if c['raw_class'] == 'person' and c['score'] >= .3]
               for f in fr if 'full' in f.get('modes', {})}
    return mo, persons


def carry(p, src, dst, motions):
    """화면 점 p를 src → dst 프레임으로 카메라 보정해 옮긴다. 컷·큰 팬·움직임 없음을 만나면 None."""
    if dst >= src:
        for f in range(src + 1, dst + 1):
            m = motions.get(f)
            if m is None or is_reset(m):
                return None
            p = move_point(p, m)
    else:
        for f in range(src, dst, -1):
            m = motions.get(f)
            if m is None or is_reset(m):
                return None
            p = unmove_point(p, m)
    return p


def predict(i, obs_px, keys, motions):
    """obs_px: {프레임: (px, size)} 화면 관측. 반환 (예측 px, τ초, 기준 크기) 또는 None."""
    import bisect
    j = bisect.bisect_left(keys, i)
    cands = []
    for k in (j - 1, j):
        if 0 <= k < len(keys) and keys[k] != i and abs(keys[k] - i) / FPS <= REACH_S:
            px, size = obs_px[keys[k]]
            p = carry(px, keys[k], i, motions)
            if p is not None:
                cands.append((abs(keys[k] - i) / FPS, p, size))
    if not cands:
        return None
    if len(cands) == 2:
        (ta, pa, sa), (tb, pb, sb) = cands
        w = ta / (ta + tb)
        return ((pa[0] + (pb[0] - pa[0]) * w, pa[1] + (pb[1] - pa[1]) * w), min(ta, tb), sa if ta <= tb else sb)
    t, p, s = cands[0]
    return p, t, s


def rois_for(pred, tau):
    x, y = pred
    if tau <= 0.4:
        return [{'id': 'e2', 'x': round(x - TILE / 2), 'y': round(y - TILE / 2), 'w': TILE, 'h': TILE}]
    return [{'id': f'e2{a}{b}', 'x': round(x - TILE + a * TILE), 'y': round(y - TILE + b * TILE), 'w': TILE, 'h': TILE} for a in (0, 1) for b in (0, 1)]


def accept(cands, pred, tau, ref_size, persons, a=A):
    """화면 기준 받아들이기. 반환 후보 dict 또는 None."""
    best = None
    for c in cands:
        if c.get('raw_class', 'sports_ball') != 'sports_ball' or c.get('in_ignore_region') or c['score'] < a['S_MIN']:
            continue
        b = c['bbox_px']; px = ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2); size = max(b[2] - b[0], b[3] - b[1])
        if math.dist(px, pred) > a['G0'] + a['GV'] * tau:
            continue
        if ref_size and not (a['SIZE'][0] <= size / ref_size <= a['SIZE'][1]):
            continue
        if c['score'] < 0.3 and struct_reason(c, persons or []):
            continue
        if best is None or c['score'] > best['score']:
            best = {**c, 'px': px, 'size': size}
    return best


def obs_pixels(q, states=None):
    """표본 화면 관측 {프레임: (px, size)}: B2t 선택(앱 내보냄 여부와 무관) + 추적 obs(px 있는 것)."""
    d = D.build(q)
    out = {}
    for s in d['samples']:
        if s['b2t']:
            c = next((c for c in s['cands'] if c['k'] == s['b2t']['k']), None)
            if c:
                out[s['i']] = (c['px'], c['size'])
    for i, st in (states or {}).items():
        if st['st'] == 'obs' and st.get('px') and i not in out:
            out[i] = (tuple(st['px']), 8.0)
    return out


def write_items(path, items):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(items), encoding='utf-8')
