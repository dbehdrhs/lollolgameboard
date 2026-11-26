"""#22 방안 A: 3D 기하 시뮬레이션(그림을 그리지 않는다). 추적 로직(가림·킥·굴절·아웃) 평가용 정답을 자동으로 만든다.

규칙(문서 docs/research/ball-tracking-22.md에 같은 내용):
- 카메라: 실제 1Q 기준 화면 카메라(map-q1-r3drk 기준 화면 0: 위치·기울기·초점거리)를 쓰고, 좌우 회전(pan)만 공을 따라간다(시간 상수 0.6초 지연).
  좌표는 맞춤 좌표(m): 길이 2×41.7 m, 터치라인 ±25.2 m(관측 흰 선 기준).
- 선수 22명 + 심판 1명: 반지름 0.3 m, 키 1.75 m 원기둥. 공 주변으로 모이며 최대 7 m/s로 움직인다.
- 공: 지름 0.22 m. 굴러갈 때 감속 1.2 m/s² + 0.015·v², 공중에서는 중력과 공기 저항 0.01·v², 튀면 수직 속도 0.5배·수평 0.8배.
- 장면(6–10초): pass(짧은 패스 8–15 m/s), kick(강한 킥 20–30 m/s, 절반은 뜬 공), occlusion(드리블하는 공을 다른 선수가 0.5–2초 가림),
  deflect(패스·킥 중 다른 선수 터치로 방향 40–120° 꺾임), out(터치라인·골라인 밖으로).
- 정답(25fps 매 프레임): 공 지면 위치, 높이, 화면 안·가려짐·경기장 밖 여부. 가려짐 = 공 중심이 카메라 쪽에 더 가까운 선수 상자 안.
- 가짜 검출(실제 검출기 경향 흉내): 보이는 공을 크기·흐림에 따른 확률로 찾고, 점수는 높음(≥0.3)/낮음으로 나눈다.
  오검출은 신발(발 근처)·머리·잔디 잡음. 확률은 holdout-v2 기준선(B2t 공 재현율 약 56%, 정밀도 약 74%)에 맞춰 calibrate()로 정했다.
  검출 화면 점은 지면(z=0)으로 역투영하므로 뜬 공은 지면 투영 오차가 생긴다(측정만 한다).
- E 재탐색 흉내: 놓친 동안 예측 위치 주변(정사각 280 px)을 표본 사이 프레임까지 다시 찾는다. 확대 효과는 가정하지 않고 같은 검출 확률을 쓴다(보수적).
"""
from __future__ import annotations

import json
import math
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from analysis.field_ptz import project, backproject, W as IW, H as IH  # noqa: E402

FPS = 25
BALL_D = 0.22
HALF_LEN = 41.72
HALF_W = 25.2
DIMS = {'length': 2 * HALF_LEN, 'width': 2 * HALF_W}
PLAYER_R, PLAYER_H = 0.3, 1.75
TYPES = ('pass', 'kick', 'occlusion', 'deflect', 'out')
# 가짜 검출 확률(calibrate()로 맞춘 값)
DET = dict(base=0.32, per_px=0.045, blur=0.012, high=0.78, shoe=0.035, shoe_high=0.3, head=0.004, noise=0.45, noise_high=0.08, pos_sigma=1.0, size_sigma=0.15)


def base_cam():
    mp = json.loads((ROOT / 'analysis/work/field/map-q1-r3drk.json').read_text(encoding='utf-8'))
    c = mp['anchors']['0']['cam']
    return {'C': list(c['C']), 'pan': c['pan'], 'tilt': c['tilt'], 'roll': c['roll'], 'f': c['f'], 'k1': c.get('k1', 0.0)}


def pan_to(cam, P):
    """P가 화면 가로 가운데에 오게 하는 pan(한 번의 뉴턴 단계 반복)."""
    c = dict(cam)
    for _ in range(4):
        p = project(c, P)
        if p is None:
            c['pan'] += math.pi; continue
        e = (p[0] - IW / 2) / c['f']
        c2 = dict(c); c2['pan'] += 1e-3
        p2 = project(c2, P)
        if p2 is None:
            break
        d = (p2[0] - p[0]) / c['f'] / 1e-3
        if abs(d) < 1e-6:
            break
        c['pan'] -= e / d
    return c['pan']


class Ball:
    def __init__(self, X, Y):
        self.p = [X, Y, BALL_D / 2]; self.v = [0.0, 0.0, 0.0]; self.held_by = None

    def step(self, dt):
        if self.held_by is not None:
            return
        x, y, z = self.p; vx, vy, vz = self.v
        sp = math.sqrt(vx * vx + vy * vy + vz * vz)
        if z > BALL_D / 2 + 1e-3 or vz > 0:
            drag = 0.01 * sp
            vx -= drag * vx * dt; vy -= drag * vy * dt; vz -= (9.81 + drag * vz) * dt
            z += vz * dt
            if z < BALL_D / 2:
                z = BALL_D / 2
                if abs(vz) > 1.0:
                    vz = -0.5 * vz; vx *= 0.8; vy *= 0.8
                else:
                    vz = 0.0
        else:
            h = math.hypot(vx, vy)
            if h > 0:
                dec = (1.2 + 0.015 * h * h) * dt
                k = max(0.0, h - dec) / h
                vx *= k; vy *= k
        self.p = [x + vx * dt, y + vy * dt, z]; self.v = [vx, vy, vz]

    def kick(self, dirx, diry, speed, vz=0.0):
        n = math.hypot(dirx, diry) or 1.0
        self.held_by = None
        self.v = [dirx / n * speed, diry / n * speed, vz]


def scene(rng, kind, cam0, length_s=None):
    """장면 하나: 프레임별 정답과 가짜 검출 입력(화면 px)을 만든다."""
    n = int(FPS * (length_s or rng.uniform(6, 10)))
    # 공 시작: 경기장 안 무작위(터치라인·골라인에서 5 m 안쪽), 카메라 쪽 터치라인(Y+)이 가까움
    bx, by = rng.uniform(8, 2 * HALF_LEN - 8), rng.uniform(-HALF_W + 5, HALF_W - 5)
    if kind == 'out':
        if rng.random() < 0.6:
            by = rng.choice([-1, 1]) * rng.uniform(HALF_W - 12, HALF_W - 4)
        else:
            bx = rng.choice([rng.uniform(6, 16), rng.uniform(2 * HALF_LEN - 16, 2 * HALF_LEN - 6)])
    ball = Ball(bx, by)
    players = []
    for k in range(23):
        ang, rr = rng.uniform(0, 2 * math.pi), rng.uniform(2, 30)
        players.append({'p': [min(2 * HALF_LEN, max(0, bx + rr * math.cos(ang))), min(HALF_W, max(-HALF_W, by + rr * math.sin(ang)))],
                        'off': (rng.uniform(-15, 15), rng.uniform(-10, 10)), 'v': [0.0, 0.0], 'ref': k == 22})
    carrier = players[0]; carrier['p'] = [bx - 0.5, by]; ball.held_by = 0
    events, occluder = [], None
    t_kick = rng.uniform(1.0, 2.0)
    plan = {'kind': kind}
    if kind == 'occlusion':
        plan['occl_start'] = rng.uniform(1.5, 3.0); plan['occl_len'] = rng.uniform(0.5, 2.0)
        occluder = players[1]
    cam = dict(cam0); cam['pan'] = pan_to(cam, (bx, by, 0))
    dribble_dir = (rng.uniform(-1, 1), rng.uniform(-1, 1))
    frames = []
    deflected = False
    for fi in range(n):
        t = fi / FPS
        # 사건
        if ball.held_by is not None and t >= t_kick and kind in ('pass', 'kick', 'deflect', 'out'):
            if kind == 'pass':
                tgt = players[rng.randrange(1, 22)]['p']; ang = math.atan2(tgt[1] - by, tgt[0] - bx)
                ball.kick(math.cos(ang), math.sin(ang), rng.uniform(8, 15)); plan['speed'] = ball.v[:2]
            elif kind in ('kick', 'deflect'):
                ang = rng.uniform(0, 2 * math.pi); sp = rng.uniform(20, 30) if kind == 'kick' else rng.uniform(10, 25)
                vz = rng.uniform(6, 12) if (kind == 'kick' and rng.random() < 0.5) else 0.0
                ball.kick(math.cos(ang), math.sin(ang), sp, vz); plan['lofted'] = vz > 0
                if kind == 'deflect':
                    plan['t_deflect'] = t + rng.uniform(0.3, 0.9)
            else:   # out
                if abs(ball.p[1]) > HALF_W - 13:
                    ang = math.atan2(math.copysign(1, ball.p[1]), rng.uniform(-0.8, 0.8))
                else:
                    ang = math.atan2(rng.uniform(-0.5, 0.5), -1 if ball.p[0] < HALF_LEN else 1)
                ball.kick(math.cos(ang), math.sin(ang), rng.uniform(12, 25))
            events.append((fi, 'kick'))
        if kind == 'deflect' and not deflected and 't_deflect' in plan and t >= plan['t_deflect']:
            sp = math.hypot(ball.v[0], ball.v[1]) * rng.uniform(0.6, 1.0)
            ang = math.atan2(ball.v[1], ball.v[0]) + rng.choice([-1, 1]) * math.radians(rng.uniform(40, 120))
            ball.v[0], ball.v[1] = sp * math.cos(ang), sp * math.sin(ang)
            deflected = True; events.append((fi, 'deflect'))
            # 터치한 선수를 공 옆에 둔다
            players[2]['p'] = [ball.p[0] + 0.4, ball.p[1] + 0.2]
        # 드리블(공을 가진 선수)
        if ball.held_by is not None:
            sp = 4.0 if kind == 'occlusion' else 2.0
            n_ = math.hypot(*dribble_dir) or 1
            carrier['p'][0] += dribble_dir[0] / n_ * sp / FPS; carrier['p'][1] += dribble_dir[1] / n_ * sp / FPS
            carrier['p'][0] = min(2 * HALF_LEN - 2, max(2, carrier['p'][0])); carrier['p'][1] = min(HALF_W - 2, max(-HALF_W + 2, carrier['p'][1]))
            ball.p = [carrier['p'][0] + 0.5 * dribble_dir[0] / n_, carrier['p'][1] + 0.5 * dribble_dir[1] / n_, BALL_D / 2]
        ball.step(1 / FPS)
        # 선수 이동
        for k, pl in enumerate(players):
            if pl is carrier and ball.held_by is not None:
                continue
            tx, ty = ball.p[0] + pl['off'][0], ball.p[1] + pl['off'][1]
            if occluder is pl and plan['occl_start'] <= t <= plan['occl_start'] + plan['occl_len']:
                # 카메라와 공 사이(공에서 카메라 쪽 1.5–3 m)에 선다
                C = cam['C']; dx, dy = C[0] - ball.p[0], C[1] - ball.p[1]; dd = math.hypot(dx, dy) or 1
                tx, ty = ball.p[0] + dx / dd * 2.0, ball.p[1] + dy / dd * 2.0
                pl['p'] = [pl['p'][0] + (tx - pl['p'][0]) * 0.5, pl['p'][1] + (ty - pl['p'][1]) * 0.5]
                continue
            dx, dy = tx - pl['p'][0], ty - pl['p'][1]; dd = math.hypot(dx, dy)
            vmax = 7.0 if not pl['ref'] else 5.0
            step = min(dd, vmax / FPS * rng.uniform(0.3, 1.0))
            if dd > 0:
                pl['p'][0] += dx / dd * step; pl['p'][1] += dy / dd * step
        # 카메라: 공을 따라 pan(지연)
        tgt = pan_to(cam, (ball.p[0], ball.p[1], 0))
        prev_pan = cam['pan']
        cam['pan'] += (tgt - cam['pan']) * (1 - math.exp(-1 / FPS / 0.6))
        frames.append(_frame_truth(fi, ball, players, cam, prev_pan))
    return {'kind': kind, 'events': events, 'frames': frames, 'plan': {k: v for k, v in plan.items() if k != 'speed'}}


def _person_box(cam, pl):
    foot = project(cam, (pl['p'][0], pl['p'][1], 0)); head = project(cam, (pl['p'][0], pl['p'][1], PLAYER_H))
    if foot is None or head is None:
        return None
    d = math.dist(cam['C'], (pl['p'][0], pl['p'][1], PLAYER_H / 2))
    hw = PLAYER_R * cam['f'] / d
    return [foot[0] - hw, head[1], foot[0] + hw, foot[1]], d


def _frame_truth(fi, ball, players, cam, prev_pan):
    bp = project(cam, ball.p)
    bd = math.dist(cam['C'], ball.p)
    size = BALL_D * cam['f'] / bd
    in_img = bp is not None and 0 <= bp[0] < IW and 0 <= bp[1] < IH
    boxes, occl = [], False
    for pl in players:
        r = _person_box(cam, pl)
        if r is None:
            continue
        b, d = r
        if b[2] < 0 or b[0] > IW or b[3] < 0 or b[1] > IH:
            continue
        boxes.append(b)
        if bp and d < bd - 0.2 and b[0] + 0.15 * (b[2] - b[0]) <= bp[0] <= b[2] - 0.15 * (b[2] - b[0]) and b[1] <= bp[1] <= b[3]:
            occl = True
    in_pitch = -0.11 <= ball.p[0] <= 2 * HALF_LEN + 0.11 and abs(ball.p[1]) <= HALF_W + 0.11
    # 카메라 움직임(B2t 전파용): 화면 가운데 지면 점의 이동
    c_prev = dict(cam); c_prev['pan'] = prev_pan
    ref = backproject(c_prev, (IW / 2, IH * 0.6))
    m = {'tx_px': 0.0, 'ty_px': 0.0, 'scale': 1.0, 'histL1': 0.0}
    if ref:
        a, b = project(c_prev, (ref[0], ref[1], 0)), project(cam, (ref[0], ref[1], 0))
        if a and b:
            m = {'tx_px': b[0] - a[0], 'ty_px': b[1] - a[1], 'scale': 1.0, 'histL1': 0.0}
    return {'i': fi, 'X': ball.p[0], 'Y': ball.p[1], 'Z': ball.p[2], 'px': bp, 'size': size, 'in_img': in_img, 'occluded': occl,
            'in_pitch': in_pitch, 'visible': in_img and not occl and in_pitch or (in_img and not occl and not in_pitch and False),
            'seen': in_img and not occl, 'speed_px': None, 'boxes': boxes, 'cam': {k: (list(v) if isinstance(v, list) else v) for k, v in cam.items()}, 'motion': m,
            'held': ball.held_by is not None}


def detect(rng, fr, prev_px, det=DET, roi=None):
    """가짜 검출기: 프레임 정답 → 공 후보 [{bbox_px, score, raw_class}]. roi=(x0,y0,x1,y1)이면 그 안만 찾는다(E)."""
    out = []
    inside = (lambda p: p is not None and roi[0] <= p[0] < roi[2] and roi[1] <= p[1] < roi[3]) if roi else (lambda p: p is not None)
    area = 1.0 if not roi else max(0.0, (roi[2] - roi[0]) * (roi[3] - roi[1])) / (IW * IH)
    if fr['seen'] and inside(fr['px']):
        blur = math.dist(fr['px'], prev_px) if prev_px else 0.0
        p = min(0.92, max(0.03, det['base'] + det['per_px'] * fr['size'] - det['blur'] * blur))
        if rng.random() < p:
            sc = rng.uniform(0.3, 0.95) if rng.random() < det['high'] else rng.uniform(0.05, 0.3)
            s = fr['size'] * math.exp(rng.gauss(0, det['size_sigma']))
            cx, cy = fr['px'][0] + rng.gauss(0, det['pos_sigma']), fr['px'][1] + rng.gauss(0, det['pos_sigma'])
            out.append({'raw_class': 'sports_ball', 'score': sc, 'bbox_px': [cx - s / 2, cy - s / 2, cx + s / 2, cy + s / 2], 'true': True})
    for b in fr['boxes']:
        w = b[2] - b[0]; h = b[3] - b[1]
        for kind, prob, (fx, fy), sz in (('shoe', det['shoe'], (rng.uniform(0.2, 0.8), 0.97), 0.28 / 1.75 * h), ('head', det['head'], (0.5, 0.06), 0.25 / 1.75 * h)):
            if rng.random() < prob:
                cx, cy = b[0] + fx * w, b[1] + fy * h
                if not inside((cx, cy)):
                    continue
                sc = rng.uniform(0.3, 0.7) if rng.random() < det['shoe_high'] else rng.uniform(0.05, 0.3)
                s = sz * rng.uniform(0.8, 1.3)
                out.append({'raw_class': 'sports_ball', 'score': sc, 'bbox_px': [cx - s / 2, cy - s / 2, cx + s / 2, cy + s / 2], 'true': False, 'fp': kind})
    lam = det['noise'] * area
    k = 0
    while rng.random() < lam / (k + 1) and k < 5:   # 근사 포아송
        k += 1
        cx, cy = (rng.uniform(roi[0], roi[2]), rng.uniform(roi[1], roi[3])) if roi else (rng.uniform(0, IW), rng.uniform(IH * 0.25, IH))
        s = rng.uniform(3, 18)
        sc = rng.uniform(0.3, 0.6) if rng.random() < det['noise_high'] else rng.uniform(0.05, 0.3)
        out.append({'raw_class': 'sports_ball', 'score': sc, 'bbox_px': [cx - s / 2, cy - s / 2, cx + s / 2, cy + s / 2], 'true': False, 'fp': 'noise'})
    return out


def make_scenes(n, seed=22, per_kind=None):
    rng = random.Random(seed); cam0 = base_cam(); out = []
    kinds = [TYPES[k % len(TYPES)] for k in range(n)]
    for k, kind in enumerate(kinds):
        out.append(scene(rng, kind, cam0))
    return out
