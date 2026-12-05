"""#42 경기 이벤트 2판(docs/research/events-42.md). 1판(analysis/events.py)을 그대로 두고 입력 갱신(#52 공, #53 추적 묶음)과 개선 규칙 1–3을 더한다.
원 자료는 읽기만 한다. 결과는 analysis/work/issue42/events-<판>-q{Q}.json(git 밖), 확인 항목은 app/auto-v5/events-check-items-r42.json(생성 자료).

  python3 -m analysis.events42 run          # 판 A0–A3·B·C 내보내기 + E1 표본 비교 → analysis/work/issue42/summary.json
  python3 -m analysis.events42 check-items  # C판(events-42.md 3절)에서 새 확인 항목(씨앗 4242). 슛·뺏김이 8개 미만이면 만들지 않는다
  python3 -m analysis.events42 check-items --no-shot   # 5절: 슛 빼고 C판 뺏김 전부 + 패스 12개
"""
import json
import math
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from analysis import events as E  # noqa: E402

E_ball_speed_at = E.ball_speed_at   # 1판 속도(실측 2개, 0.4초 안). events2가 E.ball_speed_at을 잠시 바꾸므로 원래 것을 따로 둔다

OUT = ROOT / 'analysis/work/issue42'
PHYS = ROOT / 'analysis/work/issue52'
FPS, STEP = E.FPS, E.STEP
RULES2 = 'events-42 v2 (docs/research/events-42.md 1절)'
RULES3 = 'events-42 C (docs/research/events-42.md 3절)'
# 개선 규칙 상수(events-39-errors.md 5절 값, 측정 전 고정)
V_PHYS = 40.0                 # 0.2초 쌍 속도 상한(물리 위반 = 튐)
SHOT_OBS_N = 3                # 슛 속도는 실측 3개가 이어질 때만
SHOT_OBS_GAP_S = 0.4          # 이웃 실측 사이 최대 간격
SHOT_COS = math.cos(math.radians(30))   # 두 쌍의 방향 차이 30° 안
EST_RUN_MAX = 3               # 뺏김 사이 추정 공이 3표본(0.6초) 넘게 이어지면 뺏김 없음
CONTEST_M = 1.0               # 경합: 새 소유자와 잃은 팀 가장 가까운 선수 거리 차 ≤ 1 m
CONTEST_HOLD = 4              # 경합이면 새 소유가 4표본(0.8초) 이상 이어져야 뺏김
QUOTA = {'pass': 13, 'turnover': 14, 'shot': 13}
SEED = 4242
E1_NEAR_S = 3.0               # E1 항목과 같은 쿼터 ±3초 안 이벤트는 새 표본에서 뺀다
MATCH_S = 1.0                 # E1 비교: 같은 쿼터·종류·팀, 시각 차 ≤ 1초면 같은 이벤트


def load_quarter(q, ball_src='b22', groups=False):
    ball, players, dims = E.load_quarter(q)
    if ball_src == 'b52':
        ball = json.loads((PHYS / f'balltrack-phys-q{q}.json').read_text(encoding='utf-8'))
    if groups:
        doc = json.loads((E.AUTO / f'tracklinks-q{q}.json').read_text(encoding='utf-8'))
        gid = {k: g['id'] for g in doc['groups'] for k in g['keys']}
        players = {**players, 'tracks': [{**t, 'key': gid.get(t['key'], t['key'])} for t in players['tracks']]}
    return ball, players, dims


def ball_speed2(frames, tab, i):
    """규칙 1: frames[i]부터 실측(상태 0, sus 아님) 3개가 이웃 간격 ≤ 0.4초로 이어지고, 두 쌍 모두 ≤ 40 m/s, 방향 차이 ≤ 30°일 때만 (속도, vx, vy)."""
    pts = []
    for j in range(i, len(frames)):
        f = frames[j]
        st, x, y = tab[f]['b']
        if tab[f]['sus'] or st == 2:
            return None
        if st != 0:
            continue
        if pts and (f - pts[-1][0]) / FPS > SHOT_OBS_GAP_S:
            return None
        pts.append((f, x, y))
        if len(pts) == SHOT_OBS_N:
            break
    if len(pts) < SHOT_OBS_N or pts[0][0] != frames[i]:
        return None
    vs = []
    for (f0, x0, y0), (f1, x1, y1) in zip(pts, pts[1:]):
        dt = (f1 - f0) / FPS
        vs.append(((x1 - x0) / dt, (y1 - y0) / dt))
    if any(math.hypot(*v) > V_PHYS for v in vs):
        return None
    a, b = vs
    na, nb = math.hypot(*a), math.hypot(*b)
    if na == 0 or nb == 0 or (a[0] * b[0] + a[1] * b[1]) / (na * nb) < SHOT_COS:
        return None
    dt = (pts[-1][0] - pts[0][0]) / FPS
    return math.hypot(pts[-1][1] - pts[0][1], pts[-1][2] - pts[0][2]) / dt, (pts[-1][1] - pts[0][1]) / dt, (pts[-1][2] - pts[0][2]) / dt


def turnover_ok(a, b, frames, index, tab):
    """규칙 2·3: 뺏김을 낼지. 2) 앞 조각 끝·뒤 조각 시작 표본이 실측이고, 그 사이 추정이 3표본 넘게 이어지지 않음.
    3) 뒤 조각 시작에서 잃은 팀 가장 가까운 선수가 새 소유자보다 1 m 안쪽으로 가까우면 경합 → 새 소유가 4표본 이상이어야 함."""
    if tab[a['f1']]['b'][0] != 0 or tab[b['f0']]['b'][0] != 0:
        return False, 'est_edge'
    run = 0
    for f in frames[index[a['f1']]:index[b['f0']] + 1]:
        run = run + 1 if tab[f]['b'][0] == 1 else 0
        if run > EST_RUN_MAX:
            return False, 'est_run'
    s = tab[b['f0']]
    bx, by = s['b'][1], s['b'][2]
    d_new = math.hypot(b['pX0'] - bx, b['pY0'] - by)
    other = [math.hypot(X - bx, Y - by) for key, team, X, Y, _ in s['p'] if team == a['team']]
    if other and min(other) - d_new <= CONTEST_M and b['n'] < CONTEST_HOLD:
        return False, 'contest'
    return True, None


def possession2(tab, r, low, L):
    """1판 possession과 같고, 조각 시작의 선수 위치(pX0, pY0)를 더 남긴다(규칙 3용)."""
    segs = E.possession(tab, r, low, L)
    for g in segs:
        s = tab[g['f0']]
        hit = E.nearest(s, r)
        g['pX0'], g['pY0'] = (hit[0][2], hit[0][3]) if hit else (g['X0'], g['Y0'])
    return segs


def events2(tab, segs, r, v, att, dims, speed=None, turn=None):
    """1판 events와 같은 흐름에 규칙 1(슛 속도)·2·3(뺏김 보류)을 넣는다. 패스는 1판 그대로. C판은 speed·turn을 바꿔 부른다."""
    speed, turn = speed or ball_speed2, turn or turnover_ok
    orig = E.ball_speed_at
    E.ball_speed_at = speed
    try:
        evs = E.events(tab, segs, r, v, att, dims)
    finally:
        E.ball_speed_at = orig
    frames = list(tab)
    index = {f: i for i, f in enumerate(frames)}
    by_t = {(round(b['f0'] / FPS, 2), b['key']): (a, b) for a, b in zip(segs, segs[1:])}
    out, dropped = [], {}
    for e in evs:
        if e['type'] == 'turnover':
            a, b = by_t[(e['t'], e['to'])]
            ok, why = turn(a, b, frames, index, tab)
            if not ok:
                dropped[why] = dropped.get(why, 0) + 1
                continue
        out.append(e)
    return out, dropped


# ---------- C판(3절, PM 결정 12-05 22:43Z) ----------
TURN_OBS_S = 0.4              # 뺏김: 소유가 바뀐 시각 ±0.4초 안에 실측 공 표본이 하나 이상
MIN_CHECK = 8                 # 슛·뺏김이 각각 이보다 적으면 사용자 확인을 요청하지 않는다
PASS_MAX = 12
CHECK_MAX = 40


def ball_speed_c(frames, tab, i):
    """C판 슛 속도: frames[i]가 실측이고 0.4초 안 다음 실측이 있으면 그 두 점의 속도(실측 2개). 40 m/s를 넘으면 튐이라 None."""
    sp = E_ball_speed_at(frames, tab, i)
    if sp is None or sp[0] > V_PHYS:
        return None
    return sp


def turnover_ok_c(a, b, frames, index, tab):
    """C판: 소유가 바뀐 시각(뒤 조각 시작) ±0.4초 안에 실측 공(상태 0, sus 아님) 표본이 하나 이상이면 센다. 경합은 B판 그대로."""
    f0 = b['f0']
    if not any(tab[f]['b'][0] == 0 and not tab[f]['sus'] for f in frames if abs(f - f0) / FPS <= TURN_OBS_S):
        return False, 'no_obs_near'
    s = tab[f0]
    bx, by = s['b'][1], s['b'][2]
    d_new = math.hypot(b['pX0'] - bx, b['pY0'] - by)
    other = [math.hypot(X - bx, Y - by) for key, team, X, Y, _ in s['p'] if team == a['team']]
    if other and min(other) - d_new <= CONTEST_M and b['n'] < CONTEST_HOLD:
        return False, 'contest'
    return True, None


def choose_params2(qs=(1, 3, 4), ball_src='b52', groups=True, speed=None):
    """r·v를 1판 2.7과 같은 백분위로, 1·3·4Q만(holdout·보호 구간 밖), v는 규칙 1의 속도로 잰다."""
    ho = E.holdout_frames()
    speed = speed or ball_speed2
    dists, speeds = [], []
    for q in qs:
        ball, players, _ = load_quarter(q, ball_src, groups)
        tab = E.sample_table(ball, players)
        frames = list(tab)
        for i, f in enumerate(frames):
            if E.excluded(q, f, ho):
                continue
            sp = speed(frames, tab, i)
            if sp is None:
                continue
            speeds.append(sp[0])
            if sp[0] < 2.0:
                s = tab[f]
                ds = [math.hypot(X - s['b'][1], Y - s['b'][2]) for _, _, X, Y, _ in s['p']]
                if ds:
                    dists.append(min(ds))
    r = min(max(E.pct(dists, 0.6), E.R_CLIP[0]), E.R_CLIP[1])
    v = min(max(E.pct(speeds, 0.9), E.V_CLIP[0]), E.V_CLIP[1])
    return {'r': round(r, 2), 'v': round(v, 1), 'n_slow': len(dists), 'n_speed': len(speeds), 'r_raw_p60': round(E.pct(dists, 0.6), 2),
            'v_raw_p90': round(E.pct(speeds, 0.9), 1), 'quarters': list(qs)}


VARIANTS = {   # 이름: (공, 묶음, 규칙)
    'A0': ('b22', False, 1), 'A1': ('b52', False, 1), 'A2': ('b22', True, 1), 'A3': ('b52', True, 1), 'B': ('b52', True, 2), 'C': ('b52', True, 3)}


def build_variant(name, params1, params2, params3=None):
    ball_src, groups, rules = VARIANTS[name]
    res = {}
    for q in (1, 2, 3, 4):
        ball, players, dims = load_quarter(q, ball_src, groups)
        tab = E.sample_table(ball, players)
        att = E.attack(tab)
        p = {1: params1, 2: params2, 3: params3}[rules]
        if rules == 1:
            segs = E.possession(tab, p['r'], att['defends_low_x'], dims['length'])
            evs, dropped = E.events(tab, segs, p['r'], p['v'], att, dims), {}
        elif rules == 2:
            segs = possession2(tab, p['r'], att['defends_low_x'], dims['length'])
            evs, dropped = events2(tab, segs, p['r'], p['v'], att, dims)
        else:
            segs = possession2(tab, p['r'], att['defends_low_x'], dims['length'])
            evs, dropped = events2(tab, segs, p['r'], p['v'], att, dims, ball_speed_c, turnover_ok_c)
        doc = {'schema': 'lollolfc-events/1', 'quarter': q, 'rules': {1: E.RULES, 2: RULES2, 3: RULES3}[rules], 'variant': name, 'issue': 'GitHub #42', 'params': p,
               'attack': att, 'events': evs, 'dropped_turnovers': dropped}
        OUT.mkdir(parents=True, exist_ok=True)
        (OUT / f'events-{name}-q{q}.json').write_text(json.dumps(doc, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
        res[q] = doc
    return res


def e1_items():
    items = json.loads((ROOT / 'docs/research/events-39-check-items.json').read_text(encoding='utf-8'))['items']
    marks = 'ooxoooxoo?ooo?xxxxoxooooooooxoxooooxoooo'   # 사용자 E1(12-03 21:07Z), events-39-errors.md
    return [{**it, 'mark': marks[i]} for i, it in enumerate(items) if it['type'] != 'direction']


def e1_compare(docs):
    """E1 항목마다 이 판에 같은 이벤트(쿼터·종류·팀, 시각 ±1초)가 남는지. 남은 것의 정밀도(맞음 / (맞음 + 아님))."""
    out = {}
    for it in e1_items():
        evs = docs[it['quarter']]['events']
        kept = any(e['type'] == it['type'] and e['team'] == it['team'] and abs(e['t'] - it['t']) <= MATCH_S for e in evs)
        r = out.setdefault(it['type'], {'items': 0, 'kept': 0, 'kept_o': 0, 'kept_x': 0, 'dropped_o': 0, 'dropped_x': 0})
        r['items'] += 1
        if kept:
            r['kept'] += 1
            r['kept_o'] += it['mark'] == 'o'
            r['kept_x'] += it['mark'] == 'x'
        else:
            r['dropped_o'] += it['mark'] == 'o'
            r['dropped_x'] += it['mark'] == 'x'
    for r in out.values():
        r['precision_kept'] = round(r['kept_o'] / (r['kept_o'] + r['kept_x']), 3) if r['kept_o'] + r['kept_x'] else None
    return out


def run_cmd():
    params1 = json.loads(sorted((E.AUTO).glob('events-q1.json'))[0].read_text(encoding='utf-8'))['params']
    params2 = choose_params2()
    params3 = choose_params2(speed=ball_speed_c)
    summ = {'params1': params1, 'params2': params2, 'params3': params3, 'variants': {}}
    for name in VARIANTS:
        docs = build_variant(name, params1, params2, params3)
        cnt = {q: {k: sum(e['type'] == k for e in d['events']) for k in ('pass', 'turnover', 'shot')} for q, d in docs.items()}
        summ['variants'][name] = {'counts': cnt, 'e1': e1_compare(docs), 'dropped_turnovers': {q: d['dropped_turnovers'] for q, d in docs.items()},
                                  'shot_speed_over40': sum(1 for d in docs.values() for e in d['events'] if e['type'] == 'shot' and e['speed'] > V_PHYS)}
    # A0 = 1판 재현 확인
    same = all(json.loads((E.AUTO / f'events-q{q}.json').read_text(encoding='utf-8'))['events'] == json.loads((OUT / f'events-A0-q{q}.json').read_text(encoding='utf-8'))['events'] for q in (1, 2, 3, 4))
    summ['A0_equals_app_events'] = same
    (OUT / 'summary.json').write_text(json.dumps(summ, ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps(summ, ensure_ascii=False, indent=1))


def play_window(q, t):
    """재생 구간 [t − 3, t + 3]초에서 보호 구간(300–310초, 600–610초)을 잘라 낸다(#53 지적). 이벤트는 보호 구간 밖이다."""
    a, b = max(0.0, t - 3), t + 3
    for lo, hi in ((7500 / FPS, 7750 / FPS), (15000 / FPS, 15250 / FPS)):
        if lo <= t < hi:
            return None
        if a < hi <= t:
            a = hi
        if t < lo < b:
            b = lo
    return [round(a, 2), round(b, 2)]


def check_items_cmd(no_shot=False):
    """3.3: C판에서 holdout·보호 구간·E1 ±3초 밖 슛·뺏김을 모두 넣고, 패스로 채운다(최대 12개, 합 40개 안쪽). 슛·뺏김 각각 8개 미만이면 만들지 않는다."""
    ho = E.holdout_frames()
    e1 = e1_items()
    pool = {k: [] for k in QUOTA}
    for q in (1, 2, 3, 4):
        for e in json.loads((OUT / f'events-C-q{q}.json').read_text(encoding='utf-8'))['events']:
            f = round(e['t'] * FPS)
            if E.excluded(q, f, ho) or any(it['quarter'] == q and abs(it['t'] - e['t']) <= E1_NEAR_S for it in e1):
                continue
            pool[e['type']].append({**e, 'quarter': q, 'play': play_window(q, e['t'])})
    avail = {k: len(v) for k, v in pool.items()}
    res = {'available': avail}
    if no_shot:   # 5절(PM 결정 12-05 22:53Z): 슛은 판정하지 않으므로 표본에서 뺀다
        pool['shot'] = []
    if (not no_shot and avail['shot'] < MIN_CHECK) or avail['turnover'] < MIN_CHECK:
        res['made'] = False
        (OUT / 'check-items-C.json').write_text(json.dumps(res, indent=1), encoding='utf-8')
        print('not made (shot or turnover < 8)', avail)
        return
    rng = random.Random(SEED)
    for k in pool:
        pool[k].sort(key=lambda e: (e['quarter'], e['t']))
        rng.shuffle(pool[k])
    st = pool['shot'] + pool['turnover']
    if len(st) > CHECK_MAX:   # 슛·뺏김만으로 40개가 넘으면 종류 비율대로 줄인다
        ns = round(CHECK_MAX * len(pool['shot']) / len(st))
        st = pool['shot'][:ns] + pool['turnover'][:CHECK_MAX - ns]
    items = st + pool['pass'][:min(PASS_MAX, CHECK_MAX - len(st))]
    rng.shuffle(items)
    items = [{'id': i + 1, **e} for i, e in enumerate(items)]
    doc = {'schema': 'lollolfc-events-check/1', 'seed': SEED, 'rules': RULES3, 'prefix': 'R42', 'title': '경기 이벤트 확인 #42 (2판)', 'available': avail, 'items': items}
    (E.AUTO / 'events-check-items-r42.json').write_text(json.dumps(doc, ensure_ascii=False, indent=0), encoding='utf-8')
    res.update(made=True, counts={k: sum(i['type'] == k for i in items) for k in QUOTA})
    res['no_shot'] = no_shot
    (OUT / 'check-items-C.json').write_text(json.dumps(res, indent=1), encoding='utf-8')
    print(len(items), res['counts'], 'available', avail)


if __name__ == '__main__':
    {'run': run_cmd, 'check-items': lambda: check_items_cmd('--no-shot' in sys.argv)}.get(sys.argv[1] if len(sys.argv) > 1 else '', lambda: print(__doc__))()
