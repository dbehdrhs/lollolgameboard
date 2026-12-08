# #64 B(회전·줌) 카메라 공용: 경기장 선 모델·투영·흰 선 마스크. 세계 = A 보정 좌표·치수(calib-A-export.json).
# 선: 하프라인, 센터 서클, 양 터치라인, 양 골라인. 벌칙 구역은 크기를 몰라 쓰지 않는다.
# search·refine·joint(흰 선 전역 탐색)는 B 시험 6장 중 5장을 광고판·다른 선에 붙였다(2026-12-09). 기록으로 남기고 btrack은 쓰지 않는다.
import sys, os, json, math
import numpy as np, cv2
from scipy.optimize import least_squares
from scipy.ndimage import map_coordinates
sys.path.insert(0, '.')
from analysis.field_ptz import axes

CAP = 25.0
cal = json.load(open('analysis/calib64/calib-A-export.json'))
Lh, hw, R = cal['dims']['goal_line_to_halfway'], cal['dims']['width'] / 2, cal['dims']['circle_r']
L = 2 * Lh
OVERLAY = [(40, 668, 165, 716), (1085, 640, 1270, 705), (0, 695, 12, 720)]   # B 시계·워터마크(에이전트 판독, 여유 10px)


def model(step=0.4):
    segs = [[(Lh, -hw), (Lh, hw)], [(0, hw), (L, hw)], [(0, -hw), (L, -hw)], [(0, -hw), (0, hw)], [(L, -hw), (L, hw)]]
    pts = []
    for (x0, y0), (x1, y1) in segs:
        n = int(math.hypot(x1 - x0, y1 - y0) / step)
        pts += [(x0 + (x1 - x0) * k / n, y0 + (y1 - y0) * k / n) for k in range(n + 1)]
    pts += [(Lh + R * math.cos(t), R * math.sin(t)) for t in np.linspace(0, 2 * math.pi, int(2 * math.pi * R / step))]
    return np.array([[x, y, 0.0] for x, y in pts])


P = model()


def proj(cam, P):
    xc, yc, zc = [np.array(v) for v in axes(cam['pan'], cam['tilt'], cam['roll'])]
    v = P - np.asarray(cam['C']); z = v @ zc
    ok = z > 1.0; z = np.where(ok, z, 1.0)
    return np.c_[640 + cam['f'] * (v @ xc) / z, 360 + cam['f'] * (v @ yc) / z], ok


def grass_of(img):
    """잔디 영역: 초록(H 30–95, S≥40, V≥40)을 크게 닫고 가장 큰 덩어리 + 구멍 메움. 광고판·펜스·건물·하늘의 흰색을 빼려는 것."""
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    gm = ((hsv[..., 0] >= 30) & (hsv[..., 0] <= 95) & (hsv[..., 1] >= 40) & (hsv[..., 2] >= 40)).astype(np.uint8)
    gm = cv2.morphologyEx(gm, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (31, 31)))
    n, lab, st, _ = cv2.connectedComponentsWithStats(gm)
    if n <= 1:
        return gm.astype(bool)
    k = 1 + int(np.argmax(st[1:, cv2.CC_STAT_AREA]))
    big = (lab == k).astype(np.uint8)
    cnts, _ = cv2.findContours(big, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    fill = np.zeros_like(big); cv2.drawContours(fill, cnts, -1, 1, -1)
    return cv2.erode(fill, np.ones((5, 5), np.uint8)).astype(bool)


def white_dt(img, boxes=()):
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32)
    th = cv2.morphologyEx(g, cv2.MORPH_TOPHAT, cv2.getStructuringElement(cv2.MORPH_RECT, (15, 15)))
    # 프레임마다 문턱: 넓은 화면은 잔디가 옅고 밝다(S 중앙 62–80, V 150–184). 주변보다 밝고(top-hat 상위 3%·25 이상) 주변 잔디보다 채도가 20 낮은 픽셀
    s_loc = cv2.medianBlur(hsv[..., 1], 31).astype(np.int16)
    m = (th > max(25.0, float(np.percentile(th, 97)))) & (hsv[..., 1].astype(np.int16) < s_loc - 20) & grass_of(img)
    for x0, y0, x1, y1 in OVERLAY:
        m[y0:y1, x0:x1] = False
    for b in boxes:
        x0, y0, x1, y1 = [int(round(t)) for t in b]; m[max(0, y0 - 4):y1 + 6, max(0, x0 - 6):x1 + 6] = False
    return np.minimum(cv2.distanceTransform((~m).astype(np.uint8), cv2.DIST_L2, 3), CAP), m


def resid(cam, dt):
    q, ok = proj(cam, P)
    ins = ok & (q[:, 0] > 2) & (q[:, 0] < 1278) & (q[:, 1] > 2) & (q[:, 1] < 718)
    return q, ins


def score(cam, dt):
    q, ins = resid(cam, dt)
    if ins.sum() < 60:
        return CAP, int(ins.sum())
    return float(np.median(map_coordinates(dt, [q[ins, 1], q[ins, 0]], order=1))), int(ins.sum())


def search(C, dt):
    best = []
    for pan in np.arange(-3.1, -0.05, 0.02):
        for tilt in np.arange(0.03, 0.24, 0.02):
            for f in (900, 1150, 1450, 1800, 2300, 2900):
                c = {'C': C, 'pan': pan, 'tilt': tilt, 'roll': 0.0, 'f': f}
                med, n = score(c, dt)
                if n >= 120:
                    best.append((med - 0.001 * min(n, 1500), c))
    best.sort(key=lambda t: t[0])
    return [c for _, c in best[:10]]


def refine(c0, dt):
    def res(x):
        c = {**c0, 'pan': x[0], 'tilt': x[1], 'roll': x[2], 'f': x[3]}
        q, ins = resid(c, dt)
        r = np.full(len(P), 0.0)
        if ins.sum() < 60:
            return np.full(len(P), CAP)
        r[ins] = map_coordinates(dt, [q[ins, 1], q[ins, 0]], order=1)
        return r
    r = least_squares(res, [c0['pan'], c0['tilt'], 0.0, c0['f']], loss='soft_l1', f_scale=3.0, max_nfev=120, diff_step=[1e-3] * 4)
    return {**c0, 'pan': float(r.x[0]), 'tilt': float(r.x[1]), 'roll': float(r.x[2]), 'f': float(r.x[3])}


def joint(C0, cams, dts):
    def unpack(x):
        C = list(x[:3]); return C, [{'C': C, 'pan': x[3 + 4 * i], 'tilt': x[4 + 4 * i], 'roll': x[5 + 4 * i], 'f': x[6 + 4 * i]} for i in range(len(cams))]
    def res(x):
        C, cs = unpack(x); out = []
        for c, dt in zip(cs, dts):
            q, ins = resid(c, dt); r = np.full(len(P), 0.0)
            r[ins] = map_coordinates(dt, [q[ins, 1], q[ins, 0]], order=1)
            out.append(r if ins.sum() >= 60 else np.full(len(P), CAP))
        return np.concatenate(out)
    x0 = list(C0) + [v for c in cams for v in (c['pan'], c['tilt'], c['roll'], c['f'])]
    r = least_squares(res, x0, loss='soft_l1', f_scale=3.0, max_nfev=300, diff_step=1e-3)
    return unpack(r.x)
