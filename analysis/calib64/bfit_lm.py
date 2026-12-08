# #64 B 위치·두 프레임 방향 맞춤(btrack 출발점): 에이전트가 픽셀을 재서 읽은 기준점(B-1150, B-0980). 세계 = A 보정 좌표·치수.
import sys, json, math, numpy as np
from scipy.optimize import least_squares
sys.path.insert(0, '.')
from analysis.calib64 import bline as S
cal = json.load(open('analysis/calib64/calib-A-export.json')); Lh, hw, R = S.Lh, S.hw, S.R
LM = {
 '1150': {'half': [[862.6,224.0],[862.6,250],[866.6,330],[870.5,420],[873.8,520],[879.3,640],[882.4,719]],
          'pts': {'C_far': ([864.5,271.3], (Lh,-R)), 'C_near': ([869.5,389.5], (Lh,R)), 'spot': ([866.5,314.0], (Lh,0))},
          'arc': [[600,286.7],[700,276.0],[1000,274.7],[1150,288.0],[1250,356.2],[1200,369.0],[1050,386.2],[750,385.3],[600,369.6],[540,357.5],[493.5,316]],
          'far': [[60,223.0],[250,224.6],[400,225.0],[650,225.0],[1000,223.0],[1100,222.0],[1200,221.4]]},
 '0980': {'half': [[74.5,223.6],[76.8,250],[90.0,330],[107.1,450],[120.2,550],[133.4,650],[141.5,719]],
          'pts': {'C_far': ([81.5,274.5], (Lh,-R)), 'C_near': ([100.0,401.7], (Lh,R)), 'spot': ([90.0,320.8], (Lh,0)), 'C_right': ([501.6,310.0], (Lh-R,0))},
          'arc': [[200,270.6],[380,275.7],[485.5,295],[470.5,334],[360,365.6],[260,383.9],[160,395.5],[40,406.2],[40,277.0]],
          'far': [[30,225.0],[300,215.0],[600,203.2],[800,193.0],[950,185.0]]}}
# C_right in 0980: 카메라 쪽에서 본 서클 오른쪽 끝 = 오른쪽 골문 쪽(X 작은 쪽). 접점이라 정확한 세계 점이 아니므로 아래에서 원 위 점으로만 쓴다.
LM['0980']['arc'].append(LM['0980']['pts'].pop('C_right')[0])
def poly(name):
    if name == 'half': return np.array([[Lh, y, 0] for y in np.linspace(-hw, hw, 600)])
    if name == 'far': return np.array([[x, -hw, 0] for x in np.linspace(0, 2 * Lh, 900)])
    if name == 'arc': return np.array([[Lh + R * math.cos(t), R * math.sin(t), 0] for t in np.linspace(0, 2 * math.pi, 720)])
keys = list(LM)
def cams(x):
    C = list(x[:3]); return C, {k: {'C': C, 'pan': x[3+4*i], 'tilt': x[4+4*i], 'roll': x[5+4*i], 'f': x[6+4*i]} for i, k in enumerate(keys)}
def res(x, detail=False):
    C, cs = cams(x); r = []; det = {}
    for k in keys:
        c = cs[k]; d = LM[k]
        for name in ('half', 'arc', 'far'):
            q, ok = S.proj(c, poly(name)); q = q[ok]
            e = [float(np.min(np.hypot(q[:, 0] - u, q[:, 1] - v))) if len(q) else 500.0 for u, v in d[name]]
            r += e; det[(k, name)] = e
        for nm, (uv, XY) in d['pts'].items():
            q, ok = S.proj(c, np.array([[XY[0], XY[1], 0.0]]))
            r += [q[0, 0] - uv[0], q[0, 1] - uv[1]]; det[(k, nm)] = [round(float(q[0, 0] - uv[0]), 1), round(float(q[0, 1] - uv[1]), 1)]
    return (np.array(r), det) if detail else np.array(r)
C0 = cal['cam']['C']; best = None
for dC in ([0, 0, 0], [-5, 0, 1], [5, 0, 1], [0, 5, 2], [0, -3, 0]):
    for p1, p2 in ((-1.83, -2.2), (-1.7, -2.3), (-1.95, -2.1)):
        x0 = [C0[0] + dC[0], C0[1] + dC[1], C0[2] + dC[2], p1, .19, 0, 2200, p2, .13, 0, 2400]
        s = least_squares(res, x0, loss='soft_l1', f_scale=2, max_nfev=2000, x_scale=[1, 1, 1, .01, .01, .01, 100, .01, .01, .01, 100])
        m = float(np.sqrt(np.mean(s.fun ** 2)))
        if best is None or s.cost < best[0]: best = (s.cost, s.x, m)
cost, x, m = best; C, cs = cams(x); r, det = res(x, True)
print('C', [round(v, 2) for v in C], 'A C', [round(v, 2) for v in C0], 'rms px', round(float(np.sqrt(np.mean(r ** 2))), 2), 'max', round(float(np.max(np.abs(r))), 2))
for k in keys: print(k, {kk: round(float(v), 4) for kk, v in cs[k].items() if kk != 'C'})
for kk, v in det.items(): print(kk, v if isinstance(v[0], float) is False else [round(e, 1) for e in v])
json.dump({'C': C, 'cams': cs, 'rms_px': float(np.sqrt(np.mean(r ** 2)))}, open('analysis/calib64/bfit_lm.json', 'w'), indent=1)
