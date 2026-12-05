"""#61 4판(docs/research/field-keypoints-61.md 6절): 1판 모델 기준점 → 카메라 제약 풀이(C 고정, pan·tilt·roll·f) + 인과 칼만.

  python.exe -u -m analysis.fieldkp61_cam peaks --q 4 --split val --labels labels3   # GPU, 기준점 봉우리 저장(두 방식)
  python.exe -u -m analysis.fieldkp61_cam peaks --q 3 --split eval
  python3 -m analysis.fieldkp61_cam params                              # 1·2·4Q로 봉우리 방식·칼만 잡음 정하기(3Q 안 씀)
  python3 -m analysis.fieldkp61_cam diag                                # 3Q 진단(판정 전): 풀이 하한, 3 m 초과 원인 나누기
  python3 -m analysis.fieldkp61_cam eval                                # 3Q 판정
5판(문서 8절, 평가 2Q):
  python.exe -u -m analysis.fieldkp61_cam peaks --run run5 --q 4 --split val --labels labels3   # GPU
  python.exe -u -m analysis.fieldkp61_cam peaks --run run5 --q 2 --split eval --labels labels5  # GPU(판정용)
  python.exe -u -m analysis.fieldkp61_cam peaks --run run --q 2 --split eval --labels labels5   # GPU(1판 참고)
  python3 -m analysis.fieldkp61_cam params5    # 문턱·칼만(1·3·4Q, 2Q 안 씀) → cam-params5.json
  python3 -m analysis.fieldkp61_cam gt2        # 2Q 정답 기준점 '새 값' 비율 G(모델 안 씀) → cam-gt2-q2.json
  python3 -m analysis.fieldkp61_cam eval5      # 2Q 판정 → cam-eval5-q2.json (+ 1판 참고 cam-ref1-q2.json)
"""
import json
import math
import sys
import time
from pathlib import Path

import numpy as np
from scipy.optimize import least_squares

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'analysis/work/field'))
from analysis.field_ptz import axes  # noqa: E402
from analysis.field_export import ground  # noqa: E402

D = ROOT / 'analysis/work/issue61'
FIT = json.loads((ROOT / 'analysis/work/field/fit-v54b.json').read_text(encoding='utf-8'))
BASE = FIT['cams']['4475']
C = np.asarray(BASE['C'])
ROLL_BOUND = 0.15            # rad, |roll| ≤ 약 8.6°(고정 설치). 4Q 검증 정답 풀이에서 roll p10–p90 −0.071…0.000
F_BOUND = (500.0, 5000.0)
LOSS_PX, REJECT_PX, MIN_INL, REP_MAX = 3.0, 8.0, 6, 4.0
STEP = 5                     # 0.2초
GATE = 13.28                 # χ²(4) 99%: 이보다 큰 혁신이면 관측을 버리고 예측만 쓴다
LOST = 10                    # 0.4초 넘게 받은 관측이 없으면 다음 성공 풀이로 다시 시작한다
X2 = 1280 / 640


def cam_of(x):
    return {'C': BASE['C'], 'pan': float(x[0]), 'tilt': float(x[1]), 'roll': float(x[2]), 'f': float(x[3]), 'k1': BASE['k1']}


def proj(x, P):
    xc, yc, zc = [np.array(v) for v in axes(x[0], x[1], x[2])]
    v = P - C
    z = v @ zc
    ok = z > 1.0
    z = np.where(ok, z, 1.0)
    return np.c_[640 + x[3] * (v @ xc) / z, 360 + x[3] * (v @ yc) / z], ok


def wrap(a):
    return (a + math.pi) % (2 * math.pi) - math.pi


STARTS = [(p, t, BASE['roll'], f) for p in np.arange(-math.pi, math.pi, 0.05) for t in (0.03, 0.06, 0.09, 0.12, 0.16) for f in (850, 1000, 1150, 1350, 1600, 2000)]


def solve(world, uv, w, x0=None):
    """기준점(세계 world[n,3], 영상 uv[n,2], 확신 w[n]) → (x, 인라이어 수, 인라이어 재투영 중앙값 px) 또는 None.
    가중 soft-L1 최소제곱 → 8 px 넘는 점 빼고 한 번 더."""
    if len(uv) < 4:
        return None
    sw = np.sqrt(w)
    lo = [-np.inf, -0.6, -ROLL_BOUND, F_BOUND[0]]
    hi = [np.inf, 0.8, ROLL_BOUND, F_BOUND[1]]

    def res(x, keep):
        q, ok = proj(x, world[keep])
        return (np.where(ok[:, None], q - uv[keep], 500.0) * sw[keep, None]).ravel()

    keep = np.ones(len(uv), bool)
    if x0 is None:
        cost = [float(np.sum(res(s, keep) ** 2)) for s in STARTS]
        cands = [STARTS[k] for k in np.argsort(cost)[:6]]
    else:
        cands = [x0]
    best = None
    for s in cands:
        s = np.clip(np.array(s, float), np.array(lo) + 1e-9, np.array(hi) - 1e-9) if x0 is not None else np.array(s, float)
        r = least_squares(res, s, args=(keep,), bounds=(lo, hi), loss='soft_l1', f_scale=LOSS_PX, max_nfev=100)
        if best is None or r.cost < best.cost:
            best = r
    q, ok = proj(best.x, world)
    err = np.where(ok, np.hypot(*(q - uv).T), 1e9)
    keep = err <= REJECT_PX
    if keep.sum() < MIN_INL:
        return None
    r = least_squares(res, best.x, args=(keep,), bounds=(lo, hi), loss='soft_l1', f_scale=LOSS_PX, max_nfev=100)
    q, ok = proj(r.x, world)
    err = np.where(ok, np.hypot(*(q - uv).T), 1e9)
    inl = err <= REJECT_PX
    if inl.sum() < MIN_INL:
        return None
    x = r.x.copy()
    x[0] = wrap(x[0])
    return x, int(inl.sum()), float(np.median(err[inl]))


class Kalman:
    """상태 [pan, tilt, roll, f, 각 속도](0.2초당). 등속 모형, 잡음은 1·2·4Q에서 정한 값(params)."""

    def __init__(self, qd, rd):
        self.Qd, self.Rd = np.diag(qd), np.diag(rd)
        self.x, self.P, self.last = None, None, None
        F = np.eye(8)
        F[:4, 4:] = np.eye(4)
        self.F, self.Hm = F, np.c_[np.eye(4), np.zeros((4, 4))]
        G = np.r_[0.5 * np.eye(4), np.eye(4)]
        self.Q = G @ self.Qd @ G.T

    def step(self, i, z):
        """z(관측 4값) 또는 None. 돌려줌: (상태 4값 또는 None, 관측을 받았는지)"""
        if self.x is not None and i - self.last > LOST:
            self.x = None
        if self.x is None:
            if z is None:
                return None, False
            self.x, self.P, self.last, self.last_pred = np.r_[z, np.zeros(4)], np.diag(np.r_[np.diag(self.Rd), np.diag(self.Qd) * 25]), i, i
            return self.x[:4].copy(), True
        n = max(1, round((i - self.last_pred) / STEP))
        for _ in range(n):
            self.x, self.P = self.F @ self.x, self.F @ self.P @ self.F.T + self.Q
        self.last_pred = i
        if z is None:
            return self.x[:4].copy(), False
        y = z - self.Hm @ self.x
        y[0] = wrap(y[0])
        S = self.Hm @ self.P @ self.Hm.T + self.Rd
        if float(y @ np.linalg.solve(S, y)) > GATE:
            return self.x[:4].copy(), False
        K = self.P @ self.Hm.T @ np.linalg.inv(S)
        self.x = self.x + K @ y
        self.x[0] = wrap(self.x[0])
        self.P = (np.eye(8) - K @ self.Hm) @ self.P
        self.last = i
        return self.x[:4].copy(), True


def peaks_cmd(q, split, prefix='labels', run='run'):
    """모델(run) 열지도 → 기준점마다 [값, 가중평균 x, y, 포물선 x, y](1280×720). GPU 한 프로세스"""
    import cv2
    import torch
    from analysis.fieldkp61_train import gpu_lock, load_net
    lab = json.loads((D / f'{prefix}-q{q}.json').read_text(encoding='utf-8'))
    rows = [r for r in lab['rows'] if r['split'] == split]
    gpu_lock()
    dev = torch.device('cuda')
    ck = torch.load(D / run / 'best.pt', map_location=dev)
    S = ck.get('stride', 4)
    net = load_net(ck, dev)
    out = {}
    for k in range(0, len(rows), 16):
        batch = rows[k:k + 16]
        imgs = [cv2.imdecode(np.fromfile(str(D / 'img' / f"q{r['q']}-{r['i']}.jpg"), np.uint8), cv2.IMREAD_COLOR) for r in batch]
        x = torch.from_numpy(np.stack([im[..., ::-1].transpose(2, 0, 1) for im in imgs]).astype(np.float32) / 255.).to(dev)
        with torch.no_grad():
            hms = net(x).float().cpu().numpy()
        for r, hm in zip(batch, hms):
            out[r['i']] = [peak_both(m, S) for m in hm]
    (D / f"peaks-q{q}-{split}{'' if run == 'run' and prefix != 'labels5' else '-' + run}.json").write_text(json.dumps(out), encoding='utf-8')
    print(len(out))


def peak_both(m, S):
    k = int(m.argmax())
    y, x = divmod(k, m.shape[1])
    v = float(m[y, x])
    y0, y1, x0, x1 = max(0, y - 1), min(m.shape[0], y + 2), max(0, x - 1), min(m.shape[1], x + 2)
    w = np.clip(m[y0:y1, x0:x1], 0, None)
    yy, xx = np.mgrid[y0:y1, x0:x1]
    cx, cy = (w * xx).sum() / max(w.sum(), 1e-9), (w * yy).sum() / max(w.sum(), 1e-9)

    def para(a, b, c):   # 로그 열지도 3점 포물선(가우스 봉우리) 꼭짓점 이동
        a, b, c = [math.log(max(t, 1e-6)) for t in (a, b, c)]
        d = a - 2 * b + c
        return 0.0 if d >= 0 else max(-0.5, min(0.5, 0.5 * (a - c) / d))
    px = x + (para(m[y, x - 1], m[y, x], m[y, x + 1]) if 0 < x < m.shape[1] - 1 else 0.0)
    py = y + (para(m[y - 1, x], m[y, x], m[y + 1, x]) if 0 < y < m.shape[0] - 1 else 0.0)
    to = lambda c: round((c * S + (S - 1) / 2) * X2, 2)
    return [round(v, 4), to(cx), to(cy), to(px), to(py)]


PEAK = 0.25


def observations(world, pk, method, thr=PEAK):
    """봉우리 목록 → (세계, 영상, 확신). method 'wm'(가중평균) 또는 'para'(포물선)"""
    j = 1 if method == 'wm' else 3
    idx = [k for k, p in enumerate(pk) if p[0] >= thr]
    return world[idx], np.array([[pk[k][j], pk[k][j + 1]] for k in idx]).reshape(-1, 2), np.array([pk[k][0] for k in idx])


def gt_obs(world, kp):
    """정답 기준점(labels: 640×360 좌표, 세 번째 값 = 화면 안) → 1280×720"""
    idx = [k for k, p in enumerate(kp) if p[2]]
    return world[idx], np.array([[kp[k][0] * X2, kp[k][1] * X2] for k in idx]).reshape(-1, 2), np.ones(len(idx))


def params_cmd():
    """3Q를 쓰지 않고 정한다.
    1) 봉우리 방식: 4Q 검증(끝 20%)에서 정답 기준점과의 px 차이 중앙값이 작은 쪽.
    2) 칼만 과정 잡음: 1·2·4Q 정답 기준점으로 푼 카메라를 0.2초(5프레임) 간격으로 이어 2차 차분 표준편차(견고: 1.4826·MAD).
    3) 관측 잡음: 4Q 검증에서 모델 기준점 풀이 − 정답 풀이 차이의 견고 표준편차."""
    world = np.array(json.loads((D / 'labels-q4.json').read_text(encoding='utf-8'))['kp_world'])
    lab4 = {r['i']: r for r in json.loads((D / 'labels3-q4.json').read_text(encoding='utf-8'))['rows'] if r['split'] == 'val'}   # 4Q 끝 20%(1판 학습 밖)
    pk4 = {int(k): v for k, v in json.loads((D / 'peaks-q4-val.json').read_text(encoding='utf-8')).items()}
    px = {'wm': [], 'para': []}
    for i, pk in pk4.items():
        kp = lab4[i]['kp']
        for k, p in enumerate(pk):
            g = kp[k]
            if p[0] >= PEAK and g[2]:
                px['wm'].append(math.hypot(p[1] - g[0] * X2, p[2] - g[1] * X2))
                px['para'].append(math.hypot(p[3] - g[0] * X2, p[4] - g[1] * X2))
    pxm = {k: float(np.median(v)) for k, v in px.items()}
    method = min(pxm, key=pxm.get)
    rob = lambda a: float(1.4826 * np.median(np.abs(np.asarray(a) - np.median(a, axis=0)), axis=0)) if np.ndim(a) == 1 else (1.4826 * np.median(np.abs(a - np.median(a, axis=0)), axis=0))
    acc = []
    for q in (1, 2, 4):
        cache = D / f'cam-gt-q{q}.json'
        if cache.exists():
            sol = {int(k): np.array(v) for k, v in json.loads(cache.read_text(encoding='utf-8')).items()}
        else:
            rows = {r['i']: r for r in json.loads((D / f'labels3-q{q}.json').read_text(encoding='utf-8'))['rows']}
            sol, prev = {}, None
            for i in sorted(rows):
                o = gt_obs(world, rows[i]['kp'])
                s = solve(*o, x0=prev) if prev is not None else None
                if s is None or s[2] > REP_MAX:
                    s = solve(*o)
                if s and s[2] <= REP_MAX:
                    sol[i], prev = s[0], s[0]
            cache.write_text(json.dumps({i: v.tolist() for i, v in sol.items()}), encoding='utf-8')
        # labels3는 i % 3 != 2만 있어 5프레임 간격 셋은 늘 하나가 빠진다. 6프레임(0.24초, 같은 나머지) 간격으로 재고 (5/6)²로 0.2초에 맞춘다
        for i in sol:
            if i + 6 in sol and i + 12 in sol:
                a, b, c = sol[i], sol[i + 6], sol[i + 12]
                d = c - 2 * b + a
                d[0] = wrap(c[0] - b[0]) - wrap(b[0] - a[0])
                acc.append(d * (5 / 6) ** 2)
    acc = np.array(acc)
    qd = rob(acc) ** 2
    meas = []
    prev = None
    for i in sorted(pk4):
        g = solve(*gt_obs(world, lab4[i]['kp']))
        m = solve(*observations(world, pk4[i], method))
        if g and m and g[2] <= REP_MAX and m[2] <= REP_MAX:
            d = m[0] - g[0]
            d[0] = wrap(d[0])
            meas.append(d)
    rd = rob(np.array(meas)) ** 2
    res = {'peak_px_median': pxm, 'method': method, 'accel_pairs': len(acc), 'Q_diag': qd.tolist(), 'meas_pairs': len(meas), 'R_diag': rd.tolist()}
    (D / 'cam-params.json').write_text(json.dumps(res, indent=1), encoding='utf-8')
    print(json.dumps(res))


def run_q3(source):
    """3Q 판정 프레임 순서대로(5프레임마다) 풀이 + 칼만. source 'model'(1판 봉우리) 또는 'gt'(정답 기준점, 풀이 하한)"""
    return run_q(3, source, 'labels', 'peaks-q3-eval.json', json.loads((D / 'cam-params.json').read_text(encoding='utf-8')))


def run_q(q, source, labels, peaks, prm, thr=PEAK, split='eval'):
    """쿼터 q의 split 프레임 순서대로 풀이 + 칼만(prm: 잡음·방식, Q_scale 있으면 과정 잡음에 곱함)."""
    from analysis.realtime_r2 import offline_map, img_points, P
    from analysis.board_export import load_chunks
    lab = json.loads((D / f'{labels}-q{q}.json').read_text(encoding='utf-8'))
    world = np.array(lab['kp_world'])
    rows = [r for r in lab['rows'] if r['split'] == split]
    pk = {int(k): v for k, v in json.loads((D / peaks).read_text(encoding='utf-8')).items()} if source == 'model' else None
    m = offline_map(q)
    oa = {int(k): v['cam'] for k, v in m['anchors'].items() if 'cam' in v}
    of = {int(k): v for k, v in m['frames'].items() if v.get('a') is not None and v['a'] in oa}
    persons = {f['index']: [c['bbox_px'] for c in f['modes']['full']['candidates'] if c['raw_class'] == 'person' and c['score'] >= .5]
               for f in load_chunks(ROOT / f'analysis/work/full/q{q}/persons')}
    kf = Kalman(np.asarray(prm['Q_diag']) * prm.get('Q_scale', 1), prm['R_diag'])
    per, prev = [], None
    for r in rows:
        i = r['i']
        o = observations(world, pk[i], prm['method'], thr) if source == 'model' else gt_obs(world, r['kp'])
        t0 = time.perf_counter()
        s = solve(*o, x0=prev[1]) if prev and i - prev[0] <= LOST else None
        if s is None or s[2] > REP_MAX:
            s = solve(*o)
        ms = (time.perf_counter() - t0) * 1000
        ok = s is not None and s[2] <= REP_MAX
        if ok:
            prev = (i, s[0])
        x, fresh = kf.step(i, s[0] if ok else None)
        rec = {'i': i, 'sus': r['sus'], 'n': len(o[0]), 'ok': ok, 'fresh': fresh, 'ms': round(ms, 1)}
        if s:
            rec['inl'], rec['rep'] = s[1], round(s[2], 2)
        fr = of.get(i)
        if fr:
            for key, xx in (('feet_raw', s[0] if ok else None), ('feet', x)):
                if xx is None:
                    continue
                cam = cam_of(xx)
                d = []
                for b in persons.get(i, []):
                    p = ((b[0] + b[2]) / 2, b[3])
                    gc, go = ground(cam, np.eye(3).tolist(), p), ground(oa[fr['a']], fr['T'], p)
                    if gc is not None and go is not None:
                        d.append(round(math.dist(gc, go), 3))
                rec[key] = d
            if x is not None:
                po, oko = img_points(oa[fr['a']], fr['T'])
                pc, okc = proj(x, P)
                ins = oko & okc & (po[:, 0] >= 0) & (po[:, 0] < 1280) & (po[:, 1] >= 0) & (po[:, 1] < 720)
                rec['line'] = round(float(np.median(np.hypot(*(pc[ins] - po[ins]).T))), 2) if ins.any() else None
        if source == 'model':   # 진단: 정답 기준점과 모델 기준점 px 차이(보인 점)
            j = 1 if prm['method'] == 'wm' else 3
            e = [math.hypot(p[j] - g[0] * X2, p[j + 1] - g[1] * X2) for p, g in zip(pk[i], r['kp']) if p[0] >= thr and g[2]]
            rec['kp_px'] = round(float(np.median(e)), 2) if e else None
        per.append(rec)
    return per, set(of)


def summary(per, of, minutes_3q=True):
    judged = [p for p in per if not p['sus'] and p['i'] in of]
    q = lambda v, pc: round(float(np.percentile(v, pc)), 3) if v else None
    fr = [p for p in judged if p['fresh'] and p.get('feet')]
    raw = [p for p in judged if p['ok'] and p.get('feet_raw')]
    minutes = []
    for mi in range(10 if minutes_3q else 0):
        lo, hi = 15500 + mi * 1500, 15500 + (mi + 1) * 1500
        sel = [p for p in judged if lo <= p['i'] < hi]
        minutes.append({'min': mi, 'frames': len(sel), 'fresh': round(sum(p['fresh'] for p in sel) / len(sel), 3) if sel else None,
                        'foot_m': q([d for p in sel if p['fresh'] for d in p.get('feet', [])], 50)})
    return {'judged': len(judged),
            'K1_foot_m_median': q([d for p in fr for d in p['feet']], 50),
            'K2_fresh': round(sum(p['fresh'] for p in judged) / len(judged), 4),
            'K4_over3m': round(sum(1 for p in fr if np.median(p['feet']) > 3) / max(1, len(fr)), 4),
            'over5m': round(sum(1 for p in fr if np.median(p['feet']) > 5) / max(1, len(fr)), 4),
            'solve_ok': round(sum(p['ok'] for p in judged) / len(judged), 4),
            'raw_foot_m_median': q([d for p in raw for d in p['feet_raw']], 50),
            'raw_over3m': round(sum(1 for p in raw if np.median(p['feet_raw']) > 3) / max(1, len(raw)), 4),
            'line_px_median': q([p['line'] for p in judged if p['fresh'] and p.get('line') is not None], 50),
            'solve_ms_median': q([p['ms'] for p in judged], 50), 'solve_ms_p90': q([p['ms'] for p in judged], 90),
            'per_minute_620_1220': minutes}


# ---- 5판(문서 8.4–8.5절) ----
THRS = (0.1, 0.15, 0.2, 0.25, 0.3, 0.4)
Q_SCALES = (1, 2, 4, 8, 16, 32, 64, 128)
GT5 = ((1, 'labels3'), (3, 'labels5'), (4, 'labels3'))   # 학습 쪽 쿼터(2Q 안 씀)


def gt_solutions(q, labels, world):
    """정답 기준점 풀이(직전 값 시작, 실패면 격자). 캐시 cam-gt-q{q}.json(4판과 같은 방법, 3Q는 labels5로 새로)."""
    cache = D / (f'cam-gt-q{q}.json' if labels == 'labels3' else f'cam-gt5-q{q}.json')
    if cache.exists():
        return {int(k): np.array(v) for k, v in json.loads(cache.read_text(encoding='utf-8')).items()}
    rows = {r['i']: r for r in json.loads((D / f'{labels}-q{q}.json').read_text(encoding='utf-8'))['rows']}
    sol, prev = {}, None
    for i in sorted(rows):
        o = gt_obs(world, rows[i]['kp'])
        s = solve(*o, x0=prev) if prev is not None else None
        if s is None or s[2] > REP_MAX:
            s = solve(*o)
        if s and s[2] <= REP_MAX:
            sol[i], prev = s[0], s[0]
    cache.write_text(json.dumps({i: v.tolist() for i, v in sol.items()}), encoding='utf-8')
    return sol


def line_px(x, cam, T):
    """경기장 선 점을 풀이 카메라 x와 오프라인 변환(cam, T)으로 투영한 화면 안 차이 중앙값(px)"""
    from analysis.realtime_r2 import img_points, P
    po, oko = img_points(cam, T)
    pc, okc = proj(x, P)
    ins = oko & okc & (po[:, 0] >= 0) & (po[:, 0] < 1280) & (po[:, 1] >= 0) & (po[:, 1] < 720)
    return float(np.median(np.hypot(*(pc[ins] - po[ins]).T))) if ins.any() else None


def params5_cmd():
    from analysis.realtime_r2 import offline_map
    world = np.array(json.loads((D / 'labels-q4.json').read_text(encoding='utf-8'))['kp_world'])
    lab4 = {r['i']: r for r in json.loads((D / 'labels3-q4.json').read_text(encoding='utf-8'))['rows'] if r['split'] == 'val'}
    pk4 = {int(k): v for k, v in json.loads((D / 'peaks-q4-val-run5.json').read_text(encoding='utf-8')).items()}
    m = offline_map(4)
    oa = {int(k): v['cam'] for k, v in m['anchors'].items() if 'cam' in v}
    of = {int(k): v for k, v in m['frames'].items() if v.get('a') is not None and v['a'] in oa}
    # 1) 봉우리 문턱: '풀이 성공 + 선 거리 ≤ 10 px' 프레임 수 최대, 같으면 큰 값
    good, sols = {}, {}
    for thr in THRS:
        n, prev, sol = 0, None, {}
        for i in sorted(pk4):
            o = observations(world, pk4[i], 'para', thr)
            s = solve(*o, x0=prev[1]) if prev and i - prev[0] <= LOST else None
            if s is None or s[2] > REP_MAX:
                s = solve(*o)
            if s and s[2] <= REP_MAX:
                prev, sol[i] = (i, s[0]), s[0]
                fr = of.get(i)
                lp = line_px(s[0], oa[fr['a']], fr['T']) if fr else None
                n += lp is not None and lp <= 10
        good[thr], sols[thr] = n, sol
        print('thr', thr, 'good', n, 'solved', len(sol), flush=True)
    thr = max(THRS, key=lambda t: (good[t], t))
    rob = lambda a: 1.4826 * np.median(np.abs(a - np.median(a, axis=0)), axis=0)
    # 2) 과정 잡음 기본값: 1·3·4Q 정답 풀이, 6프레임 간격 2차 차분 → 0.2초
    acc, gts = [], {}
    for q, labels in GT5:
        sol = gts[q] = gt_solutions(q, labels, world)
        for i in sol:
            if i + 6 in sol and i + 12 in sol:
                a, b, c = sol[i], sol[i + 6], sol[i + 12]
                d = c - 2 * b + a
                d[0] = wrap(c[0] - b[0]) - wrap(b[0] - a[0])
                acc.append(d * (5 / 6) ** 2)
    qd = rob(np.array(acc)) ** 2
    # 3) 관측 잡음: 4Q 검증, 모델 풀이 − 정답 풀이
    meas = []
    for i, x in sols[thr].items():
        g = solve(*gt_obs(world, lab4[i]['kp']))
        if g and g[2] <= REP_MAX:
            d = x - g[0]
            d[0] = wrap(d[0])
            meas.append(d)
    rd = rob(np.array(meas)) ** 2
    # 4) 과정 잡음 배수: 1·3·4Q 정답 풀이를 5프레임마다 넣어 '성공했는데 버림' ≤ 1%인 가장 작은 배수
    rej = {}
    for sc in Q_SCALES:
        tot = bad = 0
        for q, labels in GT5:
            frames = sorted(r['i'] for r in json.loads((D / f'{labels}-q{q}.json').read_text(encoding='utf-8'))['rows'] if r['i'] % STEP == 0)
            kf, sol = Kalman(qd * sc, rd), gts[q]
            for i in frames:
                z = sol.get(i)
                _, fresh = kf.step(i, z)
                if z is not None:
                    tot += 1
                    bad += not fresh
        rej[sc] = round(bad / max(1, tot), 4)
        print('Q_scale', sc, 'rejected', rej[sc], 'of', tot, flush=True)
    scale = next((sc for sc in Q_SCALES if rej[sc] <= 0.01), None)
    res = {'peak': thr, 'peak_good_frames': good, 'method': 'para', 'accel_pairs': len(acc), 'Q_diag': qd.tolist(), 'meas_pairs': len(meas),
           'R_diag': rd.tolist(), 'Q_scale_rejected': rej, 'Q_scale': scale}
    (D / 'cam-params5.json').write_text(json.dumps(res, indent=1), encoding='utf-8')
    print(json.dumps(res))


def eval5_cmd(kind):
    """kind 'gt2'(2Q 정답 기준점, G) | 'eval5'(5판 모델, 판정) | 'ref1'(1판 모델, 참고)"""
    prm = json.loads((D / 'cam-params5.json').read_text(encoding='utf-8'))
    if prm.get('Q_scale') is None:
        raise SystemExit('Q_scale 없음: 8.4절 규칙으로 정하지 못했다. PM에게 넘긴다.')
    src = 'gt' if kind == 'gt2' else 'model'
    peaks = {'gt2': None, 'eval5': 'peaks-q2-eval-run5.json', 'ref1': 'peaks-q2-eval-run.json'}[kind]
    thr = prm['peak'] if kind == 'eval5' else PEAK
    per, of = run_q(2, src, 'labels5', peaks, prm, thr)
    res = {'source': src, 'kind': kind, 'peak': thr, 'Q_scale': prm['Q_scale'], **summary(per, of, minutes_3q=False)}
    if src == 'model':
        judged = [p for p in per if not p['sus'] and p['i'] in of and p['fresh'] and p.get('feet') and p.get('kp_px') is not None]
        bad = [p['kp_px'] for p in judged if np.median(p['feet']) > 3]
        good = [p['kp_px'] for p in judged if np.median(p['feet']) <= 3]
        res['kp_px_median'] = round(float(np.median([p['kp_px'] for p in per if p.get('kp_px') is not None])), 2)
        res['kp_px_median_over3m'] = round(float(np.median(bad)), 2) if bad else None
        res['kp_px_median_le3m'] = round(float(np.median(good)), 2) if good else None
    if kind != 'gt2':
        G = json.loads((D / 'cam-gt2-q2.json').read_text(encoding='utf-8'))['K2_fresh']
        res['K2_threshold'] = round(0.9 * G, 4)
    (D / f"cam-{kind}-q2.json").write_text(json.dumps({**res, 'per_frame': per}), encoding='utf-8')
    print(json.dumps(res, ensure_ascii=False))


if __name__ == '__main__':
    cmd = sys.argv[1]
    arg = lambda k, d: sys.argv[sys.argv.index(k) + 1] if k in sys.argv else d
    if cmd == 'peaks':
        peaks_cmd(int(arg('--q', 3)), arg('--split', 'eval'), arg('--labels', 'labels'), arg('--run', 'run'))
    elif cmd == 'params':
        params_cmd()
    elif cmd == 'params5':
        params5_cmd()
    elif cmd in ('gt2', 'eval5', 'ref1'):
        eval5_cmd(cmd)
    elif cmd in ('diag', 'eval'):
        src = 'gt' if cmd == 'diag' else 'model'
        per, of = run_q3(src)
        res = {'source': src, **summary(per, of)}
        if cmd == 'eval':   # 진단 4: 3 m 초과 프레임의 기준점 px 오차 vs 나머지
            judged = [p for p in per if not p['sus'] and p['i'] in of and p['fresh'] and p.get('feet') and p.get('kp_px') is not None]
            bad = [p['kp_px'] for p in judged if np.median(p['feet']) > 3]
            good = [p['kp_px'] for p in judged if np.median(p['feet']) <= 3]
            res['kp_px_median_over3m'] = round(float(np.median(bad)), 2) if bad else None
            res['kp_px_median_le3m'] = round(float(np.median(good)), 2) if good else None
        (D / f'cam-{cmd}-q3.json').write_text(json.dumps({**res, 'per_frame': per}), encoding='utf-8')
        print(json.dumps(res, ensure_ascii=False))
