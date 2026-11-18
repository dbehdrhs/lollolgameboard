"""경기장 보정용 고정 위치 회전·줌(PTZ) 카메라 모델 — 작업 qitem-20261117103119-e4fbb358fc929750.

경기장 좌표(미터, **가정 치수 기준**): 원점 = 오른쪽(1Q 179초 장면의) 골문 가운데 골라인 위,
X = 골라인에서 경기장 안쪽(하프라인 방향), Y = 골라인을 따라 카메라 쪽 터치라인 방향, Z = 위.
카메라: 위치 C(고정), 수평 방향 pan, 아래 기울기 tilt, 화면 회전 roll, 초점 f(px), 주점 = 화면 가운데,
방사 왜곡 k1(선택, 정규화 좌표 x_d = x(1 + k1 r²)). 폰 광각 렌즈라 화면 가장자리에서 왜곡이 크다.
표준 라이브러리만 쓴다(작전판 내보내기에서도 같은 함수를 쓴다).
"""
from __future__ import annotations

import math

W, H = 1280, 720
CX, CY = W / 2, H / 2

# 가정 치수(표준 경기장 표시, 실제 치수 모름). 앱에서 바꿀 수 있는 값은 길이·폭뿐이고 박스는 표준을 가정한다.
DIMS = {'goal_w': 7.32, 'goal_area_d': 5.5, 'goal_area_w': 18.32, 'box_d': 16.5, 'box_w': 40.32, 'spot': 11.0, 'arc_r': 9.15, 'circle_r': 9.15}


def axes(pan, tilt, roll):
    """카메라 축(세계 좌표의 단위 벡터): 오른쪽 xc, 아래 yc, 앞 zc."""
    d = (math.cos(tilt) * math.cos(pan), math.cos(tilt) * math.sin(pan), -math.sin(tilt))
    r = (d[1], -d[0], 0.0)                     # d × (0,0,1)
    n = math.hypot(r[0], r[1]) or 1e-12
    r = (r[0] / n, r[1] / n, 0.0)
    u = (d[1] * r[2] - d[2] * r[1], d[2] * r[0] - d[0] * r[2], d[0] * r[1] - d[1] * r[0])   # d × r (아래)
    c, s = math.cos(roll), math.sin(roll)
    xc = tuple(c * a + s * b for a, b in zip(r, u))
    yc = tuple(-s * a + c * b for a, b in zip(r, u))
    return xc, yc, d


def project(cam, P):
    """세계 점 → 화면 px. 카메라 뒤면 None. cam = {C:[x,y,z], pan, tilt, roll, f}."""
    xc, yc, zc = axes(cam['pan'], cam['tilt'], cam['roll'])
    v = [P[0] - cam['C'][0], P[1] - cam['C'][1], (P[2] if len(P) > 2 else 0.0) - cam['C'][2]]
    z = sum(a * b for a, b in zip(zc, v))
    if z <= 1e-6:
        return None
    xn, yn = sum(a * b for a, b in zip(xc, v)) / z, sum(a * b for a, b in zip(yc, v)) / z
    k = 1 + cam.get('k1', 0.0) * (xn * xn + yn * yn)
    return (CX + cam['f'] * xn * k, CY + cam['f'] * yn * k)


def undistort(cam, p):
    """화면 px → 왜곡을 뺀 정규화 좌표(반복 근사)."""
    xd, yd = (p[0] - CX) / cam['f'], (p[1] - CY) / cam['f']
    k1 = cam.get('k1', 0.0)
    xn, yn = xd, yd
    for _ in range(20):
        k = 1 + k1 * (xn * xn + yn * yn)
        xn, yn = xd / k, yd / k
    return xn, yn


def backproject(cam, p, z0=0.0):
    """화면 px → 높이 z0 평면 위 세계 점. 지평선 위(평면과 안 만남)면 None."""
    xc, yc, zc = axes(cam['pan'], cam['tilt'], cam['roll'])
    a, b = undistort(cam, p)
    ray = [zc[k] + a * xc[k] + b * yc[k] for k in range(3)]
    if ray[2] >= -1e-9:
        return None
    t = (z0 - cam['C'][2]) / ray[2]
    return (cam['C'][0] + t * ray[0], cam['C'][1] + t * ray[1])


def step(cam, m):
    """기존 프레임 간 움직임(화면 이동 tx,ty px + 배율 s, 화면 가운데 기준)을 회전·줌으로 바꿔 다음 프레임 카메라를 만든다.
    이전 화면의 점 q가 다음 화면에서 c + s(q - c) + t 로 보인다(analysis/board_export.CameraFrame과 같은 정의).
    → 다음 화면 가운데에 보이는 것은 이전 화면 (c - t/s) 에 있던 방향. 그 방향을 새 광축으로, 초점은 f·s."""
    s = m['scale']
    q = (CX - m['tx_px'] / s, CY - m['ty_px'] / s)
    xc, yc, zc = axes(cam['pan'], cam['tilt'], cam['roll'])
    a, b = (q[0] - CX) / cam['f'], (q[1] - CY) / cam['f']
    ray = [zc[k] + a * xc[k] + b * yc[k] for k in range(3)]
    n = math.sqrt(sum(v * v for v in ray))
    ray = [v / n for v in ray]
    return {**cam, 'pan': math.atan2(ray[1], ray[0]), 'tilt': -math.asin(max(-1.0, min(1.0, ray[2]))), 'f': cam['f'] * s}


def view_polygon(cam, max_dist=150.0, n=24):
    """현재 화면이 보는 지면 범위(사다리꼴 근사): 화면 테두리를 지면에 되돌린 다각형. 지평선 위 부분은 max_dist에서 자른다."""
    pts = []
    border = ([(W * k / n, H) for k in range(n + 1)] + [(W, H - H * k / n) for k in range(1, n + 1)]
              + [(W - W * k / n, 0) for k in range(1, n + 1)] + [(0, H * k / n) for k in range(1, n)])
    for p in border:
        g = backproject(cam, p)
        if g is None or math.hypot(g[0] - cam['C'][0], g[1] - cam['C'][1]) > max_dist:
            # 지평선 너머: 카메라에서 그 방향으로 max_dist 지점
            xc, yc, zc = axes(cam['pan'], cam['tilt'], cam['roll'])
            a, b = (p[0] - CX) / cam['f'], (p[1] - CY) / cam['f']
            ray = [zc[k] + a * xc[k] + b * yc[k] for k in range(2)]
            n2 = math.hypot(*ray) or 1e-9
            g = (cam['C'][0] + max_dist * ray[0] / n2, cam['C'][1] + max_dist * ray[1] / n2)
        pts.append(g)
    return pts


def template(half_len, half_w, dims=DIMS, arc_steps=24):
    """경기장 선(지면 다각선 목록, 오른쪽 절반 + 하프라인·센터서클). half_len = 골라인→하프라인 거리."""
    d = dims
    gw, ga_d, ga_w, b_d, b_w = d['goal_w'] / 2, d['goal_area_d'], d['goal_area_w'] / 2, d['box_d'], d['box_w'] / 2
    lines = {
        'goal_line': [(0, -half_w), (0, half_w)],
        'goal_area': [(0, -ga_w), (ga_d, -ga_w), (ga_d, ga_w), (0, ga_w)],
        'penalty_box': [(0, -b_w), (b_d, -b_w), (b_d, b_w), (0, b_w)],
        'halfway': [(half_len, -half_w), (half_len, half_w)],
        'touch_far': [(0, -half_w), (half_len, -half_w)],
        'touch_near': [(0, half_w), (half_len, half_w)],
    }
    a0 = math.acos((b_d - d['spot']) / d['arc_r'])
    lines['penalty_arc'] = [(d['spot'] + d['arc_r'] * math.cos(t), d['arc_r'] * math.sin(t)) for t in [-a0 + 2 * a0 * k / arc_steps for k in range(arc_steps + 1)]]
    lines['center_circle'] = [(half_len + d['circle_r'] * math.cos(t), d['circle_r'] * math.sin(t)) for t in [2 * math.pi * k / 48 for k in range(49)]]
    lines['posts'] = [(0, -gw), (0, gw)]
    return lines


def inverse_motion(m):
    """다음→이전 프레임 움직임(step의 역)."""
    s = m['scale']
    return {'scale': 1 / s, 'tx_px': -m['tx_px'] / s, 'ty_px': -m['ty_px'] / s}


def chain(ref_cam, ref_index, motions, lo, hi):
    """기준 프레임 카메라를 같은 좌표 구간 [lo, hi] 전체로 잇는다. motions[i] = (i-1 → i) 움직임.
    움직임 값이 없는 프레임에서는 멈춘다(그 너머는 None)."""
    cams = {ref_index: ref_cam}
    cam = ref_cam
    for i in range(ref_index + 1, hi + 1):
        m = motions.get(i)
        if m is None:
            break
        cam = step(cam, m); cams[i] = cam
    cam = ref_cam
    for i in range(ref_index, lo, -1):
        m = motions.get(i)
        if m is None:
            break
        cam = step(cam, inverse_motion(m)); cams[i - 1] = cam
    return cams
