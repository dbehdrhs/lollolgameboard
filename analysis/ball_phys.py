"""#52 공 추적 물리 제약: #22 추적 결과(0.2초 표본)의 후처리. 규칙은 docs/research/ball-physics-52.md 0.2절(측정 전에 고정).

  python3 -m analysis.ball_phys export   → analysis/work/issue52/balltrack-phys-q{1..4}.json (app/auto-v5는 읽기만)

- 이어진 구간: 위치가 있는 이웃 표본(1초 안)의 지면 속도가 VMAX 이하이면 같은 구간이다.
- 튐 한 점(spike): 3표본 이하 구간의 앞뒤 구간이 서로 VMAX 이하로 이어지면 앞뒤를 잇는 '추정'으로 내린다.
- 옮겨 탐(jump): 3표본 이하 구간이 더 긴 이웃 구간과 VMAX를 넘게 떨어져 있으면 '모름'으로 내린다.
- 가장 짧은 구간부터 하나씩 고치고 구간을 다시 만든다(번갈아 잡힌 두 물체를 둘 다 지우지 않게).
- 긴 구간끼리의 튐은 어느 쪽이 맞는지 몰라 고치지 않는다.
- 'jump'로 생긴 0.6초 이하 '모름'은 앞뒤가 20 m/s 이하로 이어지면 '추정'으로 잇는다.
"""
import glob
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from analysis.quality_report import ground_y  # noqa: E402

AUTO = ROOT / 'app/auto-v5'
OUT = ROOT / 'analysis/work/issue52'
FPS = 25
VMAX = 35.0          # #22 VMAX
INTERP_V = 20.0      # #22 INTERP_V
R0, R_V, R_MAX = 2.5, 10.0, 10.0   # #22 반경
SHORT = 3            # 0.6초
NEAR = 25            # 1.0초(#22 SUPPORT_S)
OBS, EST, UNK = 0, 1, 2


def speed(a, b):
    """a, b = (frame, X, Y) 지면 좌표 → m/s"""
    return math.dist(a[1:], b[1:]) / ((b[0] - a[0]) / FPS)


def runs_of(pts):
    """pts: 위치 있는 표본 [(frame, X, Y)] 시각 순 → 이어진 구간(색인 목록)들"""
    runs = []
    for k, p in enumerate(pts):
        if runs and p[0] - pts[runs[-1][-1]][0] <= NEAR and speed(pts[runs[-1][-1]], p) <= VMAX:
            runs[-1].append(k)
        else:
            runs.append([k])
    return runs


def adjacent(pts, run_a, run_b):
    """a 끝과 b 시작이 1초 안이면 (a 끝 점, b 시작 점)"""
    a, b = pts[run_a[-1]], pts[run_b[0]]
    return (a, b) if b[0] - a[0] <= NEAR else None


def decide(samples):
    """samples: [{'i', 'st', 'X', 'Y'}] 지면 좌표, 시각 순(위치 없는 표본 포함).
    → {표본 색인: ('spike', 앞 점, 뒤 점) | ('jump',)}. 한 번에 하나씩 고치고 다시 계산한다."""
    fixed = {}
    while True:
        idx = [k for k, s in enumerate(samples) if s['st'] != UNK and k not in fixed]
        pts = [(samples[k]['i'], samples[k]['X'], samples[k]['Y']) for k in idx]
        runs = runs_of(pts)
        cands = []
        for n, run in enumerate(runs):
            if len(run) > SHORT:
                continue
            prev = adjacent(pts, runs[n - 1], run) if n > 0 else None
            nxt = adjacent(pts, run, runs[n + 1]) if n + 1 < len(runs) else None
            if prev and nxt and speed(prev[0], nxt[1]) <= VMAX:
                cands.append((len(run), pts[run[0]][0], run, ('spike', prev[0], nxt[1])))
            elif (prev and len(runs[n - 1]) > len(run)) or (nxt and len(runs[n + 1]) > len(run)):
                cands.append((len(run), pts[run[0]][0], run, ('jump',)))
        if not cands:
            return fixed
        _, _, run, what = min(cands, key=lambda c: (c[0], c[1]))
        for r in run:
            fixed[idx[r]] = what


def radius(dt):
    return min(R_MAX, R0 + R_V * dt)


def apply_rows(rows, ym, shift=0.0):
    """balltrack 행 [frame, state, X, Y(판), 반경, 이유, 점수] → 새 행 목록, 고친 수"""
    samples = [{'i': r[0], 'st': r[1], 'X': r[2], 'Y': None if r[3] is None else ground_y(r[3], ym, shift)} for r in rows]
    fixed = decide(samples)
    out = [list(r) for r in rows]
    for k, what in fixed.items():
        r = out[k]
        if what[0] == 'spike':
            a, b = what[1], what[2]
            ra, rb = next(x for x in rows if x[0] == a[0]), next(x for x in rows if x[0] == b[0])
            w = (r[0] - a[0]) / (b[0] - a[0])
            dt = min(r[0] - a[0], b[0] - r[0]) / FPS
            out[k] = [r[0], EST, round(ra[2] + (rb[2] - ra[2]) * w, 2), round(ra[3] + (rb[3] - ra[3]) * w, 2), round(radius(dt), 2), 'phys_spike', None]
        else:
            out[k] = [r[0], UNK, None, None, None, 'phys_jump', None]
    gaps = fill_gaps(out, ym, shift)
    return out, {'spike': sum(1 for w in fixed.values() if w[0] == 'spike'), 'jump': sum(1 for w in fixed.values() if w[0] == 'jump'), 'gap_filled': gaps}


def fill_gaps(out, ym, shift):
    """'phys_jump'로 생긴 짧은 '모름'(앞뒤 위치 있음, 0.6초 이하)을 20 m/s 이하일 때 '추정'으로 잇는다."""
    filled = 0
    k = 0
    while k < len(out):
        if out[k][5] != 'phys_jump':
            k += 1
            continue
        e = k
        while e + 1 < len(out) and out[e + 1][5] == 'phys_jump':
            e += 1
        a, b = (out[k - 1] if k > 0 else None), (out[e + 1] if e + 1 < len(out) else None)
        if a and b and a[1] != UNK and b[1] != UNK and e - k + 1 <= SHORT:
            pa, pb = (a[0], a[2], ground_y(a[3], ym, shift)), (b[0], b[2], ground_y(b[3], ym, shift))
            if speed(pa, pb) <= INTERP_V:
                for j in range(k, e + 1):
                    w = (out[j][0] - a[0]) / (b[0] - a[0])
                    dt = min(out[j][0] - a[0], b[0] - out[j][0]) / FPS
                    out[j] = [out[j][0], EST, round(a[2] + (b[2] - a[2]) * w, 2), round(a[3] + (b[3] - a[3]) * w, 2), round(radius(dt), 2), 'phys_gap', None]
                    filled += 1
        k = e + 1
    return filled


ST = {'obs': OBS, 'est': EST, 'unknown': UNK}


def apply_states(states):
    """#22 시뮬레이션·가리기 시험의 상태 사전(프레임 → {'st', 'X', 'Y'(지면), 'r', 'why'})에 같은 규칙을 쓴다.
    짧은 공백 잇기(fill_gaps)는 내보내기에서 쿼터당 1–4건뿐이라 여기서는 하지 않는다."""
    keys = sorted(states)
    samples = [{'i': f, 'st': ST[states[f]['st']], 'X': states[f].get('X'), 'Y': states[f].get('Y')} for f in keys]
    fixed = decide(samples)
    out = dict(states)
    for k, what in fixed.items():
        f = keys[k]
        if what[0] == 'spike':
            a, b = what[1], what[2]
            w = (f - a[0]) / (b[0] - a[0])
            dt = min(f - a[0], b[0] - f) / FPS
            out[f] = {'st': 'est', 'X': a[1] + (b[1] - a[1]) * w, 'Y': a[2] + (b[2] - a[2]) * w, 'r': radius(dt), 'why': 'phys_spike'}
        else:
            out[f] = {'st': 'unknown', 'why': 'phys_jump'}
    return out


def field_head(q):
    head = json.loads(Path(sorted(glob.glob(str(AUTO / f'field-q{q}-*.json')))[0]).read_text(encoding='utf-8'))
    return head.get('y_map'), head.get('y_shift', 0.0)


def export(qs=(1, 2, 3, 4)):
    OUT.mkdir(parents=True, exist_ok=True)
    rep = {}
    for q in qs:
        doc = json.loads((AUTO / f'balltrack-q{q}.json').read_text(encoding='utf-8'))
        ym, shift = field_head(q)
        rows, counts = apply_rows(doc['rows'], ym, shift)
        new = {**doc, 'rows': rows, 'issue': 'GitHub #52 (physics post-process of #22)', 'generated': '2026-12-05',
               'rule52': 'docs/research/ball-physics-52.md 0.2', 'params52': {'VMAX': VMAX, 'INTERP_V': INTERP_V, 'R0': R0, 'R_V': R_V, 'R_MAX': R_MAX, 'SHORT': SHORT, 'NEAR': NEAR},
               'changes52': counts}
        (OUT / f'balltrack-phys-q{q}.json').write_text(json.dumps(new, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
        rep[q] = counts
    print(json.dumps(rep, ensure_ascii=False))
    return rep


if __name__ == '__main__':
    if sys.argv[1:] == ['export']:
        export()
