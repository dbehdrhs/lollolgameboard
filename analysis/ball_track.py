"""#22 공 추적(표시 자료 생성 단계, 학습 없음). 경기장 좌표(m)에서 공 상태를 obs(실측) / est(추정, 반경 m) / unknown(위치 불명)으로 나눈다.

입력 프레임(시간순 dict 목록, 표본 5fps + 재탐색 E 프레임):
  {'i': 프레임, 'sus': bool, 'reset_before': bool(직전 입력 프레임과의 사이에 컷·큰 팬·움직임 없음),
   'b2t': {'X','Y','conf','px'} | None   (기존 B2t 선택: 앱 기본 공)
   'pool': [{'X','Y','s','size','dist','px', 'src'}]   (낮은 점수 후보·E 재탐색 후보, 구조 규칙 통과분)
   'persons': [[x0,y0,x1,y1], ...]       (사람 상자 px, 가림 이유 표시용)
   'kind': 'sample' | 'extra'}
출력: {i: {'st': 'obs'|'est'|'unknown', 'X','Y','r','why','src'}}

규칙(오프라인 양방향. B2t처럼 앞뒤 관측을 함께 쓴다. 실시간 추적이 아니다):
1. 관측 고르기
   - B2t 선택을 먼저 쓴다. 단, 크기 일관성(C)이 크게 어긋나면 버린다(size_reject).
   - B2t가 없는 프레임은 앞뒤 관측에서 낸 예측 위치(직전 속도 + 감속, 킥 포함) 게이트 안 후보 가운데 가장 맞는 것을 고른다.
     후보는 낮은 점수 후보(0.05–0.3, 구조 규칙 통과, 크기 일관성 통과)와 E 재탐색 후보다.
2. 관측 사이 채우기(관측이 없는 프레임)
   - 컷·큰 팬을 넘으면 unknown(cut). 그 프레임이 보정 의심(sus)이면 unknown(sus).
   - 앞(A)·뒤(B) 관측이 2초 안에 있고 서로 이어지면 est: 위치는 A→B 보간, 반경은 r0 + k·(가까운 관측까지 시간).
     A의 속도로 예측한 위치가 B와 크게 어긋나면(굴절·다른 선수 터치) 짧은 유지(HOLD) 뒤 unknown(deflect).
   - 한쪽만 있으면 그 관측의 속도로 2초까지 외삽(est, 반경은 시간에 비례해 커짐). 경기장 밖으로 나가면 unknown(out). 2초를 넘으면 unknown(timeout).
   - 둘 다 없으면 unknown(lost).
기준선(현재 방식) 재현은 baseline_display()다. app/field_view.mjs motionObjects의 공 규칙(5fps 표본 사이 보간, 공백 ≤10프레임, 40 m/s)과 같다.
"""
from __future__ import annotations

import math

FPS = 25.0
P = dict(
    K_SIZE=340.0,                 # 공 화면 크기(px) × 카메라 거리(m)의 중앙값(B2 공 6,831개, holdout ±10초 제외)
    SIZE_LOW=(0.55, 1.9),         # 낮은 점수·E 후보 허용 크기비(측정/기대)
    SIZE_B2T=(0.35, 2.6),         # B2t 선택도 이 밖이면 버린다(신발·머리·원거리 잡음)
    MAX_GAP_S=2.0,                # 추정 상한(10표본)
    HOLD_S=0.4,                   # 굴절 의심일 때 추정을 유지하는 시간(현재 표시 유지 한도와 같음)
    VMAX=35.0,                    # 공 최대 속도(m/s)
    VEL_WINDOW_S=0.6,             # 속도를 낼 때 쓰는 직전 관측 간격 상한
    DECEL=0.6,                    # 지면 감속(1/s, 지수): 이동 = v·(1−e^(−kτ))/k
    GATE0=1.5, GATE_V=6.0,        # 관측 고르기 게이트(m) = GATE0 + GATE_V·τ (상한 GATE_MAX)
    GATE_MAX=10.0,
    R0=2.5, R_V=10.0,             # 추정 반경(m) = R0 + R_V·τ (τ = 가까운 관측까지 시간). 시뮬레이션 조정 장면(seed 99)에서 재등장 적중 80% 이상이 되게 정함
    R_MAX=10.0,
    DEFLECT_SLACK=2.0,            # 예측-재등장 거리 > 게이트 + 이 값이면 굴절 의심
    OUT_MARGIN=1.0,               # 경기장 밖 판정 여유(m)
    SPIKE_M=6.0, SPIKE_V=10.0,    # 튀는 관측: 앞뒤 관측(0.6초 안)이 서로 이어지는데 그 보간 위치에서 SPIKE_M + SPIKE_V·τ 넘게 떨어진 관측은 버린다
    SUPPORT_S=1.0,                # 추정의 양 끝 관측은 이 시간 안에 서로 이어지는 다른 관측이 있어야 한다(홀로 뜬 관측에서 추정을 늘이지 않음)
    INTERP_V=20.0,                # 보간 추정을 잇는 최대 평균 속도(m/s)
    EXTRAP_S=1.0,                 # 한쪽 관측만 있을 때 외삽 상한(초). 속도가 확인된 관측(연속 2개)에서만
    SUPPORT_BOTH=True,            # 보간 추정의 양 끝 관측이 모두 지지돼야 한다(조정 장면에서 잘못된 확신이 줄어듦)
)


def size_ratio(c, k=P['K_SIZE']):
    if not c.get('size') or not c.get('dist'):
        return None
    return c['size'] * c['dist'] / k


def size_ok(c, rng):
    r = size_ratio(c)
    return r is None or rng[0] <= r <= rng[1]


def _velocity(obs_list, j, p=P):
    """obs_list[j] 시점의 속도(m/s): 직전 관측과의 차. 없거나 너무 멀면 None."""
    if j <= 0:
        return None
    (ta, a), (tb, b) = obs_list[j - 1], obs_list[j]
    dt = tb - ta
    if dt <= 0 or dt > p['VEL_WINDOW_S'] or a.get('seg') != b.get('seg'):
        return None
    vx, vy = (b['X'] - a['X']) / dt, (b['Y'] - a['Y']) / dt
    sp = math.hypot(vx, vy)
    if sp > p['VMAX']:
        return None
    return vx, vy


def _travel(v, tau, p=P):
    if v is None:
        return 0.0, 0.0
    k = p['DECEL']
    f = (1 - math.exp(-k * tau)) / k if k > 0 else tau
    return v[0] * f, v[1] * f


def _gate(tau, p=P):
    return min(p['GATE_MAX'], p['GATE0'] + p['GATE_V'] * tau)


def _radius(tau, p=P):
    return min(p['R_MAX'], p['R0'] + p['R_V'] * tau)


def _segments(frames):
    """컷·큰 팬으로 나눈 구간 번호."""
    seg, out = 0, {}
    for f in frames:
        if f.get('reset_before'):
            seg += 1
        out[f['i']] = seg
    return out


def _out_of_pitch(X, Y, dims, m):
    return X < -m or X > dims['length'] + m or abs(Y) > dims['width'] / 2 + m


def track(frames, dims, p=P, use_pool=True):
    frames = sorted(frames, key=lambda f: f['i'])
    seg = _segments(frames)
    # 1단계: B2t 관측(크기 일관성으로 걸러냄)
    obs = {}
    for f in frames:
        b = f.get('b2t')
        if b and b.get('X') is not None and size_ok(b, p['SIZE_B2T']):
            obs[f['i']] = {'X': b['X'], 'Y': b['Y'], 'src': 'b2t_' + b.get('conf', 'obs'), 'seg': seg[f['i']], 'px': b.get('px'), 's': b.get('s', 1.0 if b.get('conf', 'obs') == 'obs' else 0.2)}
    # 2단계: 앞뒤 관측 예측으로 낮은 점수·E 후보 받기(앞→뒤, 뒤→앞 두 번. 받은 관측은 다음 예측에 쓴다)
    if use_pool:
        for direction in (1, -1):
            order = frames if direction == 1 else list(reversed(frames))
            hist = []   # (t, obs) 진행 방향 순서
            for f in order:
                i, t = f['i'], f['i'] / FPS
                if hist and hist[-1][1]['seg'] != seg[i]:
                    hist = []
                if i in obs:
                    hist.append((t, obs[i])); continue
                if not hist or f.get('sus') or not f.get('pool'):
                    continue
                tl, last = hist[-1]
                tau = abs(t - tl)
                if tau > p['MAX_GAP_S']:
                    continue
                v = None
                if len(hist) >= 2:
                    (t0, a), (t1, b) = hist[-2], hist[-1]
                    dt = abs(t1 - t0)
                    if 0 < dt <= p['VEL_WINDOW_S']:
                        v = ((b['X'] - a['X']) / dt, (b['Y'] - a['Y']) / dt)
                        if math.hypot(*v) > p['VMAX']:
                            v = None
                dx, dy = _travel(v, tau, p)
                px_, py_ = last['X'] + dx, last['Y'] + dy
                g = _gate(tau, p)
                best, bs = None, None
                for c in f['pool']:
                    if c.get('X') is None or not size_ok(c, p['SIZE_LOW']):
                        continue
                    d = math.hypot(c['X'] - px_, c['Y'] - py_)
                    if d > g:
                        continue
                    sc = c['s'] * (1 - 0.5 * d / g)
                    if best is None or sc > bs:
                        best, bs = c, sc
                if best is not None:
                    obs[i] = {'X': best['X'], 'Y': best['Y'], 'src': best.get('src', 'low'), 'seg': seg[i], 'px': best.get('px'), 's': best['s']}
                    hist.append((t, obs[i]))
    # 2b: 튀는 관측 제거(공은 순간 이동하지 않는다. 앞뒤가 서로 이어지는데 혼자 멀리 있으면 오검출로 본다)
    ks = sorted(obs)
    drop = set()
    for n in range(1, len(ks) - 1):
        a, k, b = ks[n - 1], ks[n], ks[n + 1]
        A, K, B = obs[a], obs[k], obs[b]
        if not (A['seg'] == K['seg'] == B['seg']):
            continue
        ta, tk, tb = a / FPS, k / FPS, b / FPS
        if tb - ta > 2 * p['VEL_WINDOW_S']:
            continue
        if math.hypot(B['X'] - A['X'], B['Y'] - A['Y']) > p['INTERP_V'] * (tb - ta) + 2.0:
            continue
        w = (tk - ta) / (tb - ta)
        ix, iy = A['X'] + (B['X'] - A['X']) * w, A['Y'] + (B['Y'] - A['Y']) * w
        if math.hypot(K['X'] - ix, K['Y'] - iy) > p['SPIKE_M'] + p['SPIKE_V'] * min(tk - ta, tb - tk):
            drop.add(k)
    for k in drop:
        del obs[k]
    spikes = drop
    # 3단계: 상태 채우기
    keys = sorted(obs)
    olist = [(k / FPS, {**obs[k], 'i': k}) for k in keys]
    vel = {olist[j][1]['i']: _velocity(olist, j, p) for j in range(len(olist))}
    vel_back = {}
    for j in range(len(olist)):   # 뒤 관측에서 거꾸로 외삽할 때: 다음 관측과의 차(시간 반대 방향)
        if j + 1 < len(olist):
            (ta, a), (tb, b) = olist[j], olist[j + 1]
            dt = tb - ta
            if 0 < dt <= p['VEL_WINDOW_S'] and a['seg'] == b['seg']:
                v = (-(b['X'] - a['X']) / dt, -(b['Y'] - a['Y']) / dt)
                vel_back[a['i']] = v if math.hypot(*v) <= p['VMAX'] else None
    support = {}
    for j in range(len(olist)):
        t0, o = olist[j]; ok = False
        for jj in (j - 1, j + 1):
            if 0 <= jj < len(olist):
                t1, o1 = olist[jj]
                if o1['seg'] == o['seg'] and abs(t1 - t0) <= p['SUPPORT_S'] and math.hypot(o1['X'] - o['X'], o1['Y'] - o['Y']) <= p['INTERP_V'] * abs(t1 - t0) + 2.0:
                    ok = True
        support[o['i']] = ok
    import bisect
    out = {}
    for f in frames:
        i, t = f['i'], f['i'] / FPS
        if i in obs:
            o = obs[i]
            out[i] = {'st': 'obs', 'X': o['X'], 'Y': o['Y'], 'r': 0.0, 'why': '', 'src': o['src'], 'px': o.get('px'), 's': o.get('s')}
            continue
        if f.get('sus'):
            out[i] = {'st': 'unknown', 'why': 'sus'}; continue
        j = bisect.bisect_left(keys, i)
        A = olist[j - 1][1] if j > 0 else None
        B = olist[j][1] if j < len(keys) else None
        if A is not None and A['seg'] != seg[i]:
            A = None
        if B is not None and B['seg'] != seg[i]:
            B = None
        ta = t - A['i'] / FPS if A else None
        tb = B['i'] / FPS - t if B else None
        if A and ta > p['MAX_GAP_S']:
            A = None
        if B and tb > p['MAX_GAP_S']:
            B = None
        if A is None and B is None:
            why = 'cut' if ((j > 0 and olist[j - 1][1]['seg'] != seg[i] and t - olist[j - 1][0] <= p['MAX_GAP_S']) or
                            (j < len(keys) and olist[j][1]['seg'] != seg[i] and olist[j][0] - t <= p['MAX_GAP_S'])) else ('timeout' if (j > 0 or j < len(keys)) else 'lost')
            out[i] = {'st': 'unknown', 'why': why}; continue
        occl = _occluded(f, A, B)
        if A and B:
            span = ta + tb
            direct = math.hypot(B['X'] - A['X'], B['Y'] - A['Y'])
            vA = vel.get(A['i'])
            deflect = False
            if vA is not None and support[A['i']]:
                dx, dy = _travel(vA, span, p)
                deflect = math.hypot(A['X'] + dx - B['X'], A['Y'] + dy - B['Y']) > _gate(span, p) + p['DEFLECT_SLACK']
            if direct > p['INTERP_V'] * span + 2.0 or deflect:
                out[i] = {'st': 'unknown', 'why': 'deflect'}; continue
            if not ((support[A['i']] and support[B['i']]) if p['SUPPORT_BOTH'] else (support[A['i']] or support[B['i']])):
                out[i] = {'st': 'unknown', 'why': 'unsupported'}; continue
            w = ta / span
            X, Y = A['X'] + (B['X'] - A['X']) * w, A['Y'] + (B['Y'] - A['Y']) * w
            out[i] = {'st': 'est', 'X': round(X, 2), 'Y': round(Y, 2), 'r': round(_radius(min(ta, tb), p), 2), 'why': occl or 'gap', 'src': 'interp'}
            continue
        base, tau = (A, ta) if A else (B, tb)
        v = vel.get(A['i']) if A else vel_back.get(B['i'])
        if v is None or not support[base['i']] or tau > p['EXTRAP_S']:
            out[i] = {'st': 'unknown', 'why': 'timeout' if tau > p['EXTRAP_S'] else 'no_velocity'}; continue
        dx, dy = _travel(v, tau, p)
        X, Y = base['X'] + dx, base['Y'] + dy
        if _out_of_pitch(X, Y, dims, p['OUT_MARGIN']):
            out[i] = {'st': 'unknown', 'why': 'out'}; continue
        out[i] = {'st': 'est', 'X': round(X, 2), 'Y': round(Y, 2), 'r': round(_radius(tau, p), 2), 'why': occl or 'gap', 'src': 'extrap'}
    for k in spikes:
        if k in out and out[k]['st'] != 'obs':
            out[k]['spike'] = True
    return out


def _occluded(f, A, B):
    """마지막 관측 화면 위치가 지금 사람 상자 안이면 '가려짐'으로 표시(이유 문구용)."""
    ref = (A or B).get('px') if (A or B) else None
    if not ref:
        return None
    for b in f.get('persons') or []:
        if b[0] - 4 <= ref[0] <= b[2] + 4 and b[1] <= ref[1] <= b[3] + 4:
            return 'occluded'
    return None


# ── 기준선: 현재 앱 표시(B2t + motionObjects 공 규칙) ──
BASE = dict(ballGap=10, ballMaxSpeed=40.0)


def baseline_display(balls, sus, frame, b=BASE):
    """balls: {프레임: (X, Y)} B2t 공(앱 자료). sus: {프레임: 0/1}(앱에 있는 프레임만). frame에서 보이는 공 (X, Y) 또는 None.
    app/field_view.mjs motionObjects의 공 부분과 같은 규칙."""
    if frame not in sus:
        return None
    if frame in balls:
        return balls[frame]
    f_s = sus[frame]
    prev, pj = None, 0
    for j in range(1, b['ballGap'] + 1):
        g = frame - j
        if g not in sus or sus[g] != f_s:
            break
        if g in balls:
            prev, pj = balls[g], j; break
    if prev is None:
        return None
    nxt, nj = None, 0
    j = 1
    while j + pj <= b['ballGap']:
        g = frame + j
        if g not in sus or sus[g] != f_s:
            break
        if g in balls:
            nxt, nj = balls[g], j; break
        j += 1
    span = pj + nj
    if nxt is not None and math.hypot(nxt[0] - prev[0], nxt[1] - prev[1]) / (span / FPS) <= b['ballMaxSpeed']:
        t = pj / span
        return (prev[0] + (nxt[0] - prev[0]) * t, prev[1] + (nxt[1] - prev[1]) * t)
    if pj <= 4:
        return prev
    if nxt is not None:
        return prev
    return None


def display_at(states, frame, keys=None):
    """새 추적의 프레임별 표시(표본 사이 프레임): 앞뒤 상태 프레임 사이를 잇는다.
    둘 다 obs/est면 위치·반경 보간(상태는 더 약한 쪽), 한쪽이 unknown이면 가까운 쪽(같으면 앞) 상태."""
    import bisect
    if frame in states:
        return states[frame]
    keys = keys if keys is not None else sorted(states)
    j = bisect.bisect_left(keys, frame)
    if j == 0 or j >= len(keys):
        return None
    a, b = states[keys[j - 1]], states[keys[j]]
    ia, ib = keys[j - 1], keys[j]
    if ib - ia > 10:
        return None
    if a['st'] != 'unknown' and b['st'] != 'unknown' and math.hypot(b['X'] - a['X'], b['Y'] - a['Y']) / ((ib - ia) / FPS) <= BASE['ballMaxSpeed']:
        w = (frame - ia) / (ib - ia)
        st = 'obs' if a['st'] == b['st'] == 'obs' else 'est'
        r = (a.get('r', 0) + (b.get('r', 0) - a.get('r', 0)) * w) if st == 'est' else 0.0
        if st == 'est' and r < P['R0']:
            r = P['R0']
        return {'st': st, 'X': a['X'] + (b['X'] - a['X']) * w, 'Y': a['Y'] + (b['Y'] - a['Y']) * w, 'r': r, 'why': b.get('why') or a.get('why')}
    near = a if frame - ia <= ib - frame else b
    return near
