"""#39 경기 이벤트 1판(규칙 기반): 공 소유·공격 방향·패스/슛 후보·공 뺏김.

규칙은 docs/research/events-39.md 2절(측정 전에 고정). 원 자료(balltrack-q*, players-q*, field-q*)는 읽기만 하고
결과는 app/auto-v5/events-q{Q}.json(생성 자료, git 밖)으로 낸다.

  python3 -m analysis.events params          # r·v를 holdout·보호 구간 밖 자료로 정한다(2.7)
  python3 -m analysis.events export          # events-q1..4.json + 요약
  python3 -m analysis.events check-items     # 사용자 확인 항목 40개(3절) → app/auto-v5/events-check-items.json(생성 자료)
"""
import glob
import json
import math
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
AUTO = ROOT / 'app/auto-v5'
FPS, STEP = 25.0, 5
DT = STEP / FPS                      # 0.2초
RULES = 'events-39 v1 (docs/research/events-39.md 2절)'

# 고정 규칙값(2절)
DIR_MIN, TEAM_MIN, SEG_S = 0.6, 4, 300.0
GAP_TOL = 1                          # 소유 조각 안 '없음' 표본 허용 수
MIN_CTRL = 2                         # 소유 조각 최소 표본 수
EVENT_GAP_S, MIN_TRAVEL = 3.0, 3.0
SHOT_AFTER_S, SHOT_REACH_S, SHOT_SPEED_PAIR_S, GOAL_MARGIN, GOAL_NEAR = 1.0, 2.0, 0.4, 3.0, 5.0
GK_CONF = 0.6
R_CLIP, V_CLIP = (1.0, 2.5), (10.0, 18.0)
PROTECTED = ((7500, 7750), (15000, 15250))
HOLDOUT_MARGIN = 250


# ---------- 자료 읽기 ----------
def load_quarter(q):
    ball = json.loads((AUTO / f'balltrack-q{q}.json').read_text(encoding='utf-8'))
    players = json.loads((AUTO / f'players-q{q}.json').read_text(encoding='utf-8'))
    first = sorted(glob.glob(str(AUTO / f'field-q{q}-*.json')))[0]
    dims = json.loads(Path(first).read_text(encoding='utf-8'))['dims_assumed']
    return ball, players, dims


def sample_table(ball, players):
    """프레임 → {'b': (state, X, Y) | None, 'p': [(key, team, X, Y, team_conf)], 'sus': bool}"""
    sus = set(players.get('sus_frames', []))
    tab = {}
    for r in ball['rows']:
        f = r[0]
        tab[f] = {'b': (r[1], r[2], r[3]), 'p': [], 'sus': f in sus}
    for t in players['tracks']:
        for s in t['s']:
            f, X, Y = s[0], s[6], s[7]
            if X is None or Y is None or f not in tab:
                continue
            tab[f]['p'].append((t['key'], t['team'], X, Y, t.get('team_conf') or 0.0))
    return dict(sorted(tab.items()))


# ---------- 2.1 공격 방향 ----------
def direction_votes(tab, lo=None, hi=None):
    votes = {'team1_low': 0, 'team2_low': 0}
    for f, s in tab.items():
        if s['sus'] or (lo is not None and f < lo) or (hi is not None and f >= hi):
            continue
        a = [X for _, tm, X, _, _ in s['p'] if tm == 'team1']
        b = [X for _, tm, X, _, _ in s['p'] if tm == 'team2']
        if len(a) < TEAM_MIN or len(b) < TEAM_MIN:
            continue
        if min(a) != min(b):
            votes['team1_low' if min(a) < min(b) else 'team2_low'] += 1
        if max(a) != max(b):
            votes['team2_low' if max(a) > max(b) else 'team1_low'] += 1
    return votes


def decide_low(votes):
    tot = sum(votes.values())
    if not tot:
        return None, 0.0
    major = max(votes, key=votes.get)
    share = votes[major] / tot
    return (('team1' if major == 'team1_low' else 'team2') if share >= DIR_MIN else None), share


def attack(tab):
    votes = direction_votes(tab)
    low, share = decide_low(votes)
    frames = list(tab)
    end = frames[-1] if frames else 0
    segs = []
    seg_f = int(SEG_S * FPS)
    for lo in range(0, end + 1, seg_f):
        v = direction_votes(tab, lo, lo + seg_f)
        sl, ss = decide_low(v)
        segs.append({'t0': round(lo / FPS, 1), 't1': round(min(lo + seg_f, end + STEP) / FPS, 1), 'low': sl, 'share': round(ss, 3),
                     'votes': sum(v.values()), 'opposite': bool(low and sl and sl != low)})
    return {'defends_low_x': low, 'share': round(share, 3), 'votes': votes, 'segments': segs}


def team_of(team, X, low, L):
    """추적 팀 → 소유 팀(team1/team2) 또는 None. gk는 있는 반을 지키는 팀(2.1)."""
    if team in ('team1', 'team2'):
        return team
    if team == 'gk' and low:
        high = 'team2' if low == 'team1' else 'team1'
        return low if X < L / 2 else high
    return None


def attacks_goal_x(team, low, L):
    """그 팀이 공격하는 골문의 X(낮은 쪽을 지키면 높은 쪽 골문)."""
    if not low or team not in ('team1', 'team2'):
        return None
    return L if team == low else 0.0


# ---------- 2.2–2.3 소유 ----------
def nearest(s, r):
    st, bx, by = s['b']
    if st not in (0, 1) or s['sus'] or bx is None:
        return None
    best = None
    for key, team, X, Y, conf in s['p']:
        d = math.hypot(X - bx, Y - by)
        if best is None or d < best[1]:
            best = ((key, team, X, Y, conf), d)
    if best and best[1] <= r:
        return best
    return None


def possession(tab, r, low, L):
    """소유 조각 목록. 각 조각: key, team(소유 팀|None), raw_team, f0, f1, n, dsum, conf, X0/Y0(시작 공), X1/Y1(끝 공)"""
    segs, cur, miss = [], None, 0
    for f, s in tab.items():
        st = s['b'][0]
        hit = nearest(s, r)
        if hit is None:
            if cur is not None and st in (0, 1) and not s['sus'] and miss < GAP_TOL:
                miss += 1
                continue
            if cur is not None:
                segs.append(cur); cur = None
            miss = 0
            continue
        (key, team, X, Y, conf), d = hit
        if cur is not None and cur['key'] == key:
            cur['f1'] = f; cur['n'] += 1; cur['dsum'] += d; cur['X1'], cur['Y1'] = s['b'][1], s['b'][2]
            cur['pX1'], cur['pY1'] = X, Y
        else:
            if cur is not None:
                segs.append(cur)
            cur = {'key': key, 'raw_team': team, 'team': team_of(team, X, low, L), 'f0': f, 'f1': f, 'n': 1, 'dsum': d,
                   'conf': GK_CONF if team == 'gk' else conf, 'X0': s['b'][1], 'Y0': s['b'][2], 'X1': s['b'][1], 'Y1': s['b'][2], 'pX1': X, 'pY1': Y}
        miss = 0
    if cur is not None:
        segs.append(cur)
    return [g for g in segs if g['n'] >= MIN_CTRL]


# ---------- 2.5 슛 후보 ----------
def ball_speed_at(frames, tab, i):
    """frames[i]에서 실측 표본 두 개(0.4초 안)로 잰 속도와 방향. (v, dx, dy) 또는 None"""
    f = frames[i]
    st, x, y = tab[f]['b']
    if st != 0 or tab[f]['sus']:
        return None
    for j in range(i + 1, len(frames)):
        g = frames[j]
        if (g - f) / FPS > SHOT_SPEED_PAIR_S:
            return None
        st2, x2, y2 = tab[g]['b']
        if tab[g]['sus'] or st2 == 2:
            return None
        if st2 == 0:
            dt = (g - f) / FPS
            return math.hypot(x2 - x, y2 - y) / dt, (x2 - x) / dt, (y2 - y) / dt
    return None


def toward_goal(x, y, vx, vy, gx, dims):
    """진행 방향으로 늘린 선이 골라인 gx와 만나는 점이 골대 가운데에서 폭/2+3 m 안인가"""
    if (gx - x) * vx <= 0 or vx == 0:
        return False
    t = (gx - x) / vx
    yc = y + vy * t
    return abs(yc) <= dims['goal_width'] / 2 + GOAL_MARGIN


def in_goal_front(x, y, gx, dims):
    return abs(x - gx) <= dims['box_depth'] and abs(y) <= dims['box_width'] / 2


def shot_after(seg, frames, index, tab, v, low, dims):
    gx = attacks_goal_x(seg['team'], low, dims['length'])
    if gx is None:
        return None
    i0 = index[seg['f1']]
    for i in range(i0, len(frames)):
        f = frames[i]
        if (f - seg['f1']) / FPS > SHOT_AFTER_S:
            return None
        sp = ball_speed_at(frames, tab, i)
        if not sp or sp[0] < v:
            continue
        x, y = tab[f]['b'][1], tab[f]['b'][2]
        if not toward_goal(x, y, sp[1], sp[2], gx, dims):
            continue
        # 2.0초 안 골문 앞 영역 도착 또는 골라인 근처에서 '모름'
        obs = est = 0
        for j in range(i, len(frames)):
            g = frames[j]
            if (g - f) / FPS > SHOT_REACH_S:
                break
            st, bx, by = tab[g]['b']
            if st == 2 or tab[g]['sus']:
                lastx = tab[frames[j - 1]]['b'][1] if j > i else x
                if lastx is not None and abs(lastx - gx) <= GOAL_NEAR:
                    return {'f': f, 'f_end': g, 'speed': sp[0], 'obs': obs, 'est': est, 'reach': 'lost_near_goal', 'goal_x': gx}
                break
            obs += st == 0; est += st == 1
            if in_goal_front(bx, by, gx, dims):
                return {'f': f, 'f_end': g, 'speed': sp[0], 'obs': obs, 'est': est, 'reach': 'goal_front', 'goal_x': gx}
        return None
    return None


# ---------- 2.4–2.6 이벤트 ----------
def seg_conf(segs, obs_frac, r, seg_opposite):
    dm = sum(g['dsum'] / g['n'] for g in segs) / len(segs)
    c = 0.4 * obs_frac + 0.3 * max(0.0, 1 - dm / r) + 0.3 * min(g['conf'] for g in segs)
    return round(c * (0.5 if seg_opposite else 1.0), 2)


def events(tab, segs, r, v, att, dims):
    low = att['defends_low_x']
    frames = list(tab)
    index = {f: i for i, f in enumerate(frames)}
    opp = lambda f: any(s['opposite'] and s['t0'] <= f / FPS < s['t1'] for s in att['segments'])
    out = []
    for k, a in enumerate(segs):
        shot = shot_after(a, frames, index, tab, v, low, dims) if a['team'] else None
        if shot:
            n = shot['obs'] + shot['est']
            out.append({'type': 'shot', 't': round(shot['f'] / FPS, 2), 'team': a['team'], 'from': a['key'], 'to': None,
                        'ball': 'obs' if shot['est'] == 0 else 'est', 'conf': seg_conf([a], shot['obs'] / n if n else 0, r, opp(shot['f'])),
                        'speed': round(shot['speed'], 1), 'reach': shot['reach'], 'X': tab[shot['f']]['b'][1], 'Y': tab[shot['f']]['b'][2]})
        if k + 1 >= len(segs):
            continue
        b = segs[k + 1]
        if (b['f0'] - a['f1']) / FPS > EVENT_GAP_S or not a['team'] or not b['team']:
            continue
        gap = [f for f in frames[index[a['f1']]:index[b['f0']] + 1]]
        if any(tab[f]['b'][0] == 2 or tab[f]['sus'] for f in gap):
            continue
        if math.hypot(b['X0'] - a['X1'], b['Y0'] - a['Y1']) < MIN_TRAVEL:
            continue
        if shot and shot['f'] <= b['f0']:
            continue       # 슛 후보가 끼면 슛만 남긴다(2.4)
        obs = sum(tab[f]['b'][0] == 0 for f in gap) / len(gap)
        base = {'team': a['team'], 'from': a['key'], 'to': b['key'], 'ball': 'obs' if obs == 1 else 'est',
                'conf': seg_conf([a, b], obs, r, opp(b['f0'])), 'X': a['X1'], 'Y': a['Y1'], 'X2': b['X0'], 'Y2': b['Y0']}
        if a['team'] == b['team'] and a['key'] != b['key']:
            out.append({'type': 'pass', 't': round(a['f1'] / FPS, 2), 't_recv': round(b['f0'] / FPS, 2), **base})
        elif a['team'] != b['team']:
            out.append({'type': 'turnover', 't': round(b['f0'] / FPS, 2), 'lost': a['team'], **{**base, 'team': b['team']}})
    out.sort(key=lambda e: e['t'])
    return out


# ---------- 2.7 값 정하기 ----------
def holdout_frames():
    p = ROOT / 'analysis/work/labels/holdout-v2.json'
    h = json.loads(p.read_text(encoding='utf-8'))
    return {(f['quarter'], f['frame']) for f in h['frames']}


def excluded(q, f, ho):
    return any(a <= f < b for a, b in PROTECTED) or any(hq == q and abs(hf - f) <= HOLDOUT_MARGIN for hq, hf in ho)


def pct(v, p):
    v = sorted(v)
    if not v:
        return None
    k = (len(v) - 1) * p
    lo, hi = math.floor(k), math.ceil(k)
    return v[lo] + (v[hi] - v[lo]) * (k - lo)


def choose_params(qs=(1, 2, 3, 4)):
    ho = holdout_frames()
    dists, speeds = [], []
    for q in qs:
        ball, players, _ = load_quarter(q)
        tab = sample_table(ball, players)
        frames = list(tab)
        for i, f in enumerate(frames):
            if excluded(q, f, ho):
                continue
            sp = ball_speed_at(frames, tab, i)
            if sp is None:
                continue
            speeds.append(sp[0])
            if sp[0] < 2.0:
                s = tab[f]
                ds = [math.hypot(X - s['b'][1], Y - s['b'][2]) for _, _, X, Y, _ in s['p']]
                if ds:
                    dists.append(min(ds))
    r = min(max(pct(dists, 0.6), R_CLIP[0]), R_CLIP[1])
    v = min(max(pct(speeds, 0.9), V_CLIP[0]), V_CLIP[1])
    return {'r': round(r, 2), 'v': round(v, 1), 'n_slow': len(dists), 'n_speed': len(speeds),
            'r_raw_p60': round(pct(dists, 0.6), 2), 'v_raw_p90': round(pct(speeds, 0.9), 1),
            'excluded': 'holdout-v2 ±250 frames, protected 7500–7749 / 15000–15249'}


# ---------- 내보내기 ----------
def build(q, params):
    ball, players, dims = load_quarter(q)
    tab = sample_table(ball, players)
    att = attack(tab)
    segs = possession(tab, params['r'], att['defends_low_x'], dims['length'])
    evs = events(tab, segs, params['r'], params['v'], att, dims)
    known = [s for s in segs if s['team']]
    total = len(tab) * DT
    poss = {t: round(sum((s['f1'] - s['f0'] + STEP) / FPS for s in known if s['team'] == t), 1) for t in ('team1', 'team2')}
    unknown_ball = round(sum(1 for s in tab.values() if s['b'][0] == 2 or s['sus']) * DT, 1)
    count = {k: sum(e['type'] == k for e in evs) for k in ('pass', 'turnover', 'shot')}
    low = att['defends_low_x']
    direction = {t: (None if not low else ('left' if t == low else 'right')) for t in ('team1', 'team2')}
    return {
        'schema': 'lollolfc-events/1', 'quarter': q, 'rules': RULES, 'issue': 'GitHub #39',
        'label': 'EXPERIMENT: rule-based events from automatic ball/player tracks. Not human-reviewed. Precision only (recall unknown).',
        'params': params, 'fps': FPS, 'step_s': DT,
        'attack': {**att, 'board_direction': direction,
                   'note': 'board_direction = 작전판에서 그 팀이 공격하는 쪽(left = 판 왼쪽 골문). X=0 골문은 판 오른쪽'},
        'possession': [[round(s['f0'] / FPS, 2), round((s['f1'] + STEP) / FPS, 2), s['team'], s['key']] for s in segs],
        'possession_columns': ['t0', 't1', 'team(team1|team2|null)', 'track_key'],
        'events': evs,
        'summary': {'duration_s': round(total, 1), 'ball_unknown_s': unknown_ball, 'possession_s': poss,
                    'possession_unknown_team_s': round(sum((s['f1'] - s['f0'] + STEP) / FPS for s in segs if not s['team']), 1),
                    'segments': len(segs), 'events': count},
    }


def export(qs=(1, 2, 3, 4), params=None, write=True):
    params = params or choose_params()
    rep = {'params': params, 'quarters': {}}
    for q in qs:
        doc = build(q, params)
        if write:
            (AUTO / f'events-q{q}.json').write_text(json.dumps(doc, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
        rep['quarters'][q] = {**doc['summary'], 'attack': {k: doc['attack'][k] for k in ('defends_low_x', 'share', 'board_direction')},
                              'opposite_segments': [s for s in doc['attack']['segments'] if s['opposite']]}
    return rep


# ---------- 3절 사용자 확인 항목 ----------
QUOTA = {'pass': 14, 'turnover': 13, 'shot': 9}   # + 쿼터별 공격 방향 4개(3절)


def check_items(qs=(1, 2, 3, 4), n=40, seed=3939):
    ho = holdout_frames()
    pool = {k: {q: [] for q in qs} for k in QUOTA}
    for q in qs:
        doc = json.loads((AUTO / f'events-q{q}.json').read_text(encoding='utf-8'))
        for e in doc['events']:
            f = round(e['t'] * FPS)
            if excluded(q, f, ho):
                continue
            pool[e['type']][q].append({**e, 'quarter': q})
    rng = random.Random(seed)
    for k in pool:
        for q in qs:
            rng.shuffle(pool[k][q])
    picked = {k: [] for k in QUOTA}

    def take(k, m):
        got = 0
        while got < m and any(pool[k][q] for q in qs):
            for q in qs:
                if got >= m:
                    break
                if pool[k][q]:
                    picked[k].append(pool[k][q].pop()); got += 1
        return got
    short = 0
    for k, m in QUOTA.items():
        short += m - take(k, m)
    for k in ('pass', 'turnover'):
        if short > 0:
            short -= take(k, short)
    dirs = []
    for q in qs:
        doc = json.loads((AUTO / f'events-q{q}.json').read_text(encoding='utf-8'))
        d = doc['attack']['board_direction'].get('team1')
        if d:
            dirs.append({'type': 'direction', 'quarter': q, 'team': 'team1', 'dir': d, 't': None, 'share': doc['attack']['share']})
    items = (dirs + [e for k in QUOTA for e in picked[k]])[:n]
    rng.shuffle(items)
    return [{'id': i + 1, **e} for i, e in enumerate(items)]


def main(argv):
    cmd = argv[1] if len(argv) > 1 else 'export'
    if cmd == 'params':
        print(json.dumps(choose_params(), ensure_ascii=False, indent=1))
    elif cmd == 'export':
        print(json.dumps(export(), ensure_ascii=False, indent=1))
    elif cmd == 'check-items':
        items = check_items()
        out = AUTO / 'events-check-items.json'
        out.write_text(json.dumps({'schema': 'lollolfc-events-check/1', 'seed': 3939, 'rules': RULES, 'items': items}, ensure_ascii=False, indent=0), encoding='utf-8')
        print(len(items), {k: sum(i['type'] == k for i in items) for k in (*QUOTA, 'direction')})
    else:
        print(__doc__)


if __name__ == '__main__':
    main(sys.argv)
