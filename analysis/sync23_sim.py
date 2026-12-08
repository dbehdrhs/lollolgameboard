"""#23 시뮬레이션 다시점: 카메라 2–4대의 시간 정렬·좌우 통일·통합(중복·가림 보완·추적성)·불확실성 표시를 정답과 비교한다.

규칙은 docs/research/sync-23.md 5절(측정 전에 커밋). 세계·공 물리·가짜 공 검출은 #22 A안(analysis/ball_sim.py)을 쓴다.
매개변수는 조정 seed 99에서만 고르고, 평가는 seed 2323 한 번이다.

    python -m analysis.sync23_sim run --seed 99 --matches 12          # 조정
    python -m analysis.sync23_sim run --seed 2424 --out analysis/work/sync23/sim-2424.json            # 2차 평가(5-2절)
    python -m analysis.sync23_sim run --seed 2424 --auto-only --out analysis/work/sync23/sim-2424-auto.json
    python -m analysis.sync23_sim inject --seed 2424 --matches 20 --out analysis/work/sync23/inject-2424.json
"""
from __future__ import annotations

import argparse
import json
import math
import random
import sys
from pathlib import Path

import numpy as np
from scipy.optimize import linear_sum_assignment

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from analysis import ball_sim as bs  # noqa: E402
from analysis.field_ptz import W as IW, H as IH, template  # noqa: E402

L, HW = bs.HALF_LEN, bs.HALF_W          # 골라인→하프라인 41.72 m, 터치라인 ±25.2 m
FIELD_X = 2 * L
MATCH_S, REC_S, HZ = 240.0, 120.0, 100   # 경기 길이, 녹화 길이, 세계 계산 Hz
FPS_CHOICES = (25, 30, 60)
SAMPLE_S = 0.2                           # 통합·채점 샘플 간격

# 조정 seed 99에서 고른 값(평가 전 고정)
ALIGN = dict(grid_s=0.05, inlier_m=2.0, min_pairs=60, peak_ratio=1.5, excl_s=1.0, fine_s=0.004, fine_win_s=0.08, mid_s=0.02, mid_win_s=0.5, player_hz=5, player_inl_m=1.5)
FUSE = dict(px_sigma=3.0, floor_m=0.3, gate2=9.21, conflict_m=3.0, ball_score=0.3, calib_fail_px=4.0)
DET_PLAYER = dict(p=0.9, px_sigma=2.0)
TRACK_S = 15.0           # 카메라 안 선수 추적의 평균 ID 유지 시간(초). 짝 판단은 ASSOC_S초 동안의 평균 거리로 한다
ASSOC_S = 6.0
LINK_MIN_N = 10          # track을 잇는 데 필요한 함께 보인 샘플 수(2초)
LINK_GATE = 4.0          # 이은 track끼리는 지금 거리가 gate2의 이 배수 안이면 묶는다
MIN_OVERLAP_S = 30.0     # 5절 1항: 이보다 짧게 겹치면 자동 확정하지 않는다
SHIFT_KEEP_S = 2.0       # 한 번 잡힌 카메라 쌍의 일정한 위치 차는 이 시간 동안 이어진다고 본다
SHIFT_FRAC = 0.1         # 사후 판단: 함께 본 샘플 중 이 비율 넘게 위치 차가 잡힌 카메라 쌍을 경기 내내 '충돌'로 둔다(조정 seed 99: 정상 ≤0.008, 5 m 밀림 0.26–0.43)
SHIFT_GAIN = 2.0         # 위치 차를 인정했을 때 마할라노비스² 평균이 이만큼 넘게 줄어야 시점 간 충돌로 본다
BALL_VMAX = 35.0         # 공 최고 속도(m/s): 이보다 빠른 예측 속도는 쓰지 않는다
BALL_ACC = 15.0          # 예측에서 벗어날 수 있는 속도 변화(m/s, 킥·굴절): 충돌을 궤적으로 풀 때 반경 = conflict_m + BALL_ACC × 경과


def rot180(x, y):
    return FIELD_X - x, -y


# ---------------------------------------------------------------- 카메라(벡터)
def axes_np(pan, tilt, roll):
    """field_ptz.axes와 같은 정의. pan·tilt·roll은 스칼라."""
    d = np.array([math.cos(tilt) * math.cos(pan), math.cos(tilt) * math.sin(pan), -math.sin(tilt)])
    r = np.array([d[1], -d[0], 0.0]); r /= (np.hypot(r[0], r[1]) or 1e-12)
    u = np.cross(d, r)
    c, s = math.cos(roll), math.sin(roll)
    return c * r + s * u, -s * r + c * u, d


def project_np(cam, P):
    """세계 점들(n,3) → 화면 px(n,2), 카메라 뒤는 nan. field_ptz.project와 같은 값(k1 포함)."""
    xc, yc, zc = axes_np(cam['pan'], cam['tilt'], cam['roll'])
    v = P - np.asarray(cam['C'])
    z = v @ zc
    with np.errstate(divide='ignore', invalid='ignore'):
        xn, yn = (v @ xc) / z, (v @ yc) / z
    k = 1 + cam.get('k1', 0.0) * (xn * xn + yn * yn)
    out = np.stack([IW / 2 + cam['f'] * xn * k, IH / 2 + cam['f'] * yn * k], axis=1)
    out[z <= 1e-6] = np.nan
    return out


def backproject_np(cam, px):
    """화면 px(n,2) → 지면(z=0) 세계 점(n,2). 지평선 위는 nan. 왜곡은 반복 근사(field_ptz.undistort와 같다)."""
    xc, yc, zc = axes_np(cam['pan'], cam['tilt'], cam['roll'])
    xd, yd = (px[:, 0] - IW / 2) / cam['f'], (px[:, 1] - IH / 2) / cam['f']
    xn, yn, k1 = xd.copy(), yd.copy(), cam.get('k1', 0.0)
    for _ in range(20):
        k = 1 + k1 * (xn * xn + yn * yn); xn, yn = xd / k, yd / k
    ray = zc[None, :] + xn[:, None] * xc[None, :] + yn[:, None] * yc[None, :]
    with np.errstate(divide='ignore', invalid='ignore'):
        t = -cam['C'][2] / ray[:, 2]
    g = np.asarray(cam['C'])[None, :2] + t[:, None] * ray[:, :2]
    g[ray[:, 2] >= -1e-9] = np.nan
    return g


def look_at(C, P, f, k1=0.0):
    dx, dy, dz = P[0] - C[0], P[1] - C[1], P[2] - C[2]
    return {'C': list(C), 'pan': math.atan2(dy, dx), 'tilt': math.atan2(-dz, math.hypot(dx, dy)), 'roll': 0.0, 'f': f, 'k1': k1}


def camera_slots(base):
    """자리 4곳(5절): 가까운 터치라인(실제 1Q), 먼 터치라인(가운데 대칭), 골대 뒤 양쪽(골라인 뒤 8 m, 높이 6 m)."""
    C = base['C']
    far = dict(base); far['C'] = [FIELD_X - C[0], -C[1], C[2]]; far['pan'] = base['pan'] + math.pi
    return {
        'near': dict(base, follows=True, flipped=False),
        'far': dict(far, follows=True, flipped=True),
        'goal0': dict(look_at((-8.0, 0.0, 6.0), (28.0, 0.0, 0.0), base['f']), follows=False, flipped=False),
        'goalX': dict(look_at((FIELD_X + 8.0, 0.0, 6.0), (FIELD_X - 28.0, 0.0, 0.0), base['f']), follows=False, flipped=True),
    }


# ---------------------------------------------------------------- 세계
def world(rng, ref_C):
    """MATCH_S초 경기를 HZ로 계산: 공(n,3), 선수(n,23,2), 팀(23), 장면 경계(n). 장면은 bs.TYPES를 돌아가며 6–10초."""
    n = int(MATCH_S * HZ) + 1
    dt = 1.0 / HZ
    ball = np.zeros((n, 3)); pl = np.zeros((n, 23, 2)); cut = np.zeros(n, bool)
    team = np.array([0] * 11 + [1] * 11 + [2])              # 2 = 심판
    pp = np.array([[rng.uniform(5, FIELD_X - 5), rng.uniform(-HW + 3, HW - 3)] for _ in range(23)])
    i, k = 0, 0
    while i < n:
        kind = bs.TYPES[k % len(bs.TYPES)]; k += 1
        m = min(n - i, int(rng.uniform(6, 10) * HZ))
        bx, by = rng.uniform(8, FIELD_X - 8), rng.uniform(-HW + 5, HW - 5)
        if kind == 'out':
            if rng.random() < 0.6:
                by = rng.choice([-1, 1]) * rng.uniform(HW - 12, HW - 4)
            else:
                bx = rng.choice([rng.uniform(6, 16), rng.uniform(FIELD_X - 16, FIELD_X - 6)])
        b = bs.Ball(bx, by); b.held_by = 0
        offs = np.column_stack([[rng.uniform(-15, 15) for _ in range(23)], [rng.uniform(-10, 10) for _ in range(23)]])
        carrier = rng.randrange(22)
        dd = np.array([rng.uniform(-1, 1), rng.uniform(-1, 1)]); dd /= (np.linalg.norm(dd) or 1)
        pp[carrier] = [bx - 0.5 * dd[0], by - 0.5 * dd[1]]
        t_kick = rng.uniform(1.0, 2.0); t_defl = None; occl = None
        if kind == 'occlusion':
            occl = (rng.uniform(1.5, 3.0), rng.uniform(0.5, 2.0), (carrier + 1) % 22)
        cut[i] = True
        for j in range(m):
            t = j * dt
            if b.held_by is not None and t >= t_kick and kind != 'occlusion':
                if kind == 'pass':
                    tgt = pp[rng.randrange(22)]; ang = math.atan2(tgt[1] - b.p[1], tgt[0] - b.p[0]); b.kick(math.cos(ang), math.sin(ang), rng.uniform(8, 15))
                elif kind in ('kick', 'deflect'):
                    ang = rng.uniform(0, 2 * math.pi); sp = rng.uniform(20, 30) if kind == 'kick' else rng.uniform(10, 25)
                    vz = rng.uniform(6, 12) if (kind == 'kick' and rng.random() < 0.5) else 0.0
                    b.kick(math.cos(ang), math.sin(ang), sp, vz)
                    if kind == 'deflect':
                        t_defl = t + rng.uniform(0.3, 0.9)
                else:
                    ang = (math.atan2(math.copysign(1, b.p[1]), rng.uniform(-0.8, 0.8)) if abs(b.p[1]) > HW - 13
                           else math.atan2(rng.uniform(-0.5, 0.5), -1 if b.p[0] < L else 1))
                    b.kick(math.cos(ang), math.sin(ang), rng.uniform(12, 25))
            if t_defl is not None and t >= t_defl:
                sp = math.hypot(b.v[0], b.v[1]) * rng.uniform(0.6, 1.0)
                ang = math.atan2(b.v[1], b.v[0]) + rng.choice([-1, 1]) * math.radians(rng.uniform(40, 120))
                b.v[0], b.v[1] = sp * math.cos(ang), sp * math.sin(ang); t_defl = None
                pp[(carrier + 2) % 22] = [b.p[0] + 0.4, b.p[1] + 0.2]
            if b.held_by is not None:
                sp = 4.0 if kind == 'occlusion' else 2.0
                pp[carrier] = np.clip(pp[carrier] + dd * sp * dt, [2, -HW + 2], [FIELD_X - 2, HW - 2])
                b.p = [pp[carrier][0] + 0.5 * dd[0], pp[carrier][1] + 0.5 * dd[1], bs.BALL_D / 2]
            b.step(dt)
            tgt = np.array(b.p[:2])[None, :] + offs
            delta = tgt - pp; dist = np.linalg.norm(delta, axis=1)
            vmax = np.where(team == 2, 5.0, 7.0) * dt
            stepv = np.minimum(dist, vmax * np.array([rng.uniform(0.3, 1.0) for _ in range(23)]))
            with np.errstate(invalid='ignore', divide='ignore'):
                mv = np.where(dist[:, None] > 0, delta / dist[:, None] * stepv[:, None], 0.0)
            if b.held_by is not None:
                mv[carrier] = 0.0
            pp = pp + mv
            if occl and occl[0] <= t <= occl[0] + occl[1]:
                # 기준 카메라와 공 사이(공에서 2 m)에 선다: 기준 카메라에서 가림이 생긴다
                v = np.array(ref_C[:2]) - np.array(b.p[:2]); v /= (np.linalg.norm(v) or 1)
                q = np.array(b.p[:2]) + 2.0 * v
                pp[occl[2]] = pp[occl[2]] + (q - pp[occl[2]]) * 0.5
            ball[i + j] = b.p; pl[i + j] = pp
        i += m
    return {'t': np.arange(n) * dt, 'ball': ball, 'pl': pl, 'team': team, 'cut': cut}


def world_at(w, t):
    """경기 시각 t의 세계(선형 보간, 장면 경계는 건너 보간하지 않음)."""
    x = t * HZ; i = int(math.floor(x)); a = x - i
    i = max(0, min(len(w['t']) - 2, i))
    if w['cut'][i + 1]:
        a = 0.0 if a < 0.5 else 1.0
    return (1 - a) * w['ball'][i] + a * w['ball'][i + 1], (1 - a) * w['pl'][i] + a * w['pl'][i + 1]


# ---------------------------------------------------------------- 보정
def field_points():
    """경기장 선 위의 점(양쪽 절반). 보정 점 대응에 쓴다."""
    pts = []
    for line in template(L, HW).values():
        for (x0, y0), (x1, y1) in zip(line, line[1:]):
            for s in np.linspace(0, 1, 6):
                pts.append((x0 + s * (x1 - x0), y0 + s * (y1 - y0)))
    a = np.array(pts)
    return np.unique(np.round(np.vstack([a, np.column_stack(rot180(a[:, 0], a[:, 1]))]), 3), axis=0)


def homography(src, dst):
    A = []
    for (x, y), (u, v) in zip(src, dst):
        A.append([x, y, 1, 0, 0, 0, -u * x, -u * y, -u]); A.append([0, 0, 0, x, y, 1, -v * x, -v * y, -v])
    _, _, vt = np.linalg.svd(np.asarray(A)); Hm = vt[-1].reshape(3, 3)
    return Hm / Hm[2, 2]


def apply_h(Hm, p):
    q = np.column_stack([p, np.ones(len(p))]) @ Hm.T
    with np.errstate(divide='ignore', invalid='ignore'):
        return q[:, :2] / q[:, 2:3]


def calibrate(rng, cam, corrupt=False):
    """첫 프레임의 경기장 선 점 → 화면(오차 1.5 px) → 지면 호모그래피. 반환: 보정 오차 변환 E(참 지면 → 추정 지면), 잔차 px, 실패 여부.
    corrupt면 점 대응을 섞는다(5절 '보정 실패' 주입). 왜곡 k1은 보정 전에 정규화로 뺀다(렌즈 정밀 보정은 범위 밖)."""
    fp = field_points()
    px = project_np(cam, np.column_stack([fp, np.zeros(len(fp))]))
    ok = np.isfinite(px).all(1) & (px[:, 0] >= 0) & (px[:, 0] < IW) & (px[:, 1] >= 0) & (px[:, 1] < IH)
    fp, px = fp[ok], px[ok] + np.array([[rng.gauss(0, 1.5), rng.gauss(0, 1.5)] for _ in range(ok.sum())])
    if corrupt:
        perm = list(range(len(fp))); rng.shuffle(perm); fp = fp[perm]
    if len(fp) < 8:
        return None, float('inf'), True
    Hm = homography(px, fp)                                # 화면 → 지면
    res = np.linalg.norm(apply_h(np.linalg.inv(Hm), fp) - px, axis=1)
    rms = float(np.sqrt(np.mean(res ** 2)))
    if rms > FUSE['calib_fail_px']:
        return None, rms, True
    truth = backproject_np(cam, px)                        # 같은 화면 점의 참 지면 위치
    E = homography(truth, apply_h(Hm, px))                 # 참 지면 → 추정 지면(첫 프레임 오차를 녹화 내내 쓴다)
    return E, rms, False


# ---------------------------------------------------------------- 녹화와 검출
def record(rng, w, cam, start, fps, length=REC_S, stop=None):
    """카메라 한 대의 녹화: 프레임마다 정답과 검출(화면 px). stop(녹화 시각, 초)이면 거기서 끊는다."""
    frames = []
    cam = dict(cam); n = int(length * fps)
    ball0, _ = world_at(w, start)
    if cam['follows']:
        cam['pan'] = bs.pan_to(cam, (ball0[0], ball0[1], 0))
    prev_px = None
    track = [0] * 23        # 카메라 안 추적기 흉내: 선수마다 track 번호, 평균 TRACK_S초마다 번호가 바뀐다(ID 바뀜)
    for j in range(n):
        tau = j / fps
        if stop is not None and tau >= stop:
            break
        tm = start + tau
        if tm > MATCH_S:
            break
        ball, pls = world_at(w, tm)
        if cam['follows']:
            tgt = bs.pan_to(cam, (ball[0], ball[1], 0))
            cam['pan'] += (tgt - cam['pan']) * (1 - math.exp(-1 / fps / 0.6))
        bpx = project_np(cam, ball[None, :])[0]
        bd = math.dist(cam['C'], ball)
        in_img = bool(np.isfinite(bpx).all() and 0 <= bpx[0] < IW and 0 <= bpx[1] < IH)
        foot = project_np(cam, np.column_stack([pls, np.zeros(23)]))
        head = project_np(cam, np.column_stack([pls, np.full(23, bs.PLAYER_H)]))
        dist = np.linalg.norm(np.column_stack([pls, np.full(23, bs.PLAYER_H / 2)]) - np.asarray(cam['C']), axis=1)
        hw = bs.PLAYER_R * cam['f'] / dist
        boxes, occl = [], False
        for k in range(23):
            if not (np.isfinite(foot[k]).all() and np.isfinite(head[k]).all()):
                continue
            b = [foot[k][0] - hw[k], head[k][1], foot[k][0] + hw[k], foot[k][1]]
            if b[2] < 0 or b[0] > IW or b[3] < 0 or b[1] > IH:
                continue
            boxes.append(b)
            if in_img and dist[k] < bd - 0.2 and b[0] + 0.15 * (b[2] - b[0]) <= bpx[0] <= b[2] - 0.15 * (b[2] - b[0]) and b[1] <= bpx[1] <= b[3]:
                occl = True
        fr = {'px': tuple(bpx) if in_img else None, 'size': bs.BALL_D * cam['f'] / bd, 'seen': in_img and not occl, 'boxes': boxes}
        balls = bs.detect(rng, fr, prev_px)
        prev_px = fr['px']
        people = []
        for k in range(23):
            if np.isfinite(foot[k]).all() and 0 <= foot[k][0] < IW and 0 <= foot[k][1] < IH and rng.random() < DET_PLAYER['p']:
                q = foot[k] + np.array([rng.gauss(0, DET_PLAYER['px_sigma']), rng.gauss(0, DET_PLAYER['px_sigma'])])
                if rng.random() < 1 / (fps * TRACK_S):
                    track[k] += 1
                people.append({'px': [float(q[0]), float(q[1])], 'team': int(w['team'][k]), 'who': k, 'track': f'{k}.{track[k]}'})
        frames.append({'tau': tau, 'cam': {'C': cam['C'], 'pan': cam['pan'], 'tilt': cam['tilt'], 'roll': cam['roll'], 'f': cam['f'], 'k1': cam.get('k1', 0.0)},
                       'ball_seen': fr['seen'], 'balls': balls, 'people': people})
    return frames


def to_field(fr, px, E, flip):
    """검출 화면 px → 경기장 좌표: 그 프레임 카메라로 지면 역투영 → 보정 오차 E → (보정이 본 좌우) 뒤집기."""
    g = backproject_np(fr['cam'], np.asarray(px, float).reshape(-1, 2))
    g = apply_h(E, g)
    if flip:
        g = np.column_stack(rot180(g[:, 0], g[:, 1]))
    return g


def ball_track(rec, E, flip, score=None):
    """녹화의 공 궤적: 프레임마다 점수 가장 높은 공 후보(≥ ball_score)의 지면 위치. (녹화 시각, x, y)."""
    score = FUSE['ball_score'] if score is None else score
    ts, xy = [], []
    for fr in rec['frames']:
        cand = [b for b in fr['balls'] if b['score'] >= score]
        if not cand:
            continue
        b = max(cand, key=lambda d: d['score'])
        c = [(b['bbox_px'][0] + b['bbox_px'][2]) / 2, b['bbox_px'][3] - (b['bbox_px'][3] - b['bbox_px'][1]) / 2]
        g = to_field(fr, c, E, flip)[0]
        if np.isfinite(g).all():
            ts.append(fr['tau']); xy.append(g)
    return np.array(ts), np.array(xy).reshape(-1, 2)


# ---------------------------------------------------------------- 정렬
def _match_score(ref_t, ref_xy, t, xy, off, inl):
    """offset off(녹화 시각 τ ↔ 경기 시각 τ+off)에서 짝지은 표본 수와 inlier 비율. 짝 = 기준 궤적 표본과 0.04초 안."""
    q = t + off
    idx = np.searchsorted(ref_t, q)
    idx = np.clip(idx, 1, len(ref_t) - 1)
    left = np.where(np.abs(ref_t[idx - 1] - q) <= np.abs(ref_t[idx] - q), idx - 1, idx)
    near = np.abs(ref_t[left] - q) <= 0.04
    if near.sum() == 0:
        return 0, 0.0, None
    d = np.linalg.norm(ref_xy[left[near]] - xy[near], axis=1)
    return int(near.sum()), float((d < inl).mean()), d


def _interp_score(ref_t, ref_xy, t, xy, off, inl):
    """세밀 단계: 기준 궤적을 선형 보간(0.08초보다 긴 빈틈은 쓰지 않음)한 뒤, 카메라 보정 오차로 생기는 일정한 위치 차(중앙값)를
    빼고 남은 inlier 평균 거리. 위치 차를 빼지 않으면 공이 움직이는 방향의 위치 차가 시간 차로 흡수된다(조정 seed 99 첫 실행: 60–219 ms)."""
    q = t + off
    i = np.searchsorted(ref_t, q)
    ok = (i > 0) & (i < len(ref_t))
    i = np.clip(i, 1, len(ref_t) - 1)
    t0, t1 = ref_t[i - 1], ref_t[i]
    ok &= (t1 - t0) <= 0.08
    a = np.where(t1 > t0, (q - t0) / np.where(t1 > t0, t1 - t0, 1), 0)[:, None]
    p = (1 - a) * ref_xy[i - 1] + a * ref_xy[i]
    diff = (xy - p)[ok]
    near = diff[np.linalg.norm(diff, axis=1) < 2 * inl]
    if len(near) < ALIGN['min_pairs']:
        return float('inf'), len(near)
    d = np.linalg.norm(near - np.median(near, axis=0), axis=1)
    d = d[d < inl]
    return (float(d.mean()), len(d)) if len(d) >= ALIGN['min_pairs'] else (float('inf'), len(d))


def player_frames(rec, E, flip, step=1):
    """녹화의 선수 점: 프레임마다 (녹화 시각, {track: (팀, 지면 xy)})."""
    out = []
    for fr in rec['frames'][::step]:
        if not fr['people']:
            continue
        g = to_field(fr, [p['px'] for p in fr['people']], E, flip)
        out.append((fr['tau'], {p['track']: (p['team'], q) for p, q in zip(fr['people'], g) if np.isfinite(q).all()}))
    return out


def _ref_players_at(ref_pf, ref_tau, q):
    """기준 녹화의 선수 위치를 녹화 시각 q로 선형 보간(앞뒤 프레임에 같은 track이 있을 때만)."""
    i = int(np.searchsorted(ref_tau, q))
    if i <= 0 or i >= len(ref_tau) or ref_tau[i] - ref_tau[i - 1] > 0.1:
        return None
    (t0, a), (t1, b) = ref_pf[i - 1], ref_pf[i]
    w = (q - t0) / (t1 - t0)
    pts = [(a[k][0], (1 - w) * a[k][1] + w * b[k][1]) for k in a if k in b]
    return pts or None


def _player_cost(ref_pf, ref_tau, rec_pf, off, aff):
    """offset off에서 카메라 선수 점(아핀 aff로 옮김)과 보간한 기준 선수 점(같은 팀 최근접)의 거리 중 player_inl_m 안의 평균.
    둘째 반환값은 그 짝들로 다시 맞춘 아핀(2×3). 보정의 이동뿐 아니라 배율·회전 오차도 빼야 한다: 배율 0.6% 오차는 40 m에서
    0.24 m라, 선수들이 한 방향으로 움직이면 시간 차로 흡수된다(조정 seed 99: 두 절반이 함께 47 ms 틀림)."""
    ds, src, dst = [], [], []
    for tau, pts in rec_pf:
        r = _ref_players_at(ref_pf, ref_tau, tau + off)
        if r is None:
            continue
        for team in (0, 1):
            A = np.array([q for k, (tm, q) in pts.items() if tm == team]); B = np.array([q for tm, q in r if tm == team])
            if len(A) == 0 or len(B) == 0:
                continue
            A2 = A @ aff[:, :2].T + aff[:, 2]
            n = np.linalg.norm(A2[:, None, :] - B[None, :, :], axis=2); j = n.argmin(1)
            ds.append(n[np.arange(len(A)), j]); src.append(A); dst.append(B[j])
    if not ds:
        return float('inf'), aff
    d = np.concatenate(ds); keep = d < ALIGN['player_inl_m']
    if keep.sum() < ALIGN['min_pairs']:
        return float('inf'), aff
    S_ = np.concatenate(src)[keep]; T_ = np.concatenate(dst)[keep]
    X = np.column_stack([S_, np.ones(len(S_))])
    sol, *_ = np.linalg.lstsq(X, T_, rcond=None)
    return float(d[keep].mean()), sol.T


def _fit_aff(ref_pf, ref_tau, rec_pf, off, iters=3):
    aff = np.array([[1.0, 0, 0], [0, 1.0, 0]])
    for _ in range(iters):
        c, a2 = _player_cost(ref_pf, ref_tau, rec_pf, off, aff)
        if not math.isfinite(c):
            break
        aff = a2
    return aff


def align(ref, rec, E):
    """rec의 offset(경기 시각 = 녹화 시각 + offset)과 좌우(뒤집기)를 함께 찾는다.
    거친 단계: grid_s 간격 모든 offset에서 inlier 비율 → 최고점이 다음 봉우리(±excl_s 밖)의 peak_ratio배 이상이고 짝 min_pairs 이상이면 자동.
    세밀 단계: 최고점 ±fine_win_s에서 fine_s 간격으로 보간 거리 최소."""
    ref_t, ref_xy = ref['track']
    out = {'status': 'uncertain', 'offset': None, 'flip': None}
    if len(ref_t) < ALIGN['min_pairs']:
        out['why'] = 'ref_track_short'; return out
    best = []
    for flip in (False, True):
        t, xy = ball_track(rec, E, flip)
        if len(t) < ALIGN['min_pairs']:
            continue
        offs = np.arange(-REC_S - 5, MATCH_S + 5, ALIGN['grid_s'])
        sc = np.zeros(len(offs)); npair = np.zeros(len(offs), int)
        for k, o in enumerate(offs):
            npair[k], sc[k], _ = _match_score(ref_t, ref_xy, t, xy, o, ALIGN['inlier_m'])
        sc_eff = np.where(npair >= ALIGN['min_pairs'], sc, 0.0)
        k = int(np.argmax(sc_eff))
        best.append((sc_eff[k], flip, offs[k], t, xy, offs, sc_eff, npair[k]))
    if not best:
        out['why'] = 'track_short'; return out
    best.sort(key=lambda b: -b[0])
    top, flip, o0, t, xy, offs, sc, npair = best[0]
    other = np.where(np.abs(offs - o0) > ALIGN['excl_s'], sc, 0.0).max()
    if len(best) > 1:
        other = max(other, best[1][0])                   # 반대 좌우의 최고점도 경쟁자
    out.update({'score': float(top), 'second': float(other), 'pairs': int(npair), 'flip': flip})
    if top <= 0 or (other > 0 and top / other < ALIGN['peak_ratio']):
        out['why'] = 'ambiguous'; return out
    # 세밀 단계: 선수 점(카메라 안 track으로 기준 프레임 사이 보간). 공 하나보다 점이 많아 시간 분해능이 높다
    # (조정 seed 99: 공 궤적만으로는 앞·뒤 절반의 offset이 50–190 ms 달랐다)
    ref_pf = ref['players']; ref_tau = np.array([x[0] for x in ref_pf])
    rec_pf = player_frames(rec, E, flip, step=max(1, rec['fps'] // ALIGN['player_hz']))
    # 기준 녹화와 겹치는 프레임만 쓴다: 그래야 아래 앞·뒤 절반이 같은 만큼의 짝을 가진다
    rec_pf = [x for x in rec_pf if ref_tau[0] + 1 <= x[0] + o0 <= ref_tau[-1] - 1]
    bias = _fit_aff(ref_pf, ref_tau, rec_pf, o0)

    def best_off(sel, center, win, step, b=None):
        part = [x for x, s_ in zip(rec_pf, sel) if s_]
        if b is None:     # 쓰는 표본마다 아핀을 다시 맞춘다
            b = _fit_aff(ref_pf, ref_tau, part, center)
        grid = np.arange(center - win, center + win + 1e-9, step)
        return min((_player_cost(ref_pf, ref_tau, part, o, b)[0], o) for o in grid)
    t = np.array([x[0] for x in rec_pf])
    allx = np.ones(len(t), bool)
    c, o = best_off(allx, o0, ALIGN['mid_win_s'], ALIGN['mid_s'], bias)     # 공 궤적의 거친 offset은 ±0.25초까지 틀린다
    c, o = best_off(allx, o, ALIGN['mid_s'] * 2, ALIGN['fine_s'], bias)
    fine_center = o
    if not math.isfinite(c):
        out['why'] = 'fine_failed'; return out
    # 안정성: 앞·뒤 절반이 각각 찾은 offset이 반 프레임(두 영상 중 낮은 fps) 넘게 다르면 확정하지 않는다
    # 안정성: 겹친 구간을 시간순 3조각으로 나눠 각각 찾은 offset이 모두 전체 값에서 반 프레임(낮은 fps) 안이어야 확정한다.
    # 두 조각으로는 겹침이 짧고 기준이 골대 뒤일 때 두 조각이 함께 틀린 채 맞았다(조정 seed 99: 43초·23초 겹침에서 −47·−44 ms)
    edges = np.quantile(t, [0, 1 / 3, 2 / 3, 1])
    parts = [(t >= edges[i]) & (t <= edges[i + 1]) for i in range(3)]
    found = [best_off(sel, fine_center, ALIGN['fine_win_s'], ALIGN['fine_s']) for sel in parts]
    tol = 0.5 / min(ref['fps'], rec['fps'])
    out.update({'offset_parts': [float(x[1]) for x in found], 'fine_cost_m': c})
    if not all(math.isfinite(x[0]) and abs(x[1] - o) <= tol for x in found):
        out['why'] = 'unstable'; return out
    # 5절 1항: 기준과 30초 미만 겹치는 카메라는 '불확실'이다(찾은 offset으로 겹침을 잰다, 리뷰 F2)
    overlap = min(ref['frames'][-1]['tau'] + ref['start'], o + rec['frames'][-1]['tau']) - max(ref['start'], o)
    if overlap < MIN_OVERLAP_S:
        out.update({'why': 'short_overlap', 'overlap_est_s': float(overlap)}); return out
    out.update({'status': 'auto', 'offset': float(o)})
    return out


# ---------------------------------------------------------------- 통합
def nearest_frame(rec, tau):
    fr = rec['frames']
    if not fr:
        return None
    j = int(round(tau * rec['fps']))
    if j < 0 or j >= len(fr) or abs(fr[j]['tau'] - tau) > 0.5 / rec['fps'] + 1e-9:
        return None
    return j


def field_obs(fr, px, E, flip, shift):
    """검출 px들 → 지면 위치와 공분산. 화면 오차 FUSE['px_sigma']를 지면으로 옮긴다(먼 곳·낮은 각도는 깊이 방향으로 길다)."""
    px = np.asarray(px, float).reshape(-1, 2); sg = FUSE['px_sigma']
    g0 = to_field(fr, px, E, flip); gx = to_field(fr, px + [sg, 0], E, flip); gy = to_field(fr, px + [0, sg], E, flip)
    J = np.stack([gx - g0, gy - g0], axis=2)                      # (n,2,2): 열 = 화면 x·y 한 시그마의 지면 변화
    cov = J @ J.transpose(0, 2, 1) + np.eye(2) * FUSE['floor_m'] ** 2
    return g0 + np.asarray(shift), cov


def _maha2(a, ca, b, cb):
    d = a - b
    try:
        return float(d @ np.linalg.solve(ca + cb, d))
    except np.linalg.LinAlgError:
        return float('inf')


def _merge(members):
    infos = [np.linalg.inv(m['cov']) for m in members]
    S = np.linalg.inv(sum(infos))
    return S @ sum(i @ m['xy'] for i, m in zip(infos, members)), S


def _track_cost(hist, f, p, d2, tm):
    """짝 비용: 두 카메라 track이 지난 ASSOC_S초 동안 함께 보인 샘플의 마할라노비스² 평균(이번 샘플 포함).
    한 순간만 보면 붙어 선 같은 팀 두 선수가 엇갈린다. hist가 없으면 이번 값만 쓴다."""
    if hist is None:
        return d2
    vals = [d2]
    sym = hist.get('_sym', False)
    for m in f['members']:
        key = (m['track'], p['track']) if m['track'] < p['track'] else (p['track'], m['track'])
        if sym:     # 사후 분석: 앞뒤 ASSOC_S/2초(같은 시각은 이번 값으로 이미 들어 있음)
            vals += [v for t, v in hist.get(key, []) if 0 < abs(tm - t) <= ASSOC_S / 2]
        else:
            vals += [v for t, v in hist.get(key, []) if tm - t <= ASSOC_S]
    return float(np.mean(vals))


def _link_state(hist, f, p, present):
    """track 연결(사후 1회차로 정함): 'linked' = f의 관측 중 하나가 p의 track과 연결됨, 'other' = 둘 중 하나가 지금 보이는 다른 track과
    연결돼 있어 이 짝을 묶으면 안 됨, None = 근거 없음(샘플 비용으로 정함)."""
    links = hist.get('_links') if hist else None
    if not links:
        return None
    pl = links.get(p['track'], set())
    if any(m['track'] in pl for m in f['members']):
        return 'linked'
    fl = set().union(*(links.get(m['track'], set()) for m in f['members']))
    if any(t in present and t[0] == p['cam'] for t in fl) or any(t in present and t[0] in f['cams'] for t in pl):
        return 'other'
    return None


def track_links(pre, min_n=LINK_MIN_N):
    """1회차 기록으로 track 쌍을 잇는다: 함께 보인 샘플(둘 다 관측됨)마다의 마할라노비스²(기록 없는 샘플은 4·gate2)를 평균해
    gate2보다 작고, 두 track 모두 상대 카메라에서 이 짝이 가장 낮을 때(서로 최선) 잇는다. 시간이 겹치지 않는 track끼리는 각자 따로 이을 수 있다."""
    pres = pre.get('_pres', {})
    cost = {}
    for key, h in pre.items():
        if not (isinstance(key, tuple) and len(key) == 2 and isinstance(key[0], tuple)):
            continue
        a, b = key
        both = pres.get(a, set()) & pres.get(b, set())
        if len(both) < min_n:
            continue
        rec = {t: v for t, v in h}
        cost[key] = sum(rec.get(t, 4 * FUSE['gate2']) for t in both) / len(both)
    best = {}
    for (a, b), c in cost.items():
        for x, y in ((a, b), (b, a)):
            k = (x, y[0])                    # x track의 y 카메라 쪽 최선
            if c < best.get(k, (np.inf, None))[0]:
                best[k] = (c, y)
    links = {}
    for (a, b), c in cost.items():
        if c < FUSE['gate2'] and best[(a, b[0])][1] == b and best[(b, a[0])][1] == a:
            links.setdefault(a, set()).add(b); links.setdefault(b, set()).add(a)
    return links


def _remember(hist, players, tm):
    """다음 샘플을 위해 서로 다른 카메라·같은 팀 track 쌍의 이번 마할라노비스²를 남긴다(gate 4배 안만)."""
    if hist is None or hist.get('_frozen'):
        return
    if hist.get('_keep'):
        pres = hist.setdefault('_pres', {})
        for p in players:
            pres.setdefault(p['track'], set()).add(round(tm, 3))
    for i, a in enumerate(players):
        for b in players[i + 1:]:
            if a['cam'] != b['cam'] and a['team'] == b['team']:
                d2 = _maha2(a['xy'], a['cov'], b['xy'], b['cov'])
                if d2 < 4 * FUSE['gate2']:
                    key = (a['track'], b['track']) if a['track'] < b['track'] else (b['track'], a['track'])
                    h = hist.setdefault(key, [])
                    h.append((round(tm, 3), d2))
                    while not hist.get('_keep') and h and tm - h[0][0] > ASSOC_S:
                        h.pop(0)


def _ball_by_track(balls, hist, tm):
    """시점 간 공 충돌을 궤적으로 푼다: 후보를 conflict_m 안끼리 묶고, 직전 통합 공(1초 안, 두 점이 있으면 등속 예측)에서
    conflict_m + BALL_ACC × 경과 안의 묶음이 하나뿐이면 그 묶음을 쓴다. 둘 다 되거나 둘 다 안 되거나 직전 공이 없으면 None(충돌 그대로).
    임의로 고르지 않는다: 가려진 동안 한 카메라가 신발·머리를 공으로 볼 때가 대부분이다(조정 seed 99: 놓친 103개 중 97개)."""
    if hist is None:
        return None
    groups = []
    for b in balls:
        for g in groups:
            if all(np.linalg.norm(b['xy'] - x['xy']) <= FUSE['conflict_m'] for x in g):
                g.append(b); break
        else:
            groups.append([b])
    # 둘째 규칙(첫째로 못 풀 때): 카메라마다 자기 직전 후보에서 이어지는 묶음이 하나뿐이면 그것. 참 공은 카메라 안에서 이어 움직이고
    # 오검출(신발·머리·잡음)은 샘플마다 자리가 바뀐다. 첫째 규칙만으로는 장면이 바뀐 뒤 직전 통합 공이 멀어 풀지 못했다(조정 seed 99: 131건)
    def own_cont(g):
        for x in g:
            prev = hist.get(('cam_ball', x['cam']))
            if prev and tm - prev[0] <= 0.5 and np.linalg.norm(x['xy'] - prev[1]) <= FUSE['conflict_m'] + BALL_ACC * (tm - prev[0]):
                return True
        return False
    if not hist.get('ball') or tm - hist['ball'][-1][0] > 1.0:
        cont = [g for g in groups if own_cont(g)]
        return cont[0] if len(cont) == 1 else None
    t0, xy0 = hist['ball'][-1]
    if len(hist['ball']) > 1 and t0 - hist['ball'][-2][0] <= 0.5:     # 직전 두 점의 속도로 예측
        t1, xy1 = hist['ball'][-2]
        v = (xy0 - xy1) / (t0 - t1)
        if np.linalg.norm(v) <= BALL_VMAX:
            xy0 = xy0 + v * (tm - t0)
    reach = BALL_ACC * (tm - t0) + FUSE['conflict_m']
    ok = [g for g in groups if min(np.linalg.norm(x['xy'] - xy0) for x in g) <= reach]
    if len(ok) == 1:
        return ok[0]
    cont = [g for g in (ok or groups) if own_cont(g)]
    return cont[0] if len(cont) == 1 else None


def _camera_shift(pa, pb, tol=1.5, near=8.0):
    """두 카메라 선수 점 사이에 conflict_m보다 큰 일정한 위치 차가 있는가. 같은 팀 짝(near 안)의 차 벡터마다
    그 차로 옮겼을 때 tol 안에 드는 짝 수를 세고, 가장 많이 맞는 차가 conflict_m보다 크고 3짝 이상이며 차 0일 때보다 2배 넘게 맞으면 그렇다.
    차 0에서 맞는 짝은 공분산으로 센다(마할라노비스² < gate2): 골대 뒤 카메라는 깊이 방향 오차가 2–3 m라, 선수들이 한쪽에 몰리면
    3 m 넘는 일정한 차가 저절로 생긴다(조정 seed 99: 이 거짓 충돌로 한 샘플에 20명씩 묶이지 않음).
    (최근접 짝의 중앙값으로 정하면, 두 카메라가 경기장의 다른 곳을 볼 때 서로 다른 선수끼리 짝지어져 거짓 충돌이 난다.)"""
    pairs = [(p, q) for p in pa for q in pb if p['team'] == q['team'] and np.linalg.norm(q['xy'] - p['xy']) < near]
    if len(pairs) < 3:
        return False
    d = np.array([q['xy'] - p['xy'] for p, q in pairs])
    votes = (np.linalg.norm(d[:, None, :] - d[None, :, :], axis=2) < tol).sum(1)
    k = int(np.argmax(votes))
    v = d[k]
    if votes[k] < 3 or np.linalg.norm(v) <= FUSE['conflict_m']:
        return False
    # 차 v를 인정한 모형이 차 0보다 확실히 낫는가: A의 모든 점에 대해 B의 같은 팀 최적 짝(마할라노비스²)을 차 0과 차 v에서 각각 구해,
    # 평균이 SHIFT_GAIN 넘게 줄고 70% 넘는 점에서 줄어야 한다. v를 지지하는 짝만 보면 그 짝은 v에 맞아서 뽑혔으니 늘 v가 이긴다(거짓 충돌).
    # 짝 수로 세면 골대 뒤 카메라(깊이 방향 오차 2–3 m)의 5 m 밀림을 '차 0에서도 맞음'으로 세어 놓쳤다(조정 seed 99 주입: 28–96%)
    d0, dv = [], []
    for p in pa:
        same = [q for q in pb if q['team'] == p['team'] and np.linalg.norm(q['xy'] - p['xy']) < near + np.linalg.norm(v)]
        if not same:
            continue
        d0.append(min(min(_maha2(p['xy'], p['cov'], q['xy'], q['cov']) for q in same), 4 * FUSE['gate2']))
        dv.append(min(min(_maha2(p['xy'] + v, p['cov'], q['xy'], q['cov']) for q in same), 4 * FUSE['gate2']))
    if len(d0) < 3:
        return False
    d0, dv = np.array(d0), np.array(dv)
    return float(d0.mean() - dv.mean()) > SHIFT_GAIN and float((dv < d0).mean()) > 0.7


def fuse_at(recs, tm, shift=None, hist=None):
    """경기 시각 tm의 통합 작전판. 쓰는 카메라: 보정 성공 + 정렬(기준이거나 자동) + 그 시각을 덮음.
    - 선수: 팀이 같고 마할라노비스 거리² < gate2(공분산은 field_obs)면 한 점(카메라당 하나). 위치는 공분산 역가중 평균.
    - 시점 간 충돌: 두 카메라 사이에 conflict_m보다 큰 일정한 위치 차가 있으면(_camera_shift) 그 두 카메라는 묶지 않고,
      짝이 된 점을 모두 '충돌'로 둔다(어느 쪽이 맞는지 정하지 않는다).
    - 공: 카메라마다 최고 점수 후보 1개(≥ ball_score). 두 후보가 conflict_m보다 멀고 마할라노비스로도 다르면 '충돌'.
      기준 카메라 후보가 있으면 obs, 다른 카메라만 있으면 other_view.
    - 근거: (영상 id, 영상 시각, 종류, 검출 번호)."""
    shift = shift or {}
    views, N = [], len(recs)
    for r in recs:
        if r['calib_fail'] or r['align']['status'] not in ('auto', 'manual'):
            continue
        j = nearest_frame(r, tm - r['align']['offset'])
        if j is None:
            continue
        views.append((r, j))
    players, balls = [], []
    for r, j in views:
        fr = r['frames'][j]; flip = r['align']['flip']; dx = shift.get(r['id'], (0.0, 0.0))
        if fr['people']:
            g, cov = field_obs(fr, [p['px'] for p in fr['people']], r['E'], flip, dx)
            for k, (p, q, c) in enumerate(zip(fr['people'], g, cov)):
                if np.isfinite(q).all() and np.isfinite(c).all():
                    players.append({'xy': q, 'cov': c, 'team': p['team'], 'ev': (r['id'], round(fr['tau'], 4), 'p', k), 'who': p['who'], 'cam': r['id'], 'track': (r['id'], p['track'])})
        cand = [(k, b) for k, b in enumerate(fr['balls']) if b['score'] >= FUSE['ball_score']]
        if cand:
            k, b = max(cand, key=lambda kb: kb[1]['score'])
            c = [(b['bbox_px'][0] + b['bbox_px'][2]) / 2, (b['bbox_px'][1] + b['bbox_px'][3]) / 2]
            g, cov = field_obs(fr, c, r['E'], flip, dx)
            if np.isfinite(g[0]).all() and np.isfinite(cov[0]).all():
                balls.append({'xy': g[0], 'cov': cov[0], 'ev': (r['id'], round(fr['tau'], 4), 'b', k), 'true': b.get('true', False), 'cam': r['id'], 'ref': r['is_ref']})
    # 카메라 쌍의 일정한 위치 차(시점 간 충돌)
    bad = set()
    ids = [r['id'] for r, _ in views]
    for i, a in enumerate(ids):
        for b in ids[i + 1:]:
            pa = [p for p in players if p['cam'] == a]; pb = [p for p in players if p['cam'] == b]
            pair = tuple(sorted((a, b)))
            if hist is not None and '_bad_pairs' in hist:
                # 사후 2회차: 1회차에서 경기 전체로 정한 카메라 쌍. 보정 위치 차는 녹화 내내 같아서, 샘플마다 정하면 드문 거짓 판정이
                # 그 샘플의 묶기를 막는다(조정 seed 99, 수동 기준점 포함: 묶이지 않은 중복 361건이 모두 이것)
                if pair in hist['_bad_pairs']:
                    bad.add((a, b)); bad.add((b, a))
                continue
            key = ('bad',) + pair
            now = _camera_shift(pa, pb)
            if hist is not None and hist.get('_keep'):
                cnt = hist.setdefault('_shift_cnt', {}).setdefault(pair, [0, 0])
                cnt[0] += bool(now); cnt[1] += 1
            if now and hist is not None:
                hist[key] = tm
            if now or (hist is not None and tm - hist.get(key, -1e9) <= SHIFT_KEEP_S):
                bad.add((a, b)); bad.add((b, a))
    # 카메라를 정밀한 순서로 하나씩 더하며, 지금까지의 통합 점과 새 카메라 검출을 1:1 최적 짝(헝가리안)으로 묶는다.
    # 하나씩 가장 가까운 점에 붙이면 붙어 선 두 선수가 엇갈려 묶여 한 명은 합쳐지고 한 명은 두 번 보인다(조정 seed 99: 중복 18%).
    fused = []
    present = {p['track'] for p in players}
    order = sorted(ids, key=lambda c: np.median([np.trace(p['cov']) for p in players if p['cam'] == c] or [np.inf]))
    for cid in order:
        new = [p for p in players if p['cam'] == cid]
        if fused and new:
            cost = np.full((len(fused), len(new)), 1e9); cur = np.full((len(fused), len(new)), np.inf)
            for i, f in enumerate(fused):
                if any((cid, c) in bad for c in f['cams']):
                    continue
                for j, p in enumerate(new):
                    if f['team'] == p['team']:
                        d2 = _maha2(f['xy'], f['cov'], p['xy'], p['cov'])
                        link = _link_state(hist, f, p, present)
                        if link == 'linked' and d2 < LINK_GATE * FUSE['gate2']:
                            cost[i, j] = 0.1 * d2; cur[i, j] = 0.0       # track 단위로 이미 같은 사람으로 정한 짝
                        elif link != 'other' and d2 < FUSE['gate2']:
                            cost[i, j] = _track_cost(hist, f, p, d2, tm); cur[i, j] = d2
            rows, cols = linear_sum_assignment(cost)
            used = set()
            for i, j in zip(rows, cols):
                if cur[i, j] < FUSE['gate2']:      # 묶을지는 지금 거리로, 누구와 묶을지는 ASSOC_S초 평균으로 정한다
                    f = fused[i]; f['members'].append(new[j]); f['cams'].add(cid); f['xy'], f['cov'] = _merge(f['members']); used.add(j)
            new = [p for j, p in enumerate(new) if j not in used]
        for p in new:
            fused.append({'kind': 'player', 'team': p['team'], 'xy': p['xy'].copy(), 'cov': p['cov'].copy(), 'members': [p], 'cams': {p['cam']}, 'conflict': False})
    if bad:
        for f in fused:
            for g in fused:
                if f is not g and f['team'] == g['team'] and any((a, b) in bad for a in f['cams'] for b in g['cams']) \
                        and np.linalg.norm(f['xy'] - g['xy']) < 8.0:
                    f['conflict'] = g['conflict'] = True
    ball = None
    if balls:
        clash = any(np.linalg.norm(a['xy'] - b['xy']) > FUSE['conflict_m'] and _maha2(a['xy'], a['cov'], b['xy'], b['cov']) > FUSE['gate2']
                    for i, a in enumerate(balls) for b in balls[i + 1:])
        clash = clash or any((a['cam'], b['cam']) in bad for i, a in enumerate(balls) for b in balls[i + 1:])
        resolved = False
        cands = list(balls)
        if clash:
            keep = _ball_by_track(balls, hist, tm)
            if keep is not None:
                balls, resolved = keep, True
        if clash and not resolved:
            ball = {'kind': 'ball', 'state': 'conflict', 'members': balls, 'xy': None}
        else:
            xy, cov = _merge(balls)
            ball = {'kind': 'ball', 'state': 'obs' if any(b['ref'] for b in balls) else 'other_view', 'members': balls, 'xy': xy, 'cov': cov,
                    'resolved_by_track': resolved}
            if hist is not None:
                hist['ball'] = (hist.get('ball') or [])[-1:] + [(tm, xy)]
        if hist is not None:      # 판단이 끝난 뒤에 카메라별 직전 후보를 남긴다
            for c_ in cands:
                hist[('cam_ball', c_['cam'])] = (tm, c_['xy'])
    _remember(hist, players, tm)
    return {'t': tm, 'n': len(views), 'N': N, 'players': fused, 'ball': ball, 'bad': sorted(bad)}


# ---------------------------------------------------------------- 경기 하나
def match(seed, k, inject=None, manual=True):
    """경기 하나: 세계 → 카메라 k대 녹화 → 보정 → 정렬 → 통합 → 채점. inject ∈ {None, 'cut', 'calib', 'shift'}."""
    rng = random.Random(seed)
    base = bs.base_cam(); slots = camera_slots(base)
    names = rng.sample(list(slots), k)
    w = world(rng, slots[names[0]]['C'])
    recs = []
    for c, name in enumerate(names):
        cam = slots[name]
        start = 0.0 if c == 0 else rng.uniform(0, 120)
        if inject and c == k - 1:
            start = rng.uniform(0, 80)          # 주입 카메라는 기준과 40초 넘게 겹치게 둔다(주입 효과를 볼 샘플이 있어야 한다)
        fps = rng.choice(FPS_CHOICES)
        stop = (REC_S - start) / 2 if (inject == 'cut' and c == k - 1) else None   # 기준과 겹친 구간 가운데에서 끊는다
        frames = record(rng, w, cam, start, fps, stop=stop)
        E, rms, fail = calibrate(rng, cam, corrupt=(inject == 'calib' and c == k - 1))
        recs.append({'id': f'v{c}', 'slot': name, 'fps': fps, 'start': start, 'frames': frames, 'E': E if E is not None else np.eye(3),
                     'calib_rms': rms, 'calib_fail': fail, 'flipped': cam['flipped'], 'is_ref': c == 0, 'stop': stop})
    ref = recs[0]
    # 보정이 본 좌우: 보정은 경기장 대칭이라 '카메라 쪽이 가까운 터치라인'으로 가정한다 → 뒤집힌 자리는 180° 돌아간 좌표가 나온다
    for r in recs:
        if r['flipped'] and r['E'] is not None:
            r['E'] = np.array([[-1, 0, FIELD_X], [0, -1, 0], [0, 0, 1.0]]) @ r['E']
    ref['align'] = {'status': 'auto', 'offset': 0.0, 'flip': ref['flipped']}
    ref['track'] = ball_track(ref, ref['E'], ref['flipped'])
    ref['players'] = player_frames(ref, ref['E'], ref['flipped'])
    # 기준 카메라의 좌우는 경기 좌표의 정의다(실제에서는 사용자가 '오른쪽 골대'를 정한다). 시뮬레이션은 정답 좌우를 준다.
    res = {'seed': seed, 'K': k, 'cams': []}
    for r in recs[1:]:
        if r['calib_fail']:
            r['align'] = {'status': 'uncertain', 'offset': None, 'flip': None, 'why': 'calib_fail'}
        else:
            r['align'] = align(ref, r, r['E'])
            if (inject or manual) and r['align']['status'] != 'auto':
                # 불확실은 실제로 수동 기준점으로 맞춘다(1절). 그 카메라를 정답 offset(사람 기준점)으로 두고 통합에 넣는다.
                # 평가도 이 흐름으로 잰다(리뷰 F1: 자동만 넣으면 중복·가림 보완을 카메라 1–2대로 재게 된다). manual=False는 자동만 쓴 값.
                r['align'] = {'status': 'manual', 'offset': r['start'], 'flip': r['flipped'], 'why': r['align'].get('why')}
    for r in recs:
        overlap = max(0.0, min(ref['start'] + len(ref['frames']) / ref['fps'], r['start'] + len(r['frames']) / r['fps']) - max(ref['start'], r['start']))
        min_fps = min(ref['fps'], r['fps'])
        a = r['align']
        err = None if a['offset'] is None else a['offset'] - r['start']
        res['cams'].append({'id': r['id'], 'slot': r['slot'], 'fps': r['fps'], 'start': round(r['start'], 4), 'overlap_s': round(overlap, 2),
                            'calib_rms': round(r['calib_rms'], 3) if math.isfinite(r['calib_rms']) else None, 'calib_fail': r['calib_fail'],
                            'status': a['status'], 'why': a.get('why'), 'offset': a['offset'], 'err_ms': None if err is None else round(err * 1000, 2),
                            'frame_ms': round(1000 / min_fps, 2), 'flip_ok': None if a.get('flip') is None else a['flip'] == r['flipped'],
                            'score': a.get('score'), 'second': a.get('second'), 'is_ref': r['is_ref']})
    # 통합·채점
    shift = {recs[-1]['id']: (5.0, 0.0)} if inject == 'shift' else None
    samples = []
    t = 0.1
    while t < MATCH_S:
        samples.append(t); t += SAMPLE_S
    # 두 번 돈다(사후 분석이라 뒤 시각도 쓸 수 있다): 1회차는 모든 샘플의 track 쌍 마할라노비스²만 모으고,
    # 2회차는 그것으로 앞뒤 ±ASSOC_S/2초 평균을 써서 짝을 정한다. 지난 시간만 보면 ID가 막 바뀐 track은 근거가 없어 엇갈렸다.
    pre = {'_keep': True}
    for tm in samples:
        if 0 <= tm - ref['start'] < len(ref['frames']) / ref['fps']:
            fuse_at(recs, tm, shift, pre)
    hist = {k: v for k, v in pre.items() if isinstance(k, tuple) and len(k) == 2 and isinstance(k[0], tuple)}
    hist.update({'_sym': True, '_frozen': True, '_links': track_links(pre),
                 '_bad_pairs': {k for k, (n, tot) in pre.get('_shift_cnt', {}).items() if tot >= 10 and n / tot > SHIFT_FRAC}})
    dup_p = dup_b = n_s = merge_p = 0
    occl_n = occl_fill = 0; fill_err = []
    trace_n = trace_ok_n = 0
    cover = []
    conflicts = {'player': 0, 'ball': 0, 'shift_samples': 0, 'shift_flagged': 0, 'shift_unflagged_merged': 0, 'shift_unflagged_separate': 0}
    for tm in samples:
        if not (0 <= tm - ref['start'] < len(ref['frames']) / ref['fps']):
            continue
        f = fuse_at(recs, tm, shift, hist)
        ball_true, pls_true = world_at(w, tm)
        n_s += 1
        cover.append((tm, f['n'], f['N']))
        # 중복: 같은 정답 선수(검출이 가진 정답 번호)가 통합 점 2개 이상에 들어 있음. 위치 최근접으로 정하면 붙어 선 두 선수를 중복으로 잘못 센다
        hit = {}
        for p in f['players']:
            for who in {m['who'] for m in p['members']}:
                hit[who] = hit.get(who, 0) + 1
        dup_p += any(v > 1 for v in hit.values())
        merge_p += any(len({m['who'] for m in p['members']}) > 1 for p in f['players'])   # 다른 두 선수를 한 점으로 묶음
        dup_b += 0  # 공은 통합 결과가 하나(또는 충돌 표시 하나)라 정의상 두 번 보이지 않는다
        if f['ball'] and f['ball']['state'] == 'conflict':
            conflicts['ball'] += 1
        conflicts['player'] += sum(p['conflict'] for p in f['players'])
        # 가림 보완: 기준에서 안 보이고(가림·화면 밖), 다른 카메라 하나 이상이 보이고 참 검출을 냈다
        jr = nearest_frame(ref, tm - ref['start'])
        if jr is not None and not ref['frames'][jr]['ball_seen']:
            others = False
            for r in recs[1:]:
                if r['calib_fail'] or r['align']['status'] not in ('auto', 'manual'):
                    continue
                j = nearest_frame(r, tm - r['align']['offset'])
                if j is not None and any(b.get('true') and b['score'] >= FUSE['ball_score'] for b in r['frames'][j]['balls']):
                    others = True; break
            if others:
                occl_n += 1
                if f['ball'] and f['ball']['state'] == 'other_view':
                    occl_fill += 1; fill_err.append(float(np.linalg.norm(f['ball']['xy'] - ball_true[:2])))
        # 추적성
        for p in f['players'] + ([f['ball']] if f['ball'] else []):
            trace_n += 1
            trace_ok_n += trace_check(recs, p, shift)
        if inject == 'shift':
            sid = recs[-1]['id']
            # 밀린 카메라가 본 선수 중 다른 카메라도 본 선수: 따로 남고 '충돌'이어야 한다
            seen_by = {}
            for p in f['players']:
                for m in p['members']:
                    seen_by.setdefault(m['who'], set()).add(m['cam'])
            both = [who for who, cs in seen_by.items() if sid in cs and len(cs) > 1]
            conflicts['shift_samples'] += len(both)
            for who in both:
                pts = [p for p in f['players'] if any(m['who'] == who for m in p['members'])]
                flagged = any(p['conflict'] for p in pts) and len(pts) > 1
                conflicts['shift_flagged'] += flagged
                if not flagged:     # 표시되지 않은 샘플: 밀린 관측이 다른 카메라 관측과 한 점으로 묶였는가, 따로 남았는가(리뷰 F4)
                    one = any(len({m['cam'] for m in p['members'] if m['who'] == who}) > 1 for p in pts)
                    conflicts['shift_unflagged_merged' if one else 'shift_unflagged_separate'] += 1
    res.update({'samples': n_s, 'dup_player': dup_p, 'merge_player': merge_p, 'dup_ball': dup_b, 'occl_n': occl_n, 'occl_fill': occl_fill,
                'fill_err_med': float(np.median(fill_err)) if fill_err else None, 'trace_n': trace_n, 'trace_ok': trace_ok_n,
                'conflicts': conflicts})
    if inject == 'cut':
        r = recs[-1]
        if r['align']['status'] in ('auto', 'manual'):
            cut_t = r['align']['offset'] + r['stop']
            after = [(n, N) for tm, n, N in cover if tm > cut_t + 0.1 and tm < r['start'] + REC_S - 0.1]
            res['inject'] = {'kind': 'cut', 'after': len(after), 'flagged': sum(n < N for n, N in after), 'aligned': r['align']['status']}
        else:
            res['inject'] = {'kind': 'cut', 'aligned': False}
    elif inject == 'calib':
        r = recs[-1]
        used = any(r['id'] in p['cams'] for tm in samples[::25] if 0 <= tm < MATCH_S for p in fuse_at(recs, tm)['players'])
        res['inject'] = {'kind': 'calib', 'flagged': r['calib_fail'], 'used': used, 'rms': r['calib_rms'] if math.isfinite(r['calib_rms']) else None}
    elif inject == 'shift':
        res['inject'] = {'kind': 'shift', 'aligned': recs[-1]['align']['status'], **conflicts}
    return res


def trace_check(recs, point, shift):
    """근거로 원 검출을 다시 찾아, 그 검출의 지면 좌표(+주입한 밀림)가 근거에 적힌 좌표와 같은지."""
    by = {r['id']: r for r in recs}
    shift = shift or {}
    for m in point['members']:
        cid, tau, kind, k = m['ev']
        r = by.get(cid)
        if r is None:
            return False
        j = nearest_frame(r, tau)
        if j is None or abs(r['frames'][j]['tau'] - tau) > 1e-3:
            return False
        fr = r['frames'][j]
        if kind == 'p':
            if k >= len(fr['people']):
                return False
            px = fr['people'][k]['px']
        else:
            if k >= len(fr['balls']):
                return False
            b = fr['balls'][k]; px = [(b['bbox_px'][0] + b['bbox_px'][2]) / 2, (b['bbox_px'][1] + b['bbox_px'][3]) / 2]
        q = to_field(fr, px, r['E'], r['align']['flip'])[0] + np.asarray(shift.get(cid, (0.0, 0.0)))
        if np.linalg.norm(q - m['xy']) > 1e-6:
            return False
    return True


def summarize(results):
    cams = [c for r in results for c in r['cams'] if not c['is_ref']]
    long_ = [c for c in cams if c['overlap_s'] >= 30 and not c['calib_fail']]
    auto = [c for c in long_ if c['status'] == 'auto']
    ok = [c for c in auto if abs(c['err_ms']) <= c['frame_ms']]
    wrong = [c for c in cams if c['status'] == 'auto' and abs(c['err_ms']) > c['frame_ms']]
    short = [c for c in cams if c['overlap_s'] < 30]
    flip_ok = [c for c in auto if c['flip_ok']]
    s = sum(r['samples'] for r in results)
    errs = sorted(abs(c['err_ms']) for c in auto)
    return {
        'matches': len(results), 'cams_non_ref': len(cams),
        'align': {'overlap30': len(long_), 'auto': len(auto), 'ok': len(ok), 'ok_of_auto': round(len(ok) / max(1, len(auto)), 4),
                  'auto_of_overlap30': round(len(auto) / max(1, len(long_)), 4), 'wrong_confirmed': len(wrong),
                  'short_overlap': len(short), 'short_auto': sum(c['status'] == 'auto' for c in short),
                  'err_ms_median': errs[len(errs) // 2] if errs else None, 'err_ms_max': errs[-1] if errs else None,
                  'uncertain_why': _count(c['why'] for c in long_ if c['status'] != 'auto')},
        'flip': {'auto': len(auto), 'ok': len(flip_ok)},
        'dup': {'samples': s, 'player': sum(r['dup_player'] for r in results), 'ball': sum(r['dup_ball'] for r in results),
                'player_rate': round(sum(r['dup_player'] for r in results) / max(1, s), 5),
                'merge_rate': round(sum(r['merge_player'] for r in results) / max(1, s), 5)},
        'occlusion': {'n': sum(r['occl_n'] for r in results), 'filled': sum(r['occl_fill'] for r in results),
                      'rate': round(sum(r['occl_fill'] for r in results) / max(1, sum(r['occl_n'] for r in results)), 4),
                      'err_m_median_of_match_medians': _median([r['fill_err_med'] for r in results if r['fill_err_med'] is not None])},
        'trace': {'n': sum(r['trace_n'] for r in results), 'ok': sum(r['trace_ok'] for r in results)},
    }


def _count(xs):
    out = {}
    for x in xs:
        out[x] = out.get(x, 0) + 1
    return out


def _median(xs):
    xs = sorted(xs)
    return round(xs[len(xs) // 2], 3) if xs else None


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('mode', choices=['run', 'inject'])
    ap.add_argument('--seed', type=int, default=99)
    ap.add_argument('--matches', type=int, default=60)
    ap.add_argument('--out')
    ap.add_argument('--auto-only', action='store_true', help="통합에 자동 정렬 카메라만 넣는다(기본: 불확실은 수동 기준점으로 넣음)")
    a = ap.parse_args(argv)
    results = []
    if a.mode == 'run':
        for i in range(a.matches):
            k = (2, 3, 4)[i * 3 // a.matches] if a.matches >= 3 else 2
            results.append(match(a.seed * 1000 + i, k, manual=not a.auto_only))
            print(json.dumps({'i': i, 'K': k, 'cams': [(c['slot'], c['fps'], c['status'], c['err_ms'], c['overlap_s']) for c in results[-1]['cams'][1:]]}, ensure_ascii=False), flush=True)
        out = {'seed': a.seed, 'summary': summarize(results), 'matches': results}
    else:
        for kind in ('cut', 'calib', 'shift'):
            for i in range(a.matches):
                results.append(match(a.seed * 1000 + 500 + i, (2, 3, 4)[i % 3], inject=kind))
                print(json.dumps({'kind': kind, 'i': i, 'inject': results[-1]['inject']}, ensure_ascii=False), flush=True)
        out = {'seed': a.seed, 'inject': [r['inject'] for r in results]}
    print(json.dumps(out.get('summary', {}), ensure_ascii=False, indent=1))
    if a.out:
        p = ROOT / a.out; p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(out, ensure_ascii=False, indent=1, default=float), encoding='utf-8')


if __name__ == '__main__':
    main()
