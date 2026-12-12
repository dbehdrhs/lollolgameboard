# #65 A+B 추적 단위 통합: B 검출을 추적으로 잇고, A 추적과 일정 시간 함께 움직인 B 추적을 같은 선수로 묶는다 → app/auto/261206_01/v5t/
# #64(프레임마다 따로 짝)는 중복·튐으로 막혔다: A 카메라가 낮아 먼 쪽 깊이가 5–12 m 틀리고, 한 시선 위 다른 선수와 우연히 짝이 되고, 짝이 생기거나 풀릴 때 점이 건너뛴다.
# - B 추적: B 영상에서 이웃 프레임 상자 겹침(IoU)으로 잇는다. 편집 구간이 바뀌면 끊는다.
# - 묶기: 프레임마다 (A key, B 추적)이 '맞음'(경기장 R_M m 안 또는 A 영상에서 키의 G배 안)인지 적고, 앞뒤 WIN프레임 창에서
#   함께 보인 프레임이 MIN_BOTH개 이상이고 그중 OK_FRAC 이상 맞으면 그 프레임에서 묶을 수 있다. 프레임마다 묶을 수 있는 쌍끼리 헝가리안.
# - 위치: 묶인 프레임은 B 위치. 같은 key의 묶이지 않은 프레임은 A 위치 + 가까운 묶인 프레임의 (B − A) 차이를 이어 쓴다(틈 ≤ FILL은 직선, 끝은 RAMP프레임에 걸쳐 0으로).
# - B만 점: 그 프레임에 묶이지 않은 B 추적. #64 규칙(선 확정 또는 짝 범위 안)에 더해 B만 프레임이 B_MIN_RUN개 이상인 추적만.
#   v5t2(2026-12-09 판정 뒤): A 카메라 화면 밖이고 A 점에서 B_FAR m 넘게 떨어진 점만 넣는다. 정답 30순간에서 A 화면 안 B만 점 10개는
#   모두 A 영상에서 A 점과 키의 0.5–1.3배 거리였고(먼 쪽 깊이 오차로 같은 선수와 가를 수 없음), 그 순간들의 점 수가 사람이 센 수를 넘었다.
#   A가 볼 수 있는 곳의 선수 유무는 A를 믿고, B는 A가 못 보는 곳의 선수와 묶인 선수의 위치·공을 더한다.
# 경기별 경로는 analysis/calib65/matches.json. 프로젝트 폴더에서 Windows Python: python -m analysis.calib65.tintegrate [--match ID] [--out 폴더] [--shift N(우연 표본)]
import sys, os, json, glob, argparse, bisect
import numpy as np
from scipy.optimize import linear_sum_assignment
sys.path.insert(0, '.')
from analysis.calib64 import btrack as T
from analysis.calib64 import integrate as I64
from analysis import field_ptz as F

R_M, G, WIN, MIN_BOTH, OK_FRAC = 2.5, 0.5, 50, 25, 0.8
IOU_MIN, MISS_MAX = 0.3, 5
FILL, RAMP = 25, 13
EXCL = 0.5
B_FAR = 5.0   # v5t(판정한 판)는 3.0에 A 화면 안 점도 넣었다: --b-far 3 --in-view
BALL_NEAR, BALL_AGREE, BALL_GAP, BALL_SPEED = 2, 5.0, 10, 40.0   # BALL_GAP·BALL_SPEED = 앱 field_view.mjs MOTION.ballGap·ballMaxSpeed
OK = I64.OK + ('bridge',)   # bridge = 닫힌 구간 확정(bbridge.py, v5t3). 옛 btrack.json에는 없다
EDGE_PX = 40   # A 화면 가장자리: 발 자리가 왼·오른·아래 끝에서 이 px 안이면 상자가 잘려 위치를 믿기 어렵다(v5t3 --near-out)


def iou(a, b):
    """상자 묶음 a(n,4)·b(m,4)의 겹침 비율(n,m)."""
    x0 = np.maximum(a[:, None, 0], b[None, :, 0]); y0 = np.maximum(a[:, None, 1], b[None, :, 1])
    x1 = np.minimum(a[:, None, 2], b[None, :, 2]); y1 = np.minimum(a[:, None, 3], b[None, :, 3])
    inter = np.clip(x1 - x0, 0, None) * np.clip(y1 - y0, 0, None)
    area = lambda r: (r[:, 2] - r[:, 0]) * (r[:, 3] - r[:, 1])
    return inter / (area(a)[:, None] + area(b)[None] - inter + 1e-9)


def track_b(dets, cuts):
    """B 프레임 j → 상자 목록을 추적 번호 목록으로. cuts = 추적을 끊는 프레임 번호(편집 구간 시작)."""
    out, live, nxt = {}, {}, 0   # live: 추적 번호 → (마지막 상자, 마지막 프레임)
    cuts = set(cuts)
    for j in sorted(dets):
        if j in cuts: live = {}
        live = {t: v for t, v in live.items() if j - v[1] <= MISS_MAX}
        boxes = np.array(dets[j], float).reshape(-1, 4); ids = [None] * len(boxes)
        if len(boxes) and live:
            tids = list(live); M = iou(np.array([live[t][0] for t in tids]), boxes)
            r, c = linear_sum_assignment(-M)
            for a, b in zip(r, c):
                if M[a, b] >= IOU_MIN: ids[b] = tids[a]
        for k in range(len(boxes)):
            if ids[k] is None: ids[k] = nxt; nxt += 1
            live[ids[k]] = (boxes[k], j)
        out[j] = ids
    return out


def view_b(cam, n=4, far=150.0):
    """B 화면 테두리(변마다 n칸)를 바닥에 되돌린 다각형. 지평선 위나 far m 밖은 카메라에서 그 방향 far m 지점. A의 v와 같은 순서(아래 → 오른쪽 → 위 → 왼쪽)."""
    W, H = F.W, F.H
    uv = np.array([(W * k / n, H) for k in range(n + 1)] + [(W, H - H * k / n) for k in range(1, n + 1)]
                  + [(W - W * k / n, 0) for k in range(1, n + 1)] + [(0, H * k / n) for k in range(1, n)], float)
    xc, yc, zc = [np.array(v) for v in T.S.axes(cam['pan'], cam['tilt'], cam['roll'])]
    d = (uv[:, :1] - W / 2) / cam['f'] * xc + (uv[:, 1:] - H / 2) / cam['f'] * yc + zc
    C = np.asarray(cam['C']); g = T.back(cam, uv); out = []
    for k in range(len(uv)):
        if not np.isfinite(g[k]).all() or np.hypot(*(g[k] - C[:2])) > far: g[k] = C[:2] + d[k, :2] / (np.hypot(*d[k, :2]) or 1e-9) * far
        out.append([round(float(g[k, 0]), 1), round(float(g[k, 1]), 1)])
    return out


def eligible(hist, i, WIN=WIN, MIN_BOTH=MIN_BOTH, OK_FRAC=OK_FRAC):
    """(프레임 목록, 맞음 목록)에서 앞뒤 WIN프레임 창 안의 함께 보인 수·맞은 수로 묶을 수 있는지."""
    fr, ok = hist
    lo, hi = bisect.bisect_left(fr, i - WIN), bisect.bisect_right(fr, i + WIN)
    n = hi - lo
    return n >= MIN_BOTH and (ok[hi] - ok[lo]) >= OK_FRAC * n


def offsets(frames, linked):
    """한 key의 프레임 목록과 묶인 프레임의 (B − A) 차이 → 묶이지 않은 프레임에 쓸 차이. 틈 ≤ FILL은 직선, 끝은 RAMP에 걸쳐 0으로."""
    out = {}
    ls = sorted(linked)
    if not ls: return out
    for i in frames:
        if i in linked: continue
        k = bisect.bisect_left(ls, i)
        prev, nxt = (ls[k - 1] if k else None), (ls[k] if k < len(ls) else None)
        if prev is not None and nxt is not None and nxt - prev <= FILL:
            w = (i - prev) / (nxt - prev); out[i] = linked[prev] * (1 - w) + linked[nxt] * w
        else:
            d, src = min(((i - prev, prev) if prev is not None else (1e9, None)), ((nxt - i, nxt) if nxt is not None else (1e9, None)))
            if d < RAMP: out[i] = linked[src] * (1 - d / RAMP)
    return out


def merge_ball(A, B):
    """A·B 공 표본({프레임: (X, Y)})을 한 궤적으로. 돌려줌: {프레임: (X, Y, 출처)} (출처 A = A 그대로, Ao = A + 이어 쓴 차이, B).
    - 같은 때(BALL_NEAR프레임 안)의 A·B 표본이 BALL_AGREE m 안이면 같은 공이다. B 표본을 쓰고 A 표본은 뺀다. 그 차이(B − A)를 가까운 A 표본에 이어 쓴다
      (두 카메라 보정 차이를 그대로 두면 한 프레임 간격에서 초속 40 m 넘는 이동으로 잡혀 앱이 공을 끊는다).
    - 같은 때인데 BALL_AGREE m 넘게 다르면 둘 중 하나는 다른 물체다. 그 쌍을 뺀 이웃 표본(BALL_GAP프레임 안)과 초속 BALL_SPEED m 안으로 이어지는 쪽을 쓰고, 가릴 수 없으면 둘 다 뺀다."""
    fa, fb = sorted(A), sorted(B)
    pair, drop_a, drop_b = {}, set(), set()   # pair: A 프레임 → 차이
    for i in fa:
        k = bisect.bisect_left(fb, i - BALL_NEAR)
        near = [j for j in fb[k:k + 2 * BALL_NEAR + 1] if abs(j - i) <= BALL_NEAR]
        if not near: continue
        j = min(near, key=lambda j: abs(j - i)); d = np.array(B[j]) - np.array(A[i])
        if np.hypot(*d) <= BALL_AGREE:
            pair[i] = d; drop_a.add(i)
        else:
            def fits(p, f, skip):
                for g, q in [(g, A[g]) for g in fa if g not in skip and 0 < abs(g - f) <= BALL_GAP] + [(g, B[g]) for g in fb if g not in skip and 0 < abs(g - f) <= BALL_GAP]:
                    if np.hypot(p[0] - q[0], p[1] - q[1]) / (abs(g - f) / 25) <= BALL_SPEED: return True
                return False
            oka, okb = fits(A[i], i, {i, j}), fits(B[j], j, {i, j})
            if oka and not okb: drop_b.add(j)
            elif okb and not oka: drop_a.add(i)
            else: drop_a.add(i); drop_b.add(j)
    off = offsets([i for i in fa if i not in drop_a], pair)
    out = {j: (B[j][0], B[j][1], 'B') for j in fb if j not in drop_b}
    for i in fa:
        if i in drop_a or i in out: continue
        d = off.get(i)
        out[i] = (A[i][0] + d[0], A[i][1] + d[1], 'Ao') if d is not None else (A[i][0], A[i][1], 'A')
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--match', default='261206_01'); ap.add_argument('--out'); ap.add_argument('--shift', type=int, default=0); ap.add_argument('--smooth', type=int, default=6)
    ap.add_argument('--b-far', type=float, default=B_FAR); ap.add_argument('--in-view', action='store_true', help='A 화면 안 B만 점도 넣는다(v5t)')
    ap.add_argument('--win', type=int, default=WIN); ap.add_argument('--min-both', type=int, default=MIN_BOTH); ap.add_argument('--ok-frac', type=float, default=OK_FRAC); ap.add_argument('--g', type=float, default=G); ap.add_argument('--excl', type=float, default=EXCL); ap.add_argument('--no-ball', action='store_true')
    ap.add_argument('--stats'); ap.add_argument('--btrack', help='B 카메라 자료(기본 matches.json의 btrack)')
    ap.add_argument('--weak-out', action='store_true', help='v5t3: A 화면 밖 B만 점은 B 카메라가 선 확정이 아니고 묶인 선수 범위 밖이어도 넣는다')
    ap.add_argument('--near-out', type=float, default=0, help='v5t3: A 화면 밖 B만 점이 A 점 b-far m 안이어도, 그 A 점들이 모두 이 m보다 멀고 화면 가장자리 점이 아니면 넣는다')
    return run(ap.parse_args(argv))


def run(a):
    cfg = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'matches.json'), encoding='utf-8'))[a.match]
    a.out = a.out or cfg['out']; a.stats = a.stats or os.path.join(cfg['work'], 'tintegrate-stats.json')
    V5 = cfg['v5']; I64.B_DIR = cfg['b_dir']
    bt = json.load(open(a.btrack or cfg['btrack'])); C = bt['C']; cams = bt['frames']
    cam_a = json.load(open(cfg['cam_a'], encoding='utf-8'))['cam']
    segs = json.load(open(cfg['sync'], encoding='utf-8'))['quarter']['videos'][1]['segments']
    persons = {j: [b for b, s in v if s >= .3] for j, v in I64.b_dets('persons', 'person').items()}
    balls = I64.b_dets('ball', 'sports_ball') if os.path.isdir(os.path.join(I64.B_DIR, 'ball')) else {}
    tids = track_b(persons, [round(s['src_start'] * 25) for s in segs])
    files = sorted(glob.glob(V5 + '/field-q1-*.json'))
    docs = [(fn, json.load(open(fn, encoding='utf-8'))) for fn in files]
    later = {fr['i']: [o for o in fr['o'] if o['k'] == 'p'] for _, d in docs for fr in d['frames']} if a.shift else {}
    st = {'frames': 0, 'b_ok': 0, 'b_uncertain': 0, 'b_none': 0, 'A': 0, 'AB': 0, 'A_off': 0, 'B': 0, 'ball_A': 0, 'ball_B': 0, 'b_twin': 0, 'b_near_a': 0, 'b_in_view': 0, 'b_tracks': len({t for v in tids.values() for t in v})}
    loss = st['loss'] = {}   # 2026-12-12 원인 측정(#65): B가 본 점이 어느 단계에서 빠지는지. 출력 자료는 바꾸지 않는다
    def cnt(k, n=1): loss[k] = loss.get(k, 0) + int(n)
    # 1) 프레임마다 맞음 기록
    per, hist, ballB = {}, {}, {}
    for _, doc in docs:
        hw, L = doc['dims_assumed']['width'] / 2, doc['dims_assumed']['length']
        for fr in doc['frames']:
            st['frames'] += 1
            i = fr['i']; j = I64.b_frame(i, segs); cam = cams.get(str(j)) if j is not None else None
            Ao = [o for o in fr['o'] if o['k'] == 'p']; rest = [o for o in fr['o'] if o['k'] != 'p']
            if a.shift: Ao = [dict(o) for o in later.get(i + a.shift) or later.get(i - a.shift) or []]
            for o in Ao: o['via'] = 'A'
            fr['o'] = Ao + rest
            if j is None or cam is None or cam['how'] not in OK:
                fr['b'] = 'none' if j is None else '불확실'; st['b_none' if j is None else 'b_uncertain'] += 1
                if cam is not None: fr['vb'] = view_b({**cam, 'C': C}); fr['vbu'] = 1   # 미확정(이어 붙인 방향): 시야 표시만 '대략'으로, 점 위치에는 쓰지 않는다
                if j is not None:
                    cnt('p_nocam', len(persons.get(j, []))); cnt('ball_nocam', any(s >= I64.BALL_MIN for _, s in balls.get(j, [])))
                    cnt('ball_nocam_no_a', any(s >= I64.BALL_MIN for _, s in balls.get(j, [])) and not any(o['k'] == 'b' for o in rest))
                continue
            st['b_ok'] += 1; fr['b'] = cam['how']; cam = {**cam, 'C': C}
            fr['vb'] = view_b(cam)   # B 카메라가 지금 보는 바닥 범위(미니맵 시야 표시)
            bx = persons.get(j, []); tj = tids.get(j, [])
            P = T.back(cam, np.array([[(b[0] + b[2]) / 2, b[3]] for b in bx]).reshape(-1, 2))
            inside = np.isfinite(P).all(1) & (P[:, 0] > -I64.PITCH_PAD) & (P[:, 0] < L + I64.PITCH_PAD) & (np.abs(P[:, 1]) < hw + I64.PITCH_PAD)
            cnt('p_cam', len(bx)); cnt('p_off_pitch', (~inside).sum())
            P = P[inside]; tj = [t for t, k in zip(tj, inside) if k]
            Pa = np.array([[o['X'], o['Y']] for o in Ao]).reshape(-1, 2)
            cost = np.zeros((len(Pa), len(P)))
            if len(Pa) and len(P):
                cost = np.minimum(np.linalg.norm(Pa[:, None] - P[None], axis=2) / R_M, I64.px_ratio(cam_a, Pa, P) / a.g)
                for ra, cb in zip(*np.nonzero(cost < 3)):   # 3배 밖은 창에서 '안 맞음'으로도 세지 않는다(서로 무관한 쌍)
                    h = hist.setdefault((str(Ao[ra]['key']), tj[cb]), ([], []))
                    h[0].append(i); h[1].append(cost[ra, cb] < 1)
            per[i] = (fr, Ao, rest, P, tj, cost, cam, hw, L, j)
            bb = [(b, s) for b, s in balls.get(j, []) if s >= I64.BALL_MIN]
            cnt('ball_cam', bool(bb))
            if bb:
                Q = T.back(cam, np.array([[(b[0] + b[2]) / 2, (b[1] + b[3]) / 2] for b, _ in bb]))
                ok = [k for k in range(len(bb)) if np.isfinite(Q[k]).all() and -I64.PITCH_PAD < Q[k, 0] < L + I64.PITCH_PAD and abs(Q[k, 1]) < hw + I64.PITCH_PAD]
                if ok:
                    k = max(ok, key=lambda k: bb[k][1]); ballB[i] = (float(Q[k, 0]), float(Q[k, 1]))
    hist = {k: (fr, np.concatenate([[0], np.cumsum(ok)])) for k, (fr, ok) in hist.items()}
    # 2) 프레임마다 묶기
    link = {}   # key → {프레임: B − A}
    cand = {}   # 프레임 → 묶이지 않은 B 점 [(번호, 추적)]
    for i, (fr, Ao, rest, P, tj, cost, cam, hw, L, j) in per.items():
        used_b = set()
        if len(Ao) and len(P):
            E = np.full(cost.shape, 1e6)
            for ra, cb in zip(*np.nonzero(cost < 3)):
                if eligible(hist[(str(Ao[ra]['key']), tj[cb])], i, a.win, a.min_both, a.ok_frac): E[ra, cb] = cost[ra, cb]
            r, c = linear_sum_assignment(E)
            for ra, cb in zip(r, c):
                if E[ra, cb] < 1e6:
                    o = Ao[ra]; o['aX'], o['aY'] = o['X'], o['Y']; o['X'], o['Y'] = round(float(P[cb, 0]), 2), round(float(P[cb, 1]), 2)
                    o['via'] = 'AB'; o['bt'] = tj[cb]; used_b.add(cb)
                    link.setdefault(str(o['key']), {})[i] = np.array([o['X'] - o['aX'], o['Y'] - o['aY']])
                    if np.hypot(o['X'] - o['aX'], o['Y'] - o['aY']) >= R_M: o['pm'] = 'px'   # 경기장 거리로는 짝이 안 되던 쌍(지표용)
        # 어떤 A key와 묶을 수 있는데 그 key가 다른 B 점과 묶였으면 같은 선수를 B가 두 번 잡은 것이다(B만 점으로 넣지 않는다)
        twin = {cb for cb in range(len(P)) if cb not in used_b and len(Ao) and (E[:, cb] < 1e6).any()} if len(Ao) and len(P) else set()
        st['b_twin'] += len(twin); cnt('p_linked', len(used_b))
        cand[i] = [cb for cb in range(len(P)) if cb not in used_b and cb not in twin]
    # 2b) 묶인 프레임의 위치 = A 위치 + 앞뒤 SMOOTH프레임 차이의 중앙값. B 카메라가 프레임마다 흔들려 B 위치를 그대로 쓰면 점이 튄다
    if a.smooth:
        for k, d in link.items():
            fs = sorted(d); arr = np.array([d[f] for f in fs])
            for n, f in enumerate(fs):
                lo, hi = bisect.bisect_left(fs, f - a.smooth), bisect.bisect_right(fs, f + a.smooth)
                d[f] = np.median(arr[lo:hi], axis=0)
        for i, (fr, Ao, *_) in per.items():
            for o in Ao:
                if o['via'] == 'AB':
                    d = link[str(o['key'])][i]; o['X'], o['Y'] = round(float(o['aX'] + d[0]), 2), round(float(o['aY'] + d[1]), 2)
    # 3) 묶이지 않은 프레임의 A 점에 차이 이어 쓰기
    key_frames = {}
    for _, doc in docs:
        for fr in doc['frames']:
            for o in fr['o']:
                if o['k'] == 'p' and str(o['key']) in link: key_frames.setdefault(str(o['key']), []).append(fr['i'])
    off = {k: offsets(v, link[k]) for k, v in key_frames.items()}
    for _, doc in docs:
        for fr in doc['frames']:
            for o in fr['o']:
                if o['k'] == 'p' and o['via'] == 'A':
                    d = off.get(str(o['key']), {}).get(fr['i'])
                    if d is not None:
                        o['aX'], o['aY'] = o['X'], o['Y']; o['X'], o['Y'] = round(float(o['X'] + d[0]), 2), round(float(o['Y'] + d[1]), 2); o['off'] = 1
    # 4) B만 점
    def a_edge(pa):
        q = F.project(cam_a, (float(pa[0]), float(pa[1]), 0.0))
        return not q or q[0] < EDGE_PX or q[0] > F.W - EDGE_PX or q[1] > F.H - EDGE_PX
    v3 = bool(a.weak_out or a.near_out or any(c.get('how') == 'bridge' for c in cams.values()))
    runs, addB = {}, {}
    for i, (fr, Ao, rest, P, tj, cost, cam, hw, L, j) in per.items():
        Pa = np.array([[o.get('aX', o['X']), o.get('aY', o['Y'])] for o in Ao]).reshape(-1, 2)
        Pn = np.array([[o['X'], o['Y']] for o in Ao]).reshape(-1, 2)
        strong = cam['how'] in ('seed', 'line')
        Pm = np.array([[o['X'], o['Y']] for o in Ao if o['via'] == 'AB']).reshape(-1, 2)
        lo, hi = (Pm.min(0) - I64.HULL_PAD, Pm.max(0) + I64.HULL_PAD) if not strong and cam.get('pairs', 0) >= I64.STRONG_PAIRS and len(Pm) else (None, None)
        for cb in cand[i]:
            p = P[cb]
            q = F.project(cam_a, (float(p[0]), float(p[1]), 0.0))
            seen = bool(q and 0 <= q[0] <= F.W and 0 <= q[1] <= F.H); v = 'in' if seen else 'out'   # A 화면 안·밖
            why = ''
            if len(Pa):
                da = np.minimum(np.linalg.norm(Pa - p, axis=1), np.linalg.norm(Pn - p, axis=1))
                if da.min() <= a.b_far:
                    # v5t3: A 화면 밖이고, b-far m 안 A 점이 모두 near-out m보다 멀고 가장자리 점이 아니면 다른 선수로 본다
                    if not (a.near_out and not seen and da.min() > a.near_out and not any(a_edge(Pa[k]) for k in np.nonzero(da <= a.b_far)[0])): cnt(v + '_close'); continue
                    why += 'n'
            if not a.in_view and seen: st['b_in_view'] += 1; cnt('in_rule'); continue
            # A 영상에서 A 점과 키의 excl배 안이면 같은 선수일 수 있다. 확실히 묶이지 않았어도 넣지 않는다(불확실하면 빼는 쪽)
            if a.excl > 0 and len(Pa) and np.min(I64.px_ratio(cam_a, Pa, p[None])) < a.excl: st['b_near_a'] += 1; cnt(v + '_near_a'); continue
            if not strong and (lo is None or not ((p >= lo).all() and (p <= hi).all())):
                if not (a.weak_out and not seen): cnt(v + '_weak_cam'); continue
                why += 'w'
            addB.setdefault(i, []).append((p, tj[cb], v, why)); runs[tj[cb]] = runs.get(tj[cb], 0) + 1
    for i, (fr, Ao, rest, P, tj, cost, cam, hw, L, j) in per.items():
        for p, t, v, why in addB.get(i, []):
            cnt(v + ('_added' if runs[t] >= I64.B_MIN_RUN else '_short'))
            if runs[t] >= I64.B_MIN_RUN:
                Ao.append({'k': 'p', 'key': f'B:{t}', 'X': round(float(p[0]), 2), 'Y': round(float(p[1]), 2), 'via': 'B', 'bt': t, **({'why': why} if why else {})})
        fr['o'] = Ao + rest
    # 5) 공: A·B 표본을 한 궤적으로
    def a_ball(fr):
        bs = [o for o in fr['o'] if o['k'] == 'b']
        for conf in ('obs', 'low'):
            for o in bs:
                if o.get('conf') == conf: return o
    ballA = {fr['i']: a_ball(fr) for _, doc in docs for fr in doc['frames'] if a_ball(fr)}
    merged = merge_ball({i: (o['X'], o['Y']) for i, o in ballA.items()}, ballB) if not a.no_ball else {}
    cnt('ball_a_in', len(ballA)); cnt('ball_b_in', len(ballB)); cnt('ball_out', len(merged)); cnt('ball_b_dropped', sum(1 for i in ballB if merged.get(i, (0, 0, ''))[2] != 'B'))
    for _, doc in docs:
        for fr in doc['frames']:
            i = fr['i']
            if not a.no_ball:
                fr['o'] = [o for o in fr['o'] if o['k'] != 'b']
                if i in merged:
                    X, Y, via = merged[i]
                    fr['o'].append({'k': 'b', 'X': round(X, 2), 'Y': round(Y, 2), 'conf': ballA[i].get('conf', 'obs') if via != 'B' else 'obs', 'via': via[0], **({'off': 1} if via == 'Ao' else {})})
            for o in fr['o']:
                if o['k'] == 'p':
                    st[o['via']] += 1; st['A_off'] += o.get('off', 0)
                elif o['k'] == 'b': st['ball_B' if o.get('via') == 'B' else 'ball_A'] += 1
    os.makedirs(a.out, exist_ok=True); os.makedirs(os.path.dirname(a.stats), exist_ok=True)
    for fn, doc in docs:
        doc['data_version'] = 'auto-board-v5t3-AB' if v3 else 'auto-board-v5t2-AB'
        doc['camera_b'] = {'X': round(C[0], 2), 'Y': round(C[1], 2), 'Z': round(C[2], 2)}
        doc['label'] = 'EXPERIMENT: A fixed camera + B (auto-tracking) joined per track; dev metric only'
        doc['integration'] = {'track_level': True, 'r_m': R_M, 'g_height': a.g, 'win': a.win, 'min_both': a.min_both, 'ok_frac': a.ok_frac, 'smooth': a.smooth, 'excl': a.excl, 'b_far': a.b_far, 'in_view': a.in_view, **({'weak_out': a.weak_out, 'near_out': a.near_out, 'edge_px': EDGE_PX, 'why': 'B-only point kept by a v5t3 rule: n = within b_far of A points (all farther than near_out, none at the A image edge), w = outside the linked-player range with a non-line B camera'} if v3 else {}), 'fill': FILL, 'ramp': RAMP, 'shift': a.shift,
                              'note': 'via A = A only (off = A position + carried B-A offset), AB = joined to B track bt (B position, A position in aX/aY), B = B track only.'}
        json.dump(doc, open(os.path.join(a.out, os.path.basename(fn)), 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    ix = json.load(open(V5 + '/index.json', encoding='utf-8')); ix['integration'] = 'A+B track-level (#65)'
    json.dump(ix, open(os.path.join(a.out, 'index.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    json.dump(st, open(a.stats, 'w'), indent=1)
    print(st)
    return st


if __name__ == '__main__':
    main()
