# #64 A 고정 카메라 보정(프로젝트 폴더에서 Windows Python: grab.py video/261206_01/WIZZ6811.MOV analysis/work/m64 125 7500 17500 30000 → background.py → fit.py → export.py(WSL python3, numpy 없음) → analysis.field_export --fixed analysis/calib64/calib-A-export.json --match 261206_01 --quarter 1 --out app/auto/261206_01/v5):
# 골라인 = 오른쪽 끝 위쪽 흐린 선(골대 두 기둥이 선 곳). 기둥 바닥 (1049.5,448)·(1147.5,448)을 (0,∓3.66)으로 함께 맞춘다. 선 시작 위치는 사람이 아닌 에이전트가 화면에서 읽은 값.
# 흰 선 마루 점(배경 top-hat) → field_ptz 카메라(위치·방향·초점·k1) + 골라인~하프라인 Lh·반폭 hw 동시 맞춤.
# 세계 좌표(field_ptz와 같음): 원점 = 오른쪽 골문 가운데 골라인, X = 하프라인 쪽, Y = 카메라 쪽 터치라인 쪽. 축척 = 센터 서클 반지름 9.15 m(표준 가정).
import os, sys, json, math, cv2, numpy as np
from scipy.optimize import least_squares
sys.path.insert(0, '.')
from analysis.field_ptz import project, backproject
BG, OUT = os.environ.get('CALIB_BG', 'analysis/work/m64/A-bg.png'), os.environ.get('CALIB_OUT', 'analysis/work/m64')   # #55: 다른 배경으로 같은 맞춤을 돌릴 때만 바꾼다
bg = cv2.imread(BG); g = cv2.cvtColor(bg, cv2.COLOR_BGR2GRAY).astype(np.float32)
th = cv2.morphologyEx(g, cv2.MORPH_TOPHAT, cv2.getStructuringElement(cv2.MORPH_RECT, (9, 9)))
TH = 14
def ridge_y(fy, xs, win=5):   # 세로 방향 마루: 선 y≈fy(x)
    out = []
    for x in xs:
        y0 = int(round(fy(x))); lo, hi = max(0, y0 - win), min(719, y0 + win)
        c = th[lo:hi + 1, x]; i = int(np.argmax(c))
        if c[i] > TH: out.append((float(x), float(lo + i)))
    return out
def ridge_x(fx, ys, win=5):   # 가로 방향 마루: 선 x≈fx(y)
    out = []
    for y in ys:
        x0 = int(round(fx(y))); lo, hi = max(0, x0 - win), min(1279, x0 + win)
        c = th[y, lo:hi + 1]; i = int(np.argmax(c))
        if c[i] > TH: out.append((float(lo + i), float(y)))
    return out
import os
CORNER = os.environ.get('CORNER','1')=='1'
obs = {}
obs['halfway'] = ridge_x(lambda y: 0.638 * y + 164.18, range(492, 720, 3))
obs['near'] = ridge_y(lambda x: -0.2746 * x + 945.85, range(815, 1280, 6))
obs['goal'] = ridge_y(lambda x: 448 if x < 1190 else 442, range(860, 1280, 6), win=3)
obs['far'] = ridge_y(lambda x: 460, range(780, 870, 4), win=4)
if os.environ.get('CALIB_BOX') == '1':   # #55 5절: 골문 앞 아래쪽 선을 페널티 박스 앞선(16.5 m)으로 묶어 길이를 정해 본다
    obs['box'] = ridge_y(lambda x: 461 + 0.03 * (x - 900), range(880, 1271, 6), win=4)
# 센터 서클: 에이전트 타원 주변 위·아래 호(하프라인 근처 제외)
circ = []
for x in range(300, 660, 3):
    for lo, hi in ((488, 525), (520, 562)):
        c = th[lo:hi, x]; i = int(np.argmax(c))
        if c[i] > 18 and abs(x - (0.638 * (lo + i) + 164.18)) > 8: circ.append((float(x), float(lo + i)))
obs['circle'] = circ
print({k: len(v) for k, v in obs.items()})
R = 9.15
def world(name, Lh, hw):
    if name == 'halfway': return [(Lh, y, 0) for y in np.linspace(-hw, hw, 400)]
    if name == 'near': return [(x, hw, 0) for x in np.linspace(-2, Lh + 2, 400)]
    if name == 'far': return [(x, -hw, 0) for x in np.linspace(-2, Lh + 2, 400)]
    if name == 'goal': return [(0, y, 0) for y in np.linspace(-hw - 2, hw + 2, 400)]
    if name == 'box': return [(16.5, y, 0) for y in np.linspace(-20.16, 20.16, 400)]
    if name == 'circle': return [(Lh + R * math.cos(t), R * math.sin(t), 0) for t in np.linspace(0, 2 * math.pi, 360)]
def cam_of(p):
    pan, tilt, roll, f, k1, cx, cy, cz, Lh, hw = p
    return {'C': [cx, cy, cz], 'pan': pan, 'tilt': tilt, 'roll': roll, 'f': f, 'k1': k1}, Lh, hw
def resid(p):
    cam, Lh, hw = cam_of(p); r = []
    for name, pts in obs.items():
        poly = [project(cam, P) for P in world(name, Lh, hw)]
        poly = np.array([q for q in poly if q is not None and -400 < q[0] < 1700 and -400 < q[1] < 1200])
        for (x, y) in pts:
            if len(poly) < 2: r.append(50.0); continue
            r.append(float(np.min(np.hypot(poly[:, 0] - x, poly[:, 1] - y))))
    # 먼 오른쪽 모서리(869,463) = (0,-hw)
    if CORNER:
        q = project(cam, (0, -hw, 0)); r += [50.0, 50.0] if q is None else [q[0] - 840, q[1] - 449]
    # 골대 기둥 바닥(화면 세로 밝은 기둥 x 1049·1148, 위쪽 선 y 448) = (0, ∓3.66): 기둥 하나에 선 점 10개 무게
    for P, (u, v) in (((0, -3.66, 0), (1049.5, 448)), ((0, 3.66, 0), (1147.5, 448))):
        q = project(cam, P); r += [50.0, 50.0] * 10 if q is None else [q[0] - u, q[1] - v] * 10
    return np.array(r)
FIX = {i: float(os.environ[k]) for i, k in ((8, 'CALIB_LH'), (9, 'CALIB_HW')) if os.environ.get(k)}   # #55 7절: 구장 치수를 알 때 그 값으로 묶는다
LO, HI = [-math.pi, -0.2, -0.3, 200, -0.6, 0, 0, 0.5, 20, 12], [0, 0.6, 0.3, 2000, 0.3, 120, 80, 25, 80, 45]
for i, v in FIX.items():
    LO[i], HI[i] = v - 1e-6, v + 1e-6
best = None
for Lh0 in (40, 50):
    for hw0 in (22, 30):
        for f0 in (450, 650):
            p0 = [math.atan2(-1, -0.25), 0.08, 0.03, f0, -0.05, Lh0, hw0 + 4, 3.0, Lh0, hw0]
            for i, v in FIX.items():
                p0[i] = v
            s = least_squares(resid, p0, loss='soft_l1', f_scale=2.0, max_nfev=400, bounds=(LO, HI))
            r = resid(s.x); med = float(np.median(np.abs(r)))
            if best is None or med < best[0]: best = (med, s.x, r)
med, p, r = best
cam, Lh, hw = cam_of(p)
per = {}; k = 0
for name, pts in obs.items():
    per[name] = round(float(np.median(r[k:k + len(pts)])), 2); k += len(pts)
print('median px', round(med, 2), 'p90', round(float(np.percentile(np.abs(r), 90)), 2), per)
print('cam', {kk: (round(v, 4) if isinstance(v, float) else [round(x, 2) for x in v]) for kk, v in cam.items()}, 'Lh', round(Lh, 2), 'hw', round(hw, 2))
# 화면 아래 모서리·가운데가 지면 어디인지(점검)
for pt in [(0, 719), (640, 719), (1279, 719), (100, 520), (640, 470), (1200, 480)]:
    gpt = backproject(cam, pt); print(pt, None if gpt is None else (round(gpt[0], 1), round(gpt[1], 1)))
json.dump({'cam': cam, 'half_len': Lh, 'half_w': hw, 'median_px': med, 'per_line_median_px': per, 'n_points': {k2: len(v) for k2, v in obs.items()}, 'obs': obs},
          open(OUT + '/calib-A-posts' + ('' if CORNER else '-nc') + '.json', 'w'))
# 겹침 그림
ov = bg.copy()
for name in obs:
    poly = [project(cam, P) for P in world(name, Lh, hw)]
    pts = np.array([q for q in poly if q is not None and -50 < q[0] < 1330 and -50 < q[1] < 770], np.int32)
    if len(pts) > 1: cv2.polylines(ov, [pts], name == 'circle', (255, 0, 255), 1)
for pts in obs.values():
    for x, y in pts: cv2.circle(ov, (int(x), int(y)), 1, (0, 255, 255), -1)
cv2.imwrite(OUT + '/calib-A-posts-overlay.png', ov)
