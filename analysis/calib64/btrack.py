# #64 B(자동 추적 회전·줌 카메라, 위치 고정) 프레임별 보정. 세계 = A 보정 좌표·치수.
# 출발: 사람 수준 기준점으로 맞춘 프레임(analysis/calib64/bfit_lm.json, bfit_lm.py, B 980초). 거기서 앞·뒤로 이어 붙인다(원스FC q1track/q1map 방식).
# - 프레임 사이: 특징점 LK + RANSAC 호모그래피 → 회전·줌 분해로 예측.
# - 흰 선(잔디 안, 선수 상자 제외: 하프라인·서클·양 터치라인·양 골라인)으로 예측 근처만 다듬는다.
#   선 거리는 6 px에서 잘라 맞춘다. 중앙값 ≤3 px·예측보다 나음, 선 점 ≥150, 예측에서 옮긴 거리 ≤12 px일 때만 받는다(아니면 예측 그대로 = chain).
#   흰 선 전역 탐색은 쓰지 않는다: B 시험 6장 중 5장을 광고판·다른 선에 잘못 붙였다(2026-12-09).
# - 선으로 못 받은 프레임: 같은 경기 시각 A 선수(보드 v5 경기장 점)와 B 발(선수 상자 아래 가운데)을 경기장에서 짝지어 맞춘다(PL_*).
#   선 기준 프레임 8장 시험(흐트러진 출발점): B 발 위치 차이 중앙값 0.29–1.17 m, 1장 3.9 m(틀린 해) → 직전 확정에서 튀는 해 거부(PL_JUMP).
#   B 카메라는 A에 맞춘 것이라, 짝지어진 B 선수 위치는 A와 독립 측정이 아니다. 통합의 이득은 A에 없는 B 선수·공에서 나온다.
# - 편집 컷(sync23 구간 경계)·정합 실패: 이미 보정한 B 키프레임(50프레임마다)과 ORB 정합으로 다시 잇는다. 실패하면 '보정 없음', 5프레임마다 다시 시도.
# 프로젝트 폴더에서 Windows Python: btrack.py --out analysis/work/m64/btrack.json [--seed-frame 24500] [--start 0 --end 30645]
import sys, json, math, time, argparse
import numpy as np, cv2, av
sys.path.insert(0, '.')
from analysis.board_export import load_chunks
from analysis.calib64 import bline as S

B_VIDEO = 'video/261206_01/롤롤F.C VS 양천구 30대 상비군 1Q (26.12.26).mp4'
PERSONS = 'analysis/work/full/261206_01_B/q1/persons'
MIN_INL, MAX_SHIFT, MAX_MED, MIN_N, LIB_EVERY, RETRY, BLOCK, NEAR = 60, 12.0, 3.0, 150, 50, 5, 250, 6.0
LOST = 25   # 1초 넘게 못 받으면 전체 방향 탐색
PL_MIN, PL_MED, PL_JUMP = 6, 0.8, 40.0   # A 선수 기준 받기: B 발 6개 이상이 A 선수와 2 m 안에서 짝, 짝 거리 중앙값 0.8 m 이하
orb = cv2.ORB_create(1500)
bf = cv2.BFMatcher(cv2.NORM_HAMMING)


def mask_for(boxes):
    m = np.full((720, 1280), 255, np.uint8)
    for b in boxes:
        x0, y0, x1, y1 = [int(round(t)) for t in b]; w, h = x1 - x0, y1 - y0
        m[max(0, y0 - h // 4):y1 + 8, max(0, x0 - w // 2):x1 + w // 2] = 0
    for x0, y0, x1, y1 in S.OVERLAY:
        m[y0:y1, x0:x1] = 0
    return m


def lk_h(g0, g1, m0):
    """g1 → g0 호모그래피(현재 → 이전)."""

    p0 = cv2.goodFeaturesToTrack(g0, 800, 0.01, 10, mask=m0, blockSize=7)
    if p0 is None or len(p0) < 30:
        return None, 0
    p1, st, _ = cv2.calcOpticalFlowPyrLK(g0, g1, p0, None, winSize=(21, 21), maxLevel=4)
    pb, st2, _ = cv2.calcOpticalFlowPyrLK(g1, g0, p1, None, winSize=(21, 21), maxLevel=4)
    ok = (st[:, 0] == 1) & (st2[:, 0] == 1) & (np.linalg.norm(pb - p0, axis=2)[:, 0] < 0.8)
    a, b = p0[ok, 0], p1[ok, 0]
    if len(a) < 30:
        return None, int(len(a))
    H, inl = cv2.findHomography(b, a, cv2.RANSAC, 1.5, maxIters=3000)
    return (None, 0) if H is None else (H, int(inl.sum()))


def from_H(H_q_to_a, cam_a):
    """회전·줌 카메라: H = K_a R_a R_q^T K_q^-1. K_q 초점은 크기 비로 추정(q1track과 같음)."""
    T = np.array([[1, 0, 640.0], [0, 1, 360.0], [0, 0, 1.0]])
    M = np.diag([1 / cam_a['f'], 1 / cam_a['f'], 1.0]) @ (np.linalg.inv(T) @ H_q_to_a @ T)
    fq = np.linalg.norm(M[:, 2]) / (0.5 * (np.linalg.norm(M[:, 0]) + np.linalg.norm(M[:, 1])))
    U, _, Vt = np.linalg.svd(M @ np.diag([fq, fq, 1.0]))
    Rrel = U @ Vt
    if np.linalg.det(Rrel) < 0:
        Rrel = -Rrel
    Rq = (np.array(S.axes(cam_a['pan'], cam_a['tilt'], cam_a['roll'])).T @ Rrel).T
    d = Rq[2]; pan = math.atan2(d[1], d[0]); tilt = -math.asin(max(-1, min(1, d[2])))
    r = np.array([d[1], -d[0], 0.0]); r /= np.linalg.norm(r); u = np.cross(d, r)
    return {'C': cam_a['C'], 'pan': pan, 'tilt': tilt, 'roll': math.atan2(Rq[0] @ u, Rq[0] @ r), 'f': float(fq)}


def refine_local(c0, dt, nfev=40):
    from scipy.optimize import least_squares
    from scipy.ndimage import map_coordinates
    def res(x):
        c = {**c0, 'pan': x[0], 'tilt': x[1], 'roll': x[2], 'f': x[3]}
        q, ins = S.resid(c, dt); r = np.zeros(len(S.P))
        if ins.sum() < 60:
            return np.full(len(S.P), S.CAP)
        r[ins] = np.minimum(map_coordinates(dt, [q[ins, 1], q[ins, 0]], order=1), NEAR)   # 가까운 선만 끌어당긴다(광고판·다른 선 무시)
        return r
    r = least_squares(res, [c0['pan'], c0['tilt'], c0['roll'], c0['f']], loss='linear', max_nfev=nfev, diff_step=[1e-3] * 4)
    return {**c0, 'pan': float(r.x[0]), 'tilt': float(r.x[1]), 'roll': float(r.x[2]), 'f': float(r.x[3])}


def load_a_players(path='app/auto/261206_01/v5'):
    """A 프레임 번호 → 경기장 선수 점 (N,3). A 고정 카메라 결과(보드 v5)를 B 방향 맞춤의 기준점으로 쓴다."""
    import glob
    out = {}
    for fn in glob.glob(path + '/field-q1-*.json'):
        for fr in json.load(open(fn, encoding='utf-8'))['frames']:
            pts = [(o['X'], o['Y'], 0.0) for o in fr.get('o', []) if o.get('k') == 'p']
            if pts:
                out[fr['i']] = np.array(pts)
    return out


def back(cam, uv):
    """화면 점 → 경기장 바닥(z=0). 지평선 위 점은 nan."""
    xc, yc, zc = [np.array(v) for v in S.axes(cam['pan'], cam['tilt'], cam['roll'])]
    d = (uv[:, :1] - 640) / cam['f'] * xc + (uv[:, 1:] - 360) / cam['f'] * yc + zc
    C = np.asarray(cam['C']); t = -C[2] / d[:, 2]
    out = C[:2] + t[:, None] * d[:, :2]; out[t <= 0] = np.nan
    return out


def pair_m(cam, Pa, feet, tol):
    """B 발을 경기장으로 되돌려 A 선수와 짝(헝가리안, tol m 안). 돌려줌: (A 번호, 발 번호, 거리 m)."""
    from scipy.optimize import linear_sum_assignment
    if not len(Pa) or not len(feet):
        return np.zeros(0, int), np.zeros(0, int), np.zeros(0)
    P = back(cam, feet); D = np.linalg.norm(Pa[:, None, :2] - P[None], axis=2); D = np.where(np.isfinite(D), D, 1e6)
    r, c = linear_sum_assignment(D); k = D[r, c] < tol
    return r[k], c[k], D[r[k], c[k]]


def player_score(cam, Pa, feet, tol=2.0):
    r, c, d = pair_m(cam, Pa, feet, tol); return len(r), float(np.median(d)) if len(d) else 99.0


def grid_players(c0, Pa, feet, dt, span=0.5):
    """이어 붙인 예측 주변을 넓게 훑어 A 선수와 2 m 안에서 짝이 되는 B 발이 가장 많은 방향. 동률이면 짝 거리 중앙값·선 점수."""
    best = (-1, 99.0, c0)
    for dp in np.arange(-span, span + 1e-6, 0.01):
        for dtl in np.arange(-0.06, 0.061, 0.01):
            for fs in (0.8, 0.9, 1.0, 1.12, 1.25):
                c = {**c0, 'pan': c0['pan'] + dp, 'tilt': c0['tilt'] + dtl, 'f': c0['f'] * fs}
                k, m = player_score(c, Pa, feet)
                key = (k, -m)
                if key > (best[0], -best[1]):
                    best = (k, m, c)
    return best


def fit_players(c0, Pa, feet, tol=2.5):
    """A 선수와 짝지은 B 발(출발 카메라에서 tol m 안)의 경기장 거리를 줄이도록 pan·tilt·roll·f를 맞춘다(soft_l1, 0.7 m).
    흰 선은 넣지 않는다: 골문 쪽 화면엔 모델에 없는 벌칙 구역 선만 보여 선 항이 엉뚱한 선을 끈다(2026-12-09 시험)."""
    from scipy.optimize import least_squares
    r, c, _ = pair_m(c0, Pa, feet, tol); A, F = Pa[r, :2], feet[c]
    if len(A) < 5:
        return c0, len(A)
    def res(x):
        cc = {**c0, 'pan': x[0], 'tilt': x[1], 'roll': x[2], 'f': x[3]}
        return np.nan_to_num(back(cc, F) - A, nan=50.0).ravel()
    o = least_squares(res, [c0['pan'], c0['tilt'], c0['roll'], c0['f']], loss='soft_l1', f_scale=0.7, max_nfev=60,
                      x_scale=[.01, .01, .01, 50])
    return {**c0, 'pan': float(o.x[0]), 'tilt': float(o.x[1]), 'roll': float(o.x[2]), 'f': float(o.x[3])}, len(A)


def shift_px(c1, c2):
    q1, i1 = S.resid(c1, None); q2, i2 = S.resid(c2, None); ok = i1 & i2
    return float(np.median(np.linalg.norm(q1[ok] - q2[ok], axis=1))) if ok.sum() >= 20 else 999.0


class Frames:
    """B 프레임(회색·흰 선 마스크)을 앞으로 또는 뒤로(BLOCK씩 앞으로 읽어 거꾸로) 내준다. 원본은 읽기만."""
    def __init__(self, boxes):
        self.c = av.open(B_VIDEO); self.v = self.c.streams.video[0]; self.tb = float(self.v.time_base); self.boxes = boxes

    def _decode(self, a, b):
        self.c.seek(int(max(0, a / 25 - 2) / self.tb), stream=self.v, backward=True)
        for fr in self.c.decode(self.v):
            i = round(fr.pts * self.tb * 25)
            if i < a:
                continue
            if i >= b:
                return
            img = fr.to_ndarray(format='bgr24')
            yield i, cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), S.white_dt(img, self.boxes.get(i, []))[1]

    def forward(self, a, b):
        yield from self._decode(a, b)

    def backward(self, a, b):   # b-1, b-2, ..., a
        hi = b
        while hi > a:
            lo = max(a, hi - BLOCK)
            yield from reversed(list(self._decode(lo, hi)))
            hi = lo


def dt_of(m):
    return np.minimum(cv2.distanceTransform((~m).astype(np.uint8), cv2.DIST_L2, 3), S.CAP)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--start', type=int, default=0); ap.add_argument('--end', type=int, default=30645)
    ap.add_argument('--seed', default='analysis/calib64/bfit_lm.json'); ap.add_argument('--seed-frame', type=int, default=24500)
    ap.add_argument('--out', required=True); a = ap.parse_args()
    sd = json.load(open(a.seed)); C = [float(v) for v in sd['C']]
    seed_cam = {**sd['cams']['%04d' % (a.seed_frame // 25)], 'C': C}
    boxes = {f['index']: [c['bbox_px'] for c in f['modes']['full']['candidates'] if c['raw_class'] == 'person' and c['score'] >= .3] for f in load_chunks(PERSONS)}
    segs = json.load(open('app/auto/sync23-261206_01.json', encoding='utf-8'))['quarter']['videos'][1]['segments']
    cuts = {round(s['src_start'] * 25) for s in segs[1:]}   # 컷 = 프레임 i-1과 i 사이
    F = Frames(boxes)
    AP = load_a_players()

    def a_players(i):   # B 프레임 i와 같은 경기 시각의 A 선수(경기장 점)
        bt = i / 25; sg = [x for x in segs if x['src_start'] <= bt < x['src_end']]
        return AP.get(round((bt + sg[0]['offset']) * 25), np.zeros((0, 3))) if sg else np.zeros((0, 3))

    def feet_of(i):
        return np.array([[(b[0] + b[2]) / 2, b[3]] for b in boxes.get(i, [])]).reshape(-1, 2)
    out, library, stats, t0 = {}, [], {'seed': 0, 'line': 0, 'chain': 0, 'reloc': 0, 'none': 0}, time.time()

    def add_lib(i, g, cam):
        kp, des = orb.detectAndCompute(g, mask_for(boxes.get(i, [])))
        if des is not None and len(kp) > 100:
            library.append((i, np.float32([k.pt for k in kp]), des, cam))

    def relocalize(i, g):
        kp, des = orb.detectAndCompute(g, mask_for(boxes.get(i, [])))
        if des is None or len(kp) < 100:
            return None, 0
        q = np.float32([k.pt for k in kp]); best = (0, None, None)
        for li, lp, ld, lcam in library:
            ms = bf.knnMatch(des, ld, k=2)
            good = [m for m, n in (x for x in ms if len(x) == 2) if m.distance < 0.75 * n.distance]
            if len(good) < 40:
                continue
            H, inl = cv2.findHomography(q[[m.queryIdx for m in good]], lp[[m.trainIdx for m in good]], cv2.RANSAC, 3.0, maxIters=3000)
            if H is not None and inl.sum() > best[0]:
                best = (int(inl.sum()), H, lcam)
        return (from_H(best[1], best[2]), best[0]) if best[0] >= MIN_INL else (None, best[0])

    def run(seq, first_cam):
        prev = None; cam = first_cam; last_try = -10 ** 9; prev_i = None; last_ok = -10 ** 9
        for i, g, m in seq:
            dt = dt_of(m); how = None
            if prev_i is None:
                how = 'seed'
            elif cam is not None and not (abs(i - prev_i) == 1 and max(i, prev_i) in cuts):
                H, inl = lk_h(prev, g, mask_for(boxes.get(prev_i, [])))
                if H is not None and inl >= MIN_INL:
                    cam = from_H(H, cam); how = 'chain'
            if how is None and abs(i - last_try) >= RETRY or how is None and cam is not None:
                last_try = i
                c2, inl = relocalize(i, g)
                if c2 is not None:
                    cam, how = c2, 'reloc'
            if how is None:
                cam = None; how = 'none'
            sc, pl = (S.CAP, 0), (0, 99.0)
            if cam is not None and how != 'seed':
                ref = refine_local(cam, dt); sc = S.score(ref, dt)
                sp = S.score(cam, dt)
                if sc[0] <= MAX_MED and sc[1] >= MIN_N and sc[0] <= sp[0] and shift_px(cam, ref) <= MAX_SHIFT:
                    cam = ref; how = 'line'
                else:
                    sc = sp
                    Pa, feet = a_players(i), feet_of(i)
                    c2, _ = fit_players(cam, Pa, feet); pl = player_score(c2, Pa, feet)
                    if not (pl[0] >= PL_MIN and pl[1] <= PL_MED):
                        lost = abs(i - last_ok) > LOST and abs(i - last_ok) % 5 == 0   # 오래 못 받았으면 5프레임마다 B가 보는 방향 전체를 훑는다
                        base = {**cam, 'pan': -1.55, 'tilt': 0.19} if lost else cam
                        _, _, cg = grid_players(base, Pa, feet, dt, span=1.5 if lost else 0.15 if abs(i - last_ok) <= 5 else 0.5)
                        c2, _ = fit_players(cg, Pa, feet); pl = player_score(c2, Pa, feet)
                    # 시험에서 흐트러진 출발점이 2 m 안 짝 7개로 틀린 해(선 기준과 3.9 m)에 붙은 적이 있다 → 직전 확정 5프레임 안이면 예측에서 크게 튀는 해는 받지 않는다
                    jump = shift_px(cam, c2) if abs(i - last_ok) <= 5 else 0.0
                    if pl[0] >= PL_MIN and pl[1] <= PL_MED and jump <= PL_JUMP:
                        cam = c2; how = 'players'; sc = S.score(cam, dt)
            elif cam is not None:
                sc = S.score(cam, dt)
            if how in ('seed', 'line', 'players'):
                last_ok = i
            stats[how] = stats.get(how, 0) + 1
            out[i] = None if cam is None else {'pan': round(cam['pan'], 6), 'tilt': round(cam['tilt'], 6), 'roll': round(cam['roll'], 6), 'f': round(cam['f'], 2),
                                                'how': how, 'med': round(sc[0], 2), 'n': sc[1], 'pairs': pl[0], 'pair_m': round(pl[1], 2)}
            if cam is not None and how in ('seed', 'line', 'players') and i % LIB_EVERY == 0:
                add_lib(i, g, cam)
            prev, prev_i = g, i
            if i % 500 == 0:
                print(i, round(i / 25, 1), stats, 'lib', len(library), round(time.time() - t0), 's', flush=True)

    run(F.forward(a.seed_frame, a.end), seed_cam)
    run(F.backward(a.start, a.seed_frame + 1), seed_cam)   # 뒤로도 출발 프레임에서 시작
    json.dump({'C': C, 'seed_frame': a.seed_frame, 'start': a.start, 'end': a.end,
               'rule': {'LOST': LOST, 'PL_MIN': PL_MIN, 'PL_MED': PL_MED, 'PL_JUMP': PL_JUMP, 'MIN_INL': MIN_INL, 'MAX_SHIFT': MAX_SHIFT, 'MAX_MED': MAX_MED, 'MIN_N': MIN_N, 'LIB_EVERY': LIB_EVERY, 'RETRY': RETRY},
               'stats': stats, 'frames': {str(k): v for k, v in sorted(out.items())}}, open(a.out, 'w'))
    print('done', stats, round(time.time() - t0), 's')


if __name__ == '__main__':
    main()
