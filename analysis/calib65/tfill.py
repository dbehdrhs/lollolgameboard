# #68 미니맵 시간 보간: 지도(통합 v5t2 또는 A 단독 v5)의 끊긴 선수·공을 앞뒤 관측으로 잇는다 → matches.json의 fill_out(26.12.26 1Q는 v5f/).
# 규칙·문턱은 docs/minimap-temporal-rules.md(결과 전에 고정). 채운 점은 모두 '추정'으로 구분한다(선수 est: 1, 공 conf: est). 관측 점은 바꾸지 않는다.
# - 선수: 끝난 추적과 뒤에 시작한 추적을 한 선수로 잇고(가장 가까운 짝이 서로 같고 둘째 후보와 뚜렷이 갈릴 때만) 그 사이를 직선으로 채운다.
# - 공: ① 낮은 점수 후보 가운데 앞뒤 표본을 잇는 길에서 조금만 돌아가는 것을 고른다 ② 선수 발밑에서 사라졌으면 그 선수에게 붙인다 ③ 남은 짧은 틈은 직선.
# 프로젝트 폴더에서 Windows Python: python -m analysis.calib65.tfill --match ID [--src 지도 폴더] [--out 폴더] [--no-players] [--no-ball]
import sys, os, json, glob, argparse, math, bisect
import numpy as np
sys.path.insert(0, '.')

FPS = 25
APP_GAP = 10                 # 앱이 스스로 잇는 틈(field_view.mjs MOTION.personGap·ballGap). 이보다 짧은 틈은 건드리지 않는다
P_GAP, P_SLACK, P_SPEED, P_AMBIG, P_DUP = 75, 1.5, 7.0, 1.5, 1.5
CAND_MIN, OBS_MIN, CLUT_FRAC, CELL_M, PITCH_PAD = 0.05, 0.3, 0.01, 1.0, 2.0
V_MAX, DETOUR, PATH_MAX = 30.0, 2.0, 250
HOLD_M, HOLD_MAX, PASS_V = 2.0, 250, 20.0
LIN_MAX = 75
R_HOLD, R_BASE, R_RATE, R_CAP = 2.0, 1.0, 3.0, 8.0


def dist(a, b): return math.hypot(a[0] - b[0], a[1] - b[1])


# ---------- 선수 ----------

def tracks_of(frames):
    """{프레임: 프레임 자료} → {key: [(프레임, X, Y)]}(시간순)."""
    tr = {}
    for i in sorted(frames):
        for o in frames[i]['o']:
            if o['k'] == 'p': tr.setdefault(str(o['key']), []).append((i, o['X'], o['Y']))
    return tr


def stitch(tr, team=None, gap=P_GAP, slack=P_SLACK, speed=P_SPEED, ambig=P_AMBIG):
    """끝난 추적 → 뒤에 시작한 추적 짝 [(앞 key, 뒤 key)]. 틈 1..gap프레임, 거리 ≤ slack + speed × 시간.
    비용 = 거리 / 그 상한. 서로 가장 싼 짝이고, 양쪽 모두 둘째 후보 비용이 ambig배 이상일 때만 잇는다(헷갈리면 잇지 않는다).
    team = {key: 팀}: 두 추적의 팀(team1·team2)이 다르면 짝이 아니다."""
    team = team or {}
    starts = sorted((v[0][0], k) for k, v in tr.items()); st = [s[0] for s in starts]
    cost = {}
    for k1, v in tr.items():
        t1, x1, y1 = v[-1]
        for t2, k2 in starts[bisect.bisect_right(st, t1):bisect.bisect_right(st, t1 + gap)]:
            if k2 == k1: continue
            ta, tb = team.get(k1), team.get(k2)
            if ta in ('team1', 'team2') and tb in ('team1', 'team2') and ta != tb: continue
            d = dist((x1, y1), tr[k2][0][1:]); lim = slack + speed * (t2 - t1) / FPS
            if d <= lim: cost[(k1, k2)] = d / lim
    by1, by2 = {}, {}
    for (k1, k2), c in cost.items():
        by1.setdefault(k1, []).append((c, k2)); by2.setdefault(k2, []).append((c, k1))
    out = []
    for (k1, k2), c in sorted(cost.items(), key=lambda kv: (kv[1], kv[0])):
        a, b = sorted(by1[k1]), sorted(by2[k2])
        if a[0][1] != k2 or b[0][1] != k1: continue
        if (len(a) > 1 and a[1][0] < ambig * max(c, 1e-6)) or (len(b) > 1 and b[1][0] < ambig * max(c, 1e-6)): continue
        out.append((k1, k2))
    return out


def chains_of(tr, pairs):
    """이은 짝 → {key: 사슬 번호}, {사슬 번호: [key](시간순)}."""
    nxt = dict(pairs); heads = set(tr) - set(nxt.values())
    cid, members = {}, {}
    for h in sorted(heads, key=lambda k: (tr[k][0][0], k)):
        k, n = h, len(members); members[n] = []
        while k is not None: cid[k] = n; members[n].append(k); k = nxt.get(k)
    return cid, members


def fill_players(frames, tr, pairs, gap=P_GAP, speed=P_SPEED, slack=P_SLACK, dup=P_DUP):
    """같은 key의 틈(APP_GAP < 틈 ≤ gap)과 이은 짝 사이를 직선으로 채운다(est: 1, key는 앞 추적 것). 그 프레임에 관측 점이 dup m 안에 있으면 넣지 않는다.
    돌려줌: 넣은 점 수 {'same', 'stitch', 'dup_skip'}."""
    n = {'same': 0, 'stitch': 0, 'dup_skip': 0}
    first = {k: next(o for o in frames[v[0][0]]['o'] if o['k'] == 'p' and str(o['key']) == k) for k, v in tr.items()}
    spans = []   # (key, 앞 점, 뒤 점, 종류)
    for k, v in tr.items():
        for a, b in zip(v, v[1:]):
            d = b[0] - a[0]
            if APP_GAP < d <= gap and dist(a[1:], b[1:]) <= slack + speed * d / FPS: spans.append((k, a, b, 'same'))
    for k1, k2 in pairs: spans.append((k1, tr[k1][-1], tr[k2][0], 'stitch'))
    obs = {i: [(o['X'], o['Y']) for o in f['o'] if o['k'] == 'p'] for i, f in frames.items()}
    for k, a, b, kind in spans:
        base = first[k]
        for i in range(a[0] + 1, b[0]):
            if i not in frames: continue
            w = (i - a[0]) / (b[0] - a[0]); p = (a[1] + (b[1] - a[1]) * w, a[2] + (b[2] - a[2]) * w)
            if any(dist(p, q) <= dup for q in obs[i]): n['dup_skip'] += 1; continue
            o = {'k': 'p', 'key': base['key'], **({'id': base['id']} if 'id' in base else {}), 'X': round(p[0], 2), 'Y': round(p[1], 2), 'via': 'T', 'est': 1}
            frames[i]['o'].append(o); n[kind] += 1
    return n


def chain_pos(tr, members, extra_gap=P_GAP):
    """사슬마다 프레임 → 위치(관측 + 사슬 안 틈 ≤ extra_gap 직선). 돌려줌: {사슬: (프레임 배열, XY 배열)}."""
    out = {}
    for c, ks in members.items():
        pts = sorted(p for k in ks for p in tr[k])
        fr, xy = [], []
        for a, b in zip(pts, pts[1:] + [None]):
            fr.append(a[0]); xy.append(a[1:])
            if b and 1 < b[0] - a[0] <= extra_gap:
                for i in range(a[0] + 1, b[0]):
                    w = (i - a[0]) / (b[0] - a[0]); fr.append(i); xy.append((a[1] + (b[1] - a[1]) * w, a[2] + (b[2] - a[2]) * w))
        out[c] = (fr, xy)
    return out


# ---------- 공 ----------

def clutter(cands, n_frames, frac=CLUT_FRAC, cell=CELL_M):
    """늘 같은 자리에 뜨는 후보(선·표지·짐)를 뺀다: 가로세로 cell m 칸에 후보가 뜬 프레임이 전체 검출 프레임의 frac 이상이면 그 칸 후보를 모두 버린다."""
    cnt = {}
    for i, cs in cands.items():
        for c in {(math.floor(x / cell), math.floor(y / cell)) for x, y, s, v in cs}: cnt[c] = cnt.get(c, 0) + 1
    bad = {c for c, n in cnt.items() if n >= frac * n_frames}
    return {i: [q for q in cs if (math.floor(q[0] / cell), math.floor(q[1] / cell)) not in bad] for i, cs in cands.items()}, len(bad)


def path(a, b, nodes, vmax=V_MAX, detour=DETOUR):
    """표본 a → b(각 (프레임, X, Y)) 사이에서 후보 nodes [(프레임, X, Y, 점수, 출처)]를 골라 잇는다.
    고른 후보마다 detour × min(1, 점수/0.3) m를 얻고 길이만큼 잃는다(직선에서 조금만 돌아가는 후보만 남는다). 이웃 사이 속도 ≤ vmax. 돌려줌: 고른 후보 목록."""
    nodes = sorted(n for n in nodes if a[0] < n[0] < b[0])
    if not nodes: return []
    N = len(nodes); fr = np.array([n[0] for n in nodes], float); xy = np.array([n[1:3] for n in nodes], float)
    gain = detour * np.minimum(1.0, np.array([n[3] for n in nodes]) / OBS_MIN)
    def reach(p, t, q, u):   # p(t) → q(u) 길이. 속도 넘으면 -inf
        d = np.hypot(q[..., 0] - p[0], q[..., 1] - p[1]); dt = (u - t) / FPS
        return np.where((dt > 0) & (d <= vmax * dt), d, np.inf)
    best = gain - reach(a[1:], a[0], xy, fr); prev = np.full(N, -1)
    for n in range(N):
        if not np.isfinite(best[n]): continue
        d = reach(xy[n], fr[n], xy[n + 1:], fr[n + 1:]); v = best[n] + gain[n + 1:] - d
        m = v > best[n + 1:]
        best[n + 1:][m] = v[m]; prev[n + 1:][m] = n
    end = best - reach(b[1:], -b[0], xy, -fr)   # 후보 → b (시간을 뒤집어 같은 식)
    direct = -dist(a[1:], b[1:]) if dist(a[1:], b[1:]) <= vmax * (b[0] - a[0]) / FPS else -np.inf
    n = int(np.argmax(end))
    if not np.isfinite(end[n]) or end[n] <= direct: return []
    out = []
    while n >= 0: out.append(nodes[n]); n = int(prev[n])
    return out[::-1]


def radius(i, a, b):
    return round(min(R_CAP, R_BASE + R_RATE * min(i - a, b - i) / FPS), 1)


def fill_ball(samples, cands, cpos, lin_max=LIN_MAX, hold_max=HOLD_MAX, path_max=PATH_MAX, use=('path', 'hold', 'lin')):
    """samples {프레임: (X, Y)} + 후보 {프레임: [(X, Y, 점수, 출처)]} + 선수 사슬 위치 → 더할 공 {프레임: 객체}.
    객체: 경로 후보 = conf low·src path(관측), 붙임·패스·직선 = conf est(why hold·pass·lin, r = 범위 m)."""
    add = {}
    S = dict(samples)
    if 'path' in use:
        fs = sorted(S)
        for a, b in zip(fs, fs[1:]):
            if not APP_GAP < b - a <= path_max: continue
            nodes = [(i, x, y, s, v) for i in range(a + 1, b) for x, y, s, v in cands.get(i, [])]
            for i, x, y, s, v in path((a, *S[a]), (b, *S[b]), nodes):
                S[i] = (x, y); add[i] = {'k': 'b', 'X': round(x, 2), 'Y': round(y, 2), 'conf': 'low', 'via': v, 'src': 'path', 's': round(s, 3)}
    at = {}   # 프레임 → [(사슬, X, Y)]
    for c, (fr, xy) in cpos.items():
        for i, p in zip(fr, xy): at.setdefault(i, []).append((c, p[0], p[1]))
    lookup = {c: dict(zip(fr, xy)) for c, (fr, xy) in cpos.items()}
    def holder(i):
        ps = [(dist(S[i], (x, y)), c) for c, x, y in at.get(i, [])]
        return min(ps)[1] if ps and min(ps)[0] <= HOLD_M else None
    def est(i, p, why, r): add[i] = {'k': 'b', 'X': round(p[0], 2), 'Y': round(p[1], 2), 'conf': 'est', 'r': r, 'why': why, 'via': 'T'}
    fs = sorted(S)
    for a, b in zip(fs, fs[1:]):
        g = b - a
        if g <= APP_GAP: continue
        A, B = S[a], S[b]
        ca = holder(a) if 'hold' in use and g <= hold_max else None
        if ca is not None:
            P = lookup[ca]; off = (A[0] - P[a][0], A[1] - P[a][1])
            last = a
            while last + 1 < b and last + 1 in P: last += 1   # 그 선수가 끊기지 않고 이어진 마지막 프레임
            if last == b - 1 and b in P and dist(B, P[b]) <= HOLD_M:   # 다시 보일 때도 같은 선수 발밑
                ob = (B[0] - P[b][0], B[1] - P[b][1])
                for i in range(a + 1, b):
                    w = (i - a) / g; est(i, (P[i][0] + off[0] * (1 - w) + ob[0] * w, P[i][1] + off[1] * (1 - w) + ob[1] * w), 'hold', R_HOLD)
                continue
            t = last   # 다른 곳에서 다시 보임: 공이 초속 PASS_V 안으로 닿는 가장 늦은 때까지 붙이고, 거기서 직선
            while t > a and dist((P[t][0] + off[0], P[t][1] + off[1]), B) > PASS_V * (b - t) / FPS: t -= 1
            if t > a:
                for i in range(a + 1, t + 1): est(i, (P[i][0] + off[0], P[i][1] + off[1]), 'hold', R_HOLD)
                p0 = (P[t][0] + off[0], P[t][1] + off[1])
                for i in range(t + 1, b):
                    w = (i - t) / (b - t); est(i, (p0[0] + (B[0] - p0[0]) * w, p0[1] + (B[1] - p0[1]) * w), 'pass', radius(i, t, b))
                continue
        if 'lin' in use and g <= lin_max and dist(A, B) <= V_MAX * g / FPS:
            for i in range(a + 1, b):
                w = (i - a) / g; est(i, (A[0] + (B[0] - A[0]) * w, A[1] + (B[1] - A[1]) * w), 'lin', radius(i, a, b))
    return add


def load_cands(cfg, frames, dims):
    """A·B 낮은 점수 공 후보를 경기장 좌표로. {프레임: [(X, Y, 점수, 출처)]}, 검출 프레임 수."""
    from analysis.board_export import load_chunks
    from analysis import field_ptz as F
    L, hw = dims['length'], dims['width'] / 2
    inside = lambda g: g is not None and all(map(math.isfinite, g)) and -PITCH_PAD < g[0] < L + PITCH_PAD and abs(g[1]) < hw + PITCH_PAD
    out, n = {}, 0
    cam_a = json.load(open(cfg['cam_a'], encoding='utf-8'))['cam']
    for f in load_chunks(os.path.join(cfg['a_dir'], 'ball')):
        n += 1
        for c in (c for m in f['modes'].values() for c in m['candidates'] if c['raw_class'] == 'sports_ball' and c['score'] >= CAND_MIN):
            b = c['bbox_px']; g = F.backproject(cam_a, ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2))
            if inside(g): out.setdefault(f['index'], []).append((float(g[0]), float(g[1]), c['score'], 'A'))
    if cfg.get('btrack') and os.path.isdir(os.path.join(cfg['b_dir'], 'ball')):
        from analysis.calib64 import btrack as T, integrate as I64
        from analysis.calib65.tintegrate import OK
        I64.B_DIR = cfg['b_dir']
        bt = json.load(open(cfg['btrack'])); cams = bt['frames']
        segs = json.load(open(cfg['sync'], encoding='utf-8'))['quarter']['videos'][1]['segments']
        balls = I64.b_dets('ball', 'sports_ball')
        for i in frames:
            j = I64.b_frame(i, segs); cam = cams.get(str(j)) if j is not None else None
            bb = [(b, s) for b, s in balls.get(j, []) if s >= CAND_MIN] if cam and cam['how'] in OK else []
            if not bb: continue
            Q = T.back({**cam, 'C': bt['C']}, np.array([[(b[0] + b[2]) / 2, (b[1] + b[3]) / 2] for b, _ in bb]))
            for q, (_, s) in zip(Q, bb):
                if inside(q): out.setdefault(i, []).append((float(q[0]), float(q[1]), s, 'B'))
    return out, n


def run(a):
    cfg = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'matches.json'), encoding='utf-8'))[a.match]
    src = a.src or (cfg['out'] if cfg.get('btrack') else cfg['v5']); out = a.out or cfg['fill_out']
    docs = [(fn, json.load(open(fn, encoding='utf-8'))) for fn in sorted(glob.glob(src + '/field-q*-*.json'))]
    frames = {fr['i']: fr for _, d in docs for fr in d['frames']}
    st = {'src': src, 'frames': len(frames)}
    tr = tracks_of(frames); pairs = []
    if not a.no_players:
        team = {k: v.get('team') for k, v in json.load(open(cfg['teams'], encoding='utf-8'))['teams'].items()} if cfg.get('teams') else {}
        pairs = stitch(tr, team)
        st['players'] = {'tracks': len(tr), 'stitched': len(pairs), **fill_players(frames, tr, pairs)}
    cid, members = chains_of(tr, pairs)
    if not a.no_ball:
        ball = {}
        for i, fr in frames.items():
            bs = [o for o in fr['o'] if o['k'] == 'b' and o.get('conf') in ('obs', 'low')]
            if bs: ball[i] = (bs[0]['X'], bs[0]['Y'])
        cands, nf = load_cands(cfg, frames, docs[0][1]['dims_assumed'])
        n0 = sum(map(len, cands.values())); cands, bad = clutter(cands, nf)
        cands = {i: cs for i, cs in cands.items() if i not in ball}
        add = fill_ball(ball, cands, chain_pos(tr, members))
        for i, o in add.items(): frames[i]['o'].append(o)
        why = {}
        for o in add.values(): why[o.get('why') or o['src']] = why.get(o.get('why') or o['src'], 0) + 1
        st['ball'] = {'samples': len(ball), 'cands': n0, 'clutter_cells': bad, 'cands_kept': sum(map(len, cands.values())), 'added': why}
    os.makedirs(out, exist_ok=True)
    for fn, doc in docs:
        doc['data_version'] = doc['data_version'] + '+fill'
        doc['fill'] = {'issue': 68, 'src': src, 'players': not a.no_players, 'ball': not a.no_ball,
                       'note': 'est: 1 person = filled between observations of one player (track end -> next track start, or a gap of one key). ball conf est = why hold (carried by the nearest player), pass, lin (straight line); src path = low-score candidate chosen along the path between samples.'}
        json.dump(doc, open(os.path.join(out, os.path.basename(fn)), 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    if os.path.exists(src + '/index.json'):
        ix = json.load(open(src + '/index.json', encoding='utf-8')); ix['fill'] = 'temporal fill (#68)'
        json.dump(ix, open(os.path.join(out, 'index.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    if a.stats: json.dump(st, open(a.stats, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print(json.dumps(st, ensure_ascii=False))
    return st


def main(argv=None):
    ap = argparse.ArgumentParser(); ap.add_argument('--match', default='261206_01'); ap.add_argument('--src'); ap.add_argument('--out'); ap.add_argument('--stats')
    ap.add_argument('--no-players', action='store_true'); ap.add_argument('--no-ball', action='store_true')
    return run(ap.parse_args(argv))


if __name__ == '__main__':
    main()
