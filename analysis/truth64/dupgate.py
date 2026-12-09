# #64 중복 줄이기: 'B만 점이 A 영상에서 A 점과 같은 자리'의 문턱 G를 정답 순간 밖 프레임에서 정한다(docs/truth64-dup-rules.md, 결과 전에 고정).
# r = (B만 점을 A 영상에 투영한 자리 ↔ 가장 가까운 A 점의 발 자리) px / 그 A 점 자리의 1.7 m 키 px.
# 관측 = 같은 프레임의 A 점, 우연 = SHIFT프레임 뒤(없으면 앞)의 A 점. 우연 칸 개수는 관측 표본 크기에 맞춰 늘린다(scale = 관측 수 / 우연 수).
# 관측이 맞춘 우연의 RATIO배 이상인 칸이 0부터 이어지는 데까지가 G다.
# WSL python3(표준 라이브러리만), 프로젝트 폴더에서: python3 analysis/truth64/dupgate.py [--out analysis/work/m64/dupgate.json]
import sys, os, json, math, glob, argparse
sys.path.insert(0, '.')
from analysis import field_ptz as F

V5, V5I = 'app/auto/261206_01/v5/', 'app/auto/261206_01/v5i/'
OK = ('seed', 'line', 'players')
GUARD, SHIFT, BIN, G_MAX, RATIO, MIN_OBS, B_FAR, HEIGHT = 50, 250, 0.1, 1.0, 2.0, 20, 3.0, 1.7


def foot(cam, X, Y):
    return F.project(cam, (X, Y, 0.0))


def ratio(cam, q, apts):
    """q(A 영상 px)에서 가장 가까운 A 점까지의 거리 / 그 A 점의 키 px. A 점이 없으면 None."""
    best = None
    for X, Y in apts:
        p, t = foot(cam, X, Y), F.project(cam, (X, Y, HEIGHT))
        if not p or not t:
            continue
        d = math.hypot(p[0] - q[0], p[1] - q[1])
        if best is None or d < best[0]:
            best = (d, abs(p[1] - t[1]))
    return best[0] / best[1] if best and best[1] > 0 else None


def gate(obs, null):
    """칸별 개수 → G. 0번 칸부터 obs ≥ RATIO × null 이고 obs ≥ MIN_OBS 인 칸이 이어지는 끝(위로 G_MAX까지)."""
    g = 0.0
    for k in range(round(G_MAX / BIN)):
        if obs[k] >= MIN_OBS and obs[k] >= RATIO * null[k]:
            g = round((k + 1) * BIN, 2)
        else:
            break
    return g


def hist(rs, n):
    h = [0] * n
    for r in rs:
        if r is not None and r < n * BIN:
            h[int(r / BIN)] += 1
    return h


def a_xy(o):
    return (o.get('aX', o['X']), o.get('aY', o['Y']))


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--out', default='analysis/work/m64/dupgate.json'); a = ap.parse_args()
    cam = json.load(open('analysis/calib64/calib-A-export.json', encoding='utf-8'))['cam']
    truth = [m['frame'] for m in json.load(open('app/dev/truth64-moments.json', encoding='utf-8'))['moments']]
    a_only = {}
    for fn in sorted(glob.glob(V5 + 'field-q1-*.json')):
        for fr in json.load(open(fn, encoding='utf-8'))['frames']:
            a_only[fr['i']] = [(o['X'], o['Y']) for o in fr['o'] if o['k'] == 'p']
    obs, null, st = [], [], {'dev_frames': 0, 'b_only': 0, 'in_a': 0}
    for fn in sorted(glob.glob(V5I + 'field-q1-*.json')):
        for fr in json.load(open(fn, encoding='utf-8'))['frames']:
            i = fr['i']
            if fr.get('b') not in OK or any(abs(i - t) <= GUARD for t in truth):
                continue
            st['dev_frames'] += 1
            P = [o for o in fr['o'] if o['k'] == 'p']
            A = [a_xy(o) for o in P if o['via'] != 'B']
            other = a_only.get(i + SHIFT) or a_only.get(i - SHIFT) or []
            for b in (o for o in P if o['via'] == 'B'):
                st['b_only'] += 1
                q = foot(cam, b['X'], b['Y'])
                if not q or not (0 <= q[0] <= F.W and 0 <= q[1] <= F.H):
                    continue
                st['in_a'] += 1
                obs.append(ratio(cam, q, A))
                # 우연 표본에도 통합의 3 m 규칙(A 점 3 m 안이면 B만 점이 안 됨)을 건다. A 점이 없는 프레임은 표본이 아니다
                if other and all(math.hypot(X - b['X'], Y - b['Y']) > B_FAR for X, Y in other):
                    null.append(ratio(cam, q, other))
    n = round(3 / BIN)
    obs, null = [r for r in obs if r is not None], [r for r in null if r is not None]
    st['obs_n'], st['null_n'] = len(obs), len(null)
    scale = len(obs) / len(null) if null else 0.0   # 우연 표본이 3 m 규칙으로 줄어든 만큼 되돌린다
    ho, raw = hist(obs, n), hist(null, n)
    hn = [round(c * scale, 2) for c in raw]
    g = gate(ho, hn) if null else 0.0
    k = round(g / BIN)
    out = {'G': g, 'drop_obs': sum(ho[:k]), 'drop_null': round(sum(hn[:k]), 2), 'null_scale': round(scale, 4), **st, 'bin': BIN,
           'hist_obs': ho, 'hist_null': hn, 'hist_null_raw': raw,
           'params': {'guard': GUARD, 'shift': SHIFT, 'g_max': G_MAX, 'ratio': RATIO, 'min_obs': MIN_OBS, 'height_m': HEIGHT}}
    json.dump(out, open(a.out, 'w', encoding='utf-8'), indent=1)
    print(json.dumps(out))


if __name__ == '__main__':
    main()
