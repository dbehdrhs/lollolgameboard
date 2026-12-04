"""#58 실시간 R3: 실시간 검출 기록(r1.json)을 시간 순서대로 넣어 인과(과거만) 추적을 돌리고 오프라인과 비교한다.
규칙은 docs/research/realtime-r3.md 0절(측정 전에 고정).

  python3 -m analysis.realtime_r3 analysis/work/tab-capture/<run>/r1.json → 같은 폴더 r3.json
"""
import json
import math
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from analysis import realtime_r1_compare as C  # noqa: E402
from analysis.quality_report import ground_y  # noqa: E402

FPS = 25
GATE_M, GATE_V = 1.5, 8.0          # 사람 짝짓기 문턱 1.5 m + 8 m/s × 경과
CONFIRM_HITS, LOST_S = 2, 1.0
RELINK_S, RELINK_M, RELINK_V, RELINK_MARGIN = 3.0, 5.0, 8.0, 1.0
VEL_MIX = 0.5
BALL_VMAX, BALL_R0, BALL_RV, BALL_RMAX = 35.0, 2.5, 10.0, 10.0
MATCH_M = 1.0                      # 오프라인과 같은 사람으로 보는 거리
SWITCH_HOLD_S = 1.0                # ID 전환은 새 짝이 1초 넘게 이어질 때만 센다(0.5절 변경)
BIG = 1e9


def hungarian(cost):
    """정사각이 아닌 비용 행렬 최소 배정(작은 행렬용 O(n^3)). → [(행, 열)]"""
    n, m = len(cost), len(cost[0]) if cost else 0
    if not n or not m:
        return []
    size = max(n, m)
    a = [[cost[i][j] if i < n and j < m else BIG for j in range(size)] for i in range(size)]
    u, v, p, way = [0.0] * (size + 1), [0.0] * (size + 1), [0] * (size + 1), [0] * (size + 1)
    for i in range(1, size + 1):
        p[0], j0 = i, 0
        minv, used = [math.inf] * (size + 1), [False] * (size + 1)
        while True:
            used[j0] = True
            i0, delta, j1 = p[j0], math.inf, 0
            for j in range(1, size + 1):
                if not used[j]:
                    cur = a[i0 - 1][j - 1] - u[i0] - v[j]
                    if cur < minv[j]:
                        minv[j], way[j] = cur, j0
                    if minv[j] < delta:
                        delta, j1 = minv[j], j
            for j in range(size + 1):
                if used[j]:
                    u[p[j]] += delta
                    v[j] -= delta
                else:
                    minv[j] -= delta
            j0 = j1
            if p[j0] == 0:
                break
        while j0:
            j1 = way[j0]
            p[j0] = p[j1]
            j0 = j1
    return [(p[j] - 1, j - 1) for j in range(1, size + 1) if p[j] and p[j] - 1 < n and j - 1 < m and a[p[j] - 1][j - 1] < BIG]


class PersonTracker:
    """지면(m) 인과 추적: 예측 → 헝가리안(문턱) → 확정 2번 → 1초 잃으면 끝 → 확정 때 온라인 잇기"""

    def __init__(self):
        self.tracks, self.ended, self.next_id = [], [], 1

    def step(self, t, pts):
        for tr in self.tracks:
            tr['pred'] = (tr['x'] + tr['vx'] * (t - tr['t']), tr['y'] + tr['vy'] * (t - tr['t']))
        cost = [[math.dist(tr['pred'], p) if math.dist(tr['pred'], p) <= GATE_M + GATE_V * (t - tr['t']) else BIG for p in pts] for tr in self.tracks]
        pairs = hungarian(cost) if self.tracks and pts else []
        used = set()
        for i, j in pairs:
            tr, p = self.tracks[i], pts[j]
            dt = t - tr['t']
            if dt > 0:
                tr['vx'] = VEL_MIX * (p[0] - tr['x']) / dt + (1 - VEL_MIX) * tr['vx']
                tr['vy'] = VEL_MIX * (p[1] - tr['y']) / dt + (1 - VEL_MIX) * tr['vy']
            tr.update(x=p[0], y=p[1], t=t, hits=tr['hits'] + 1)
            used.add(j)
            if not tr['confirmed'] and tr['hits'] >= CONFIRM_HITS:
                tr['confirmed'] = True
                self.relink(tr, t)
        alive = []
        for tr in self.tracks:
            if t - tr['t'] > LOST_S:
                if tr['confirmed']:
                    self.ended.append(tr)
            else:
                alive.append(tr)
        self.tracks = alive
        for j, p in enumerate(pts):
            if j not in used:
                self.tracks.append({'id': self.next_id, 'x': p[0], 'y': p[1], 'vx': 0.0, 'vy': 0.0, 't': t, 't0': t, 'hits': 1, 'confirmed': False})
                self.next_id += 1
        return [(tr['id'], tr['x'], tr['y']) for tr in self.tracks if tr['confirmed'] and tr['t'] == t]

    def relink(self, tr, t):
        """끝난 추적 가운데 3초·5 m·8 m/s 안의 가장 가까운 것이 둘째보다 1 m 넘게 가까우면 그 ID를 잇는다"""
        cands = []
        for e in self.ended:
            gap = tr['t0'] - e['t']
            if 0 < gap <= RELINK_S:
                d = math.dist((e['x'], e['y']), (tr['x'], tr['y']))
                if d <= RELINK_M and d / gap <= RELINK_V:
                    cands.append((d, e))
        cands.sort(key=lambda c: c[0])
        if cands and (len(cands) == 1 or cands[1][0] - cands[0][0] >= RELINK_MARGIN):
            e = cands[0][1]
            tr['id'], tr['t0'] = e['id'], e['t0']
            self.ended.remove(e)


COLOR_W, COLOR_MIX, RELINK_COLOR = 4.0, 0.3, 0.15   # 2판(3.2절)


def color_dist(a, b):
    return math.dist(a, b) / (255 * math.sqrt(3))


class PersonTrackerV2(PersonTracker):
    """2판(3.2절): 짝 비용 = 거리 + 4 × 색 거리, 문턱 = min(1 + 1.5|v|Δt, 1.5 + 8Δt), 잇기는 색 거리 ≤ 0.15일 때만"""

    def step(self, t, pts, colors):
        for tr in self.tracks:
            tr['pred'] = (tr['x'] + tr['vx'] * (t - tr['t']), tr['y'] + tr['vy'] * (t - tr['t']))

        def cost(tr, p, c):
            dt = t - tr['t']
            gate = min(1.0 + 1.5 * math.hypot(tr['vx'], tr['vy']) * dt, GATE_M + GATE_V * dt)
            d = math.dist(tr['pred'], p)
            return d + COLOR_W * color_dist(tr['c'], c) if d <= gate else BIG
        pairs = hungarian([[cost(tr, p, c) for p, c in zip(pts, colors)] for tr in self.tracks]) if self.tracks and pts else []
        used = set()
        for i, j in pairs:
            tr, p = self.tracks[i], pts[j]
            dt = t - tr['t']
            if dt > 0:
                tr['vx'] = VEL_MIX * (p[0] - tr['x']) / dt + (1 - VEL_MIX) * tr['vx']
                tr['vy'] = VEL_MIX * (p[1] - tr['y']) / dt + (1 - VEL_MIX) * tr['vy']
            tr['c'] = [COLOR_MIX * n + (1 - COLOR_MIX) * o for n, o in zip(colors[j], tr['c'])]
            tr.update(x=p[0], y=p[1], t=t, hits=tr['hits'] + 1)
            used.add(j)
            if not tr['confirmed'] and tr['hits'] >= CONFIRM_HITS:
                tr['confirmed'] = True
                self.relink(tr, t)
        alive = []
        for tr in self.tracks:
            if t - tr['t'] > LOST_S:
                if tr['confirmed']:
                    self.ended.append(tr)
            else:
                alive.append(tr)
        self.tracks = alive
        for j, p in enumerate(pts):
            if j not in used:
                self.tracks.append({'id': self.next_id, 'x': p[0], 'y': p[1], 'vx': 0.0, 'vy': 0.0, 't': t, 't0': t, 'hits': 1, 'confirmed': False, 'c': list(colors[j])})
                self.next_id += 1
        return [(tr['id'], tr['x'], tr['y']) for tr in self.tracks if tr['confirmed'] and tr['t'] == t]

    def relink(self, tr, t):
        cands = []
        for e in self.ended:
            gap = tr['t0'] - e['t']
            if 0 < gap <= RELINK_S and color_dist(e['c'], tr['c']) <= RELINK_COLOR:
                d = math.dist((e['x'], e['y']), (tr['x'], tr['y']))
                if d <= RELINK_M and d / gap <= RELINK_V:
                    cands.append((d, e))
        cands.sort(key=lambda c: c[0])
        if cands and (len(cands) == 1 or cands[1][0] - cands[0][0] >= RELINK_MARGIN):
            e = cands[0][1]
            tr['id'], tr['t0'] = e['id'], e['t0']
            self.ended.remove(e)


def offline_relinked(lo, hi):
    """3.3절: 오프라인 추적 끊김을 실시간 1판 잇기 규칙 + 같은 팀 표시로 이은 키 대응 {원래 키: 이은 키}"""
    p = json.loads((ROOT / 'app/auto-v5/players-q1.json').read_text(encoding='utf-8'))
    gx, gy = p['columns'].index('ground_X_m'), p['columns'].index('ground_Y_m')
    tracks = []
    for tr in p['tracks']:
        rows = [r for r in tr['s'] if lo <= r[0] <= hi and r[gx] is not None]
        if rows:
            tracks.append({'key': tr['key'], 'team': tr.get('team'), 't0': rows[0][0] / FPS, 't1': rows[-1][0] / FPS,
                           'p0': (rows[0][gx], rows[0][gy]), 'p1': (rows[-1][gx], rows[-1][gy])})
    tracks.sort(key=lambda x: x['t0'])
    root, linked = {}, set()
    for i, tr in enumerate(tracks):
        root[tr['key']] = tr['key']
        cands = []
        for e in tracks[:i]:
            gap = tr['t0'] - e['t1']
            if e['key'] not in linked and 0 < gap <= RELINK_S and e['team'] == tr['team']:
                d = math.dist(e['p1'], tr['p0'])
                if d <= RELINK_M and d / gap <= RELINK_V:
                    cands.append((d, e))
        cands.sort(key=lambda c: c[0])
        if cands and (len(cands) == 1 or cands[1][0] - cands[0][0] >= RELINK_MARGIN):
            e = cands[0][1]
            root[tr['key']] = root[e['key']]
            linked.add(e['key'])
    return root


class BallFilter:
    """2 fps 관측의 온라인 물리 제약: 35 m/s 넘는 관측 버림, 관측 없으면 추정(반경 증가), 1초 넘으면 모름"""

    def __init__(self):
        self.pos, self.t = None, None

    def step(self, t, obs):
        if obs is not None and self.pos is not None and t - self.t <= LOST_S and math.dist(obs, self.pos) / max(1e-6, t - self.t) > BALL_VMAX:
            obs = None
        if obs is not None:
            self.pos, self.t = obs, t
            return {'st': 'obs', 'x': obs[0], 'y': obs[1], 'r': 0.0}
        if self.pos is not None and t - self.t <= LOST_S:
            return {'st': 'est', 'x': self.pos[0], 'y': self.pos[1], 'r': min(BALL_RMAX, BALL_R0 + BALL_RV * (t - self.t))}
        return {'st': 'unknown'}


def offline_people(lo, hi):
    p = json.loads((ROOT / 'app/auto-v5/players-q1.json').read_text(encoding='utf-8'))
    gx, gy = p['columns'].index('ground_X_m'), p['columns'].index('ground_Y_m')
    by = {}
    for tr in p['tracks']:
        if tr['end'] < lo or tr['start'] > hi:
            continue
        for r in tr['s']:
            if lo <= r[0] <= hi and r[gx] is not None:
                by.setdefault(r[0], []).append((tr['key'], r[gx], r[gy]))
    return by, p['h']


def offline_ball(lo, hi, ym, sh):
    rows = json.loads((ROOT / 'app/auto-v5/balltrack-q1.json').read_text(encoding='utf-8'))['rows']
    return {r[0]: ((r[2], ground_y(r[3], ym, sh)) if r[1] in (0, 1) else None) for r in rows if lo <= r[0] <= hi}


def survive8(spans):
    return round(sum(1 for a, b in spans.values() if b - a >= 8.0) / len(spans), 3) if spans else None


def track(its, delta, hs, tracker):
    """기록을 시간 순서대로 넣어 사람·공을 인과 추적한다 → 걸음 목록, 걸음당 CPU(ms)"""
    bf, steps, cpu = BallFilter(), [], []
    for it in its:
        ct = it['pt'] + delta
        f = int(round(ct * FPS))
        s = f - f % 5 if f % 5 < 3 else f - f % 5 + 5
        H = hs.get(str(s))
        if not H:
            continue
        Hi = C.inv3(H)
        pts = [C.to_ground(Hi, (b[0] + b[2]) / 2, b[3]) for b in it['p']]
        obs = C.to_ground(Hi, it['b'][0], it['b'][1]) if it.get('b') else None
        t0 = time.perf_counter()
        confirmed = tracker.step(ct, pts, it['pc']) if isinstance(tracker, PersonTrackerV2) else tracker.step(ct, pts)
        ball = bf.step(ct, obs) if 'b' in it else None
        cpu.append((time.perf_counter() - t0) * 1000)
        steps.append({'ct': ct, 's': s, 'people': confirmed, 'ball': ball, 'lat': it['ms'] / 1000 - delta + cpu[-1] / 1000})
    return steps, cpu


def evaluate(steps, cpu, people, balls, next_id, keymap=None):
    """0.4·0.5절 지표. keymap = 오프라인 키 대응(3.3절 이은 기준), 없으면 원래 키"""
    km = keymap or {}
    minutes = (steps[-1]['ct'] - steps[0]['ct']) / 60
    matched = offl = mine = 0
    dists, last_match, switches, rt_spans, off_spans = [], {}, 0, {}, {}
    stable, cand, raw_switches, sw_alive, sw_gone = {}, {}, 0, 0, 0
    nogate = []
    for st in steps:
        O = [(km.get(o[0], o[0]), o[1], o[2]) for o in people.get(st['s'], [])]
        R = st['people']
        offl += len(O)
        mine += len(R)
        pairs = hungarian([[math.dist((r[1], r[2]), (o[1], o[2])) if math.dist((r[1], r[2]), (o[1], o[2])) <= MATCH_M else BIG for o in O] for r in R]) if R and O else []
        matched += len(pairs)
        if R and O:   # #59 2판 P5: 문턱 없는 짝짓기 거리(1 m 짝 문턱 밖 차이까지 본다)
            free = hungarian([[math.dist((r[1], r[2]), (o[1], o[2])) for o in O] for r in R])
            nogate += [math.dist((R[i][1], R[i][2]), (O[j][1], O[j][2])) for i, j in free]
        for i, j in pairs:
            dists.append(math.dist((R[i][1], R[i][2]), (O[j][1], O[j][2])))
            rid, okey = R[i][0], O[j][0]
            if rid in last_match and last_match[rid] != okey:
                raw_switches += 1
            last_match[rid] = okey
            # 0.5절: 새 짝이 1초 넘게 이어질 때만 전환
            if rid not in stable:
                stable[rid] = okey
            elif okey == stable[rid]:
                cand.pop(rid, None)
            else:
                k, since = cand.get(rid, (None, None))
                if k != okey:
                    cand[rid] = (okey, st['ct'])
                elif st['ct'] - since >= SWITCH_HOLD_S:
                    switches += 1
                    # 진단(판정에 쓰지 않음): 바뀌기 전 오프라인 추적이 이 표본에 아직 있으면 실시간 쪽 전환, 없으면 오프라인 추적이 끊긴 것
                    if stable[rid] in {o[0] for o in O}:
                        sw_alive += 1
                    else:
                        sw_gone += 1
                    stable[rid] = okey
                    cand.pop(rid, None)
        for r in R:
            a, b = rt_spans.get(r[0], (st['ct'], st['ct']))
            rt_spans[r[0]] = (min(a, st['ct']), max(b, st['ct']))
        for o in O:
            a, b = off_spans.get(o[0], (st['ct'], st['ct']))
            off_spans[o[0]] = (min(a, st['ct']), max(b, st['ct']))
    ball_steps = [st for st in steps if st['ball'] is not None]
    shown = [st for st in ball_steps if st['ball']['st'] != 'unknown']
    pos = [(st['ct'], (st['ball']['x'], st['ball']['y'])) for st in shown]
    jumps = sum(1 for (ta, a), (tb, b) in zip(pos, pos[1:]) if tb > ta and math.dist(a, b) / (tb - ta) > 40)
    off_known = [st for st in ball_steps if balls.get(st['s']) is not None]
    ball_d = [math.dist((st['ball']['x'], st['ball']['y']), balls[st['s']]) for st in shown if balls.get(st['s']) is not None]
    s8r, s8o = survive8(rt_spans), survive8(off_spans)
    per = lambda n: round(n / minutes, 2) if minutes else None
    return {'steps': len(steps), 'minutes': round(minutes, 2), 'content_s': [round(steps[0]['ct'], 1), round(steps[-1]['ct'], 1)],
            'T1_match_rate': round(matched / offl, 3) if offl else None, 'precision': round(matched / mine, 3) if mine else None,
            'T2_pos_m_median': C.med(dists), 'pos_m_p90': C.pct(dists, 0.9), 'pos_m_median_nogate': C.med(nogate),
            'T3_id_switch_per_min': per(switches), 'raw_switch_per_min_0_4': per(raw_switches),
            'switch_old_offline_alive_per_min': per(sw_alive), 'switch_old_offline_gone_per_min': per(sw_gone),
            'T4_survive8_ratio': round(s8r / s8o, 3) if s8r is not None and s8o else None, 'survive8_realtime': s8r, 'survive8_offline': s8o,
            'tracks_realtime': len(rt_spans), 'tracks_offline': len(off_spans), 'relinked_ids': next_id - 1 - len(rt_spans) if rt_spans else None,
            'T5_cpu_ms_median': C.med(cpu), 'cpu_ms_p90': C.pct(cpu, 0.9),
            'T6_latency_s_median': C.med([st['lat'] for st in steps]),
            'T7_ball_jumps_per_min': per(jumps),
            'ball_steps': len(ball_steps), 'ball_shown': round(len(shown) / len(ball_steps), 3) if ball_steps else None,
            'ball_offline_shown': round(len(off_known) / len(ball_steps), 3) if ball_steps else None,
            'ball_pos_m_median': C.med(ball_d)}


def run(path, h_override=None):
    r1 = json.loads(json.loads(Path(path).read_text(encoding='utf-8'))['result']['result']['value'])
    phase = next(p for p in r1['phases'] if p['iters'] and any('p' in it for it in p['iters']))
    its = [it for it in phase['iters'] if 'p' in it]
    cmp = json.loads(Path(path).with_name('compare.json').read_text(encoding='utf-8'))
    delta = cmp['delta_s']
    lo, hi = int((its[0]['pt'] + delta - 1) * FPS), int((its[-1]['pt'] + delta + 1) * FPS)
    people, hs = offline_people(lo, hi)
    if h_override:   # #59 P5: 인과 보정으로 만든 h(analysis/realtime_r2.py hfile)로 바꿔 넣는다
        hs = json.loads(Path(h_override).read_text(encoding='utf-8'))['h']
    import glob
    head = json.loads(Path(sorted(glob.glob(str(ROOT / 'app/auto-v5/field-q1-*.json')))[0]).read_text(encoding='utf-8'))
    ym, sh = head.get('y_map'), head.get('y_shift', 0.0)
    balls = offline_ball(lo, hi, ym, sh)
    t1 = PersonTracker()
    steps, cpu = track(its, delta, hs, t1)
    res = {'run': str(path), 'delta_s': delta, **evaluate(steps, cpu, people, balls, t1.next_id)}
    if all('pc' in it for it in its):   # 2판(3절): 색 특징이 있는 기록
        keymap = offline_relinked(lo, hi)
        res['offline_relinked_keys'] = sum(1 for k, v in keymap.items() if k != v)
        res['v1_vs_relinked'] = evaluate(steps, cpu, people, balls, t1.next_id, keymap)
        t2 = PersonTrackerV2()
        steps2, cpu2 = track(its, delta, hs, t2)
        res['v2'] = evaluate(steps2, cpu2, people, balls, t2.next_id)
        res['v2_vs_relinked'] = evaluate(steps2, cpu2, people, balls, t2.next_id, keymap)
    res['h_source'] = str(h_override) if h_override else 'players-q1.json(오프라인)'
    Path(path).with_name('r3-causal-h.json' if h_override else 'r3.json').write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps(res, ensure_ascii=False))
    return res


if __name__ == '__main__':
    run(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None)
