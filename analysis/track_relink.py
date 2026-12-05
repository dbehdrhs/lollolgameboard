"""#53 선수 추적 잇기 (docs/research/track-relink-53.md 0절). players-q*를 읽기만 하고 대응표를 따로 쓴다.

  python3 -m analysis.track_relink export   → analysis/work/issue53/links-q*.json
  python3 -m analysis.track_relink eval     → K4·K5 (전 구간 / 홀드아웃 제외)
  python3 -m analysis.track_relink sim      → K1–K3 인공 끊기 S·D (1판)
  python3 -m analysis.track_relink sim2     → 2판: 정답 정리한 인공 끊기 1,600회 (문서 3절)
  python3 -m analysis.track_relink sample   → K6 사람 확인용 40쌍
  python3 -m analysis.track_relink export3|eval3|sim3 → 3판 규칙(문서 6절)
  python3 -m analysis.track_relink export4|eval4|sim4|sample4 → 4판(문서 9절), sample4는 사람 확인 페이지를 만든다
"""
import json
import math
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from analysis.quality_report import AUTO, FPS, SURVIVE_FRAMES, excluded_frames, load_json  # noqa: E402

OUT = ROOT / 'analysis/work/issue53'
MAX_GAP = int(3.0 * FPS)
VEL_WIN = int(1.0 * FPS)
VMAX = 7.0
PRED_S = 1.0
R0 = 1.5
H_RATIO = (0.67, 1.5)
TEAM_CONF = 0.6
TEAMS = ('team1', 'team2', 'gk', 'other')
SEED = 53
SIM_N = 200
SIM_GAP = (0.2, 3.0)
SIM_IOU = 0.1
SIM_MIN_SAMPLES = 5
# 판마다 다른 값(문서 0.2절·6절). 1판은 그대로 둔다
RULES = {1: {'rv': 2.0, 'long_margin': (2.0, 2.0), 'need_team': False},
         3: {'rv': 1.0, 'long_margin': (3.0, 3.0), 'need_team': True},
         # 참고(판정 밖, 3판 결과를 본 뒤 만듦, 문서 7.3): 팀 없는 쌍도 애매함 경쟁자로는 남기고 잇지만 않는다
         '3c': {'rv': 1.0, 'long_margin': (3.0, 3.0), 'need_team': True, 'team_competes': True},
         4: {'rv': 1.0, 'long_margin': (3.0, 3.0), 'need_team': True, 'team_competes': True}}   # 문서 9.1: 3c를 규칙으로 고정
LONG_GAP_S = 1.0


def prep(t, cols):
    """잇기에 쓰는 값만 뽑는다."""
    f, y0, y1 = cols.index('frame'), cols.index('y0'), cols.index('y1')
    gx, gy = cols.index('ground_X_m'), cols.index('ground_Y_m')
    s = t['s']
    g = [(r[f], r[gx], r[gy]) for r in s if r[gx] is not None]
    if not s or not g:
        return None
    tail = [p for p in g if p[0] >= g[-1][0] - VEL_WIN]
    vx = vy = 0.0
    if len(tail) >= 3:
        mt = sum(p[0] for p in tail) / len(tail)
        den = sum((p[0] - mt) ** 2 for p in tail)
        if den > 0:
            vx = sum((p[0] - mt) * p[1] for p in tail) / den * FPS
            vy = sum((p[0] - mt) * p[2] for p in tail) / den * FPS
            sp = math.hypot(vx, vy)
            if sp > VMAX:
                vx, vy = vx * VMAX / sp, vy * VMAX / sp
    team = t['team'] if t['team'] in TEAMS and (t.get('team_conf') or 0) >= TEAM_CONF else None
    return {'key': t['key'], 'start': t['start'], 'end': t['end'], 'first': s[0][f], 'last': s[-1][f],
            'g0': g[0], 'g1': g[-1], 'v': (vx, vy), 'h0': s[0][y1] - s[0][y0], 'h1': s[-1][y1] - s[-1][y0],
            'team': team, 'number': t.get('number')}


def compatible(a, b, v=1, need_team=None):
    """a가 끝나고 b가 시작하는 쌍: 시간·팀·번호·상자. 맞으면 (거리, 허용 반경, 공백 초)."""
    gap = b['first'] - a['last']
    if gap <= 0 or gap > MAX_GAP:
        return None
    if a['team'] and b['team'] and a['team'] != b['team']:
        return None
    if (RULES[v]['need_team'] if need_team is None else need_team) and not a['team'] and not b['team']:
        return None
    if a['number'] is not None and b['number'] is not None and a['number'] != b['number']:
        return None
    if a['h1'] <= 0 or not (H_RATIO[0] <= b['h0'] / a['h1'] <= H_RATIO[1]):
        return None
    dt = (b['g0'][0] - a['g1'][0]) / FPS
    k = min(max(dt, 0.0), PRED_S)
    px, py = a['g1'][1] + a['v'][0] * k, a['g1'][2] + a['v'][1] * k
    return math.dist((px, py), b['g0'][1:]), R0 + RULES[v]['rv'] * max(dt, 0.0), gap / FPS


def clear(d, others, gap_s=0.0, v=1):
    """다음 후보가 max(2d, d + 2 m)보다 가까우면 애매하다. 3판은 공백 > 1초면 max(3d, d + 3 m)."""
    k, m = RULES[v]['long_margin'] if gap_s > LONG_GAP_S else (2.0, 2.0)
    return all(o >= max(k * d, d + m) for o in others)


def relink(tracks, v=1):
    """tracks: prep 결과 목록 → 이은 쌍 목록. v: 규칙 판(RULES)."""
    by_first = sorted(tracks, key=lambda x: x['first'])
    firsts = [x['first'] for x in by_first]
    succ, pred = {}, {}
    import bisect
    for a in tracks:
        i = bisect.bisect_right(firsts, a['last'])
        while i < len(by_first) and by_first[i]['first'] - a['last'] <= MAX_GAP:
            b = by_first[i]
            c, blocked = compatible(a, b, v), False
            if c is None and RULES[v].get('team_competes'):
                c = compatible(a, b, v, need_team=False)
                blocked = c is not None
            if c:
                succ.setdefault(a['key'], []).append((c[0], b['key'], c, blocked))
                pred.setdefault(b['key'], []).append((c[0], a['key'], c, blocked))
            i += 1
    links = []
    for ak, cands in succ.items():
        cands.sort(key=lambda x: (x[0], x[1]))
        d, bk, (dist, r, gap), blocked = cands[0]
        if blocked or d > r or not clear(d, [x[0] for x in cands[1:]], gap, v):
            continue
        back = sorted(pred[bk], key=lambda x: (x[0], x[1]))
        if back[0][1] != ak or not clear(d, [x[0] for x in back[1:]], gap, v):
            continue
        links.append({'from': ak, 'to': bk, 'gap_s': round(gap, 2), 'd_m': round(d, 2), 'r_m': round(r, 2),
                      'next_from_m': round(cands[1][0], 2) if len(cands) > 1 else None,
                      'next_to_m': round(back[1][0], 2) if len(back) > 1 else None})
    return links


def groups(keys, links):
    """키 → 묶음 키(사슬 첫 추적)."""
    prev = {l['to']: l['from'] for l in links}
    out = {}
    for k in keys:
        r = k
        while r in prev:
            r = prev[r]
        out[k] = r
    return out


def load(q):
    p = load_json(AUTO / f'players-q{q}.json')
    return p, [x for x in (prep(t, p['columns']) for t in p['tracks']) if x]


def export(v=1):
    OUT.mkdir(parents=True, exist_ok=True)
    name = 'links' if v == 1 else f'links{v}'
    for q in (1, 2, 3, 4):
        p, tr = load(q)
        links = relink(tr, v)
        doc = {'schema': 'lollolfc-relink/1', 'quarter': q, 'issue': 'GitHub #53',
               'rule_version': v, 'note': 'EXPERIMENT: links between player tracks of players-q{q}.json (rule: docs/research/track-relink-53.md section {sec}). Original keys unchanged; group = first key of the chain.'.format(q=q, sec={1: 0, 3: 6, '3c': 7, 4: 9}[v]),
               'links': links, 'groups': {k: g for k, g in groups([t['key'] for t in p['tracks']], links).items() if k != g}}
        (OUT / f'{name}-q{q}.json').write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding='utf-8')
        print(q, 'tracks', len(p['tracks']), 'links', len(links))


def track_metrics(tracks, grp, skip):
    """묶음 기준 추적 수·8초 생존율·번호 충돌(#51 정의)."""
    span, num, team = {}, {}, {}
    for t in tracks:
        g = grp.get(t['key'], t['key'])
        a, b = span.get(g, (t['start'], t['end']))
        span[g] = (min(a, t['start']), max(b, t['end']))
        if t.get('number') is not None:
            num.setdefault(g, set()).add(t['number'])
            team[g] = t['team']
    keep = [g for g, (a, _) in span.items() if not skip(a)]
    surv = sum(1 for g in keep if span[g][1] - span[g][0] >= SURVIVE_FRAMES)
    numbered = [g for g in keep if g in num]
    clashes = sum(1 for i, a in enumerate(numbered) for b in numbered[i + 1:]
                  if team[a] == team[b] and num[a] & num[b] and span[a][0] <= span[b][1] and span[b][0] <= span[a][1])
    multi = sum(1 for g in numbered if len(num[g]) > 1)
    return {'tracks': len(keep), 'survive_8s': round(surv / len(keep), 4) if keep else None, 'number_clashes': clashes, 'groups_with_two_numbers': multi}


def evaluate(v=1):
    links_name = 'links' if v == 1 else f'links{v}'
    res = {}
    for q in (1, 2, 3, 4):
        p = load_json(AUTO / f'players-q{q}.json')
        doc = load_json(OUT / f'{links_name}-q{q}.json')
        grp = doc['groups']
        res[q] = {}
        for name, hold in (('all', False), ('excl_holdout', True)):
            skip = excluded_frames(q, hold)
            res[q][name] = {'before': track_metrics(p['tracks'], {}, skip), 'after': track_metrics(p['tracks'], grp, skip)}
        res[q]['links'] = len(doc['links'])
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / ('eval.json' if v == 1 else f'eval{v}.json')).write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding='utf-8')
    for q, r in res.items():
        a = r['all']
        print(q, 'links', r['links'], 'survive', a['before']['survive_8s'], '→', a['after']['survive_8s'],
              'tracks', a['before']['tracks'], '→', a['after']['tracks'], 'clashes', a['after']['number_clashes'],
              '| excl', r['excl_holdout']['before']['survive_8s'], '→', r['excl_holdout']['after']['survive_8s'])


def sim():
    """K1–K3: 정답을 아는 인공 끊기. S 나눔, D 지움."""
    rng = random.Random(SEED)
    out = {'S': {'right': 0, 'wrong': 0, 'missed': 0}, 'D': {'wrong': 0, 'none': 0}, 'per_q': {}, 'trials': []}
    for q in (1, 2, 3, 4):
        p = load_json(AUTO / f'players-q{q}.json')
        cols = p['columns']
        fi, ii = cols.index('frame'), cols.index('max_iou_with_other_person')
        skip = excluded_frames(q, True)
        pool = [t for t in p['tracks'] if t['end'] - t['start'] >= SURVIVE_FRAMES and len(t['s']) >= 2 * SIM_MIN_SAMPLES + 15
                and not any(skip(r[fi]) for r in t['s'])]
        picks = rng.sample(pool, min(SIM_N, len(pool)))
        base = {t['key']: t for t in p['tracks']}
        pq = {'pool': len(pool), 'S': {'right': 0, 'wrong': 0, 'missed': 0}, 'D': {'wrong': 0, 'none': 0}}
        for t in picks:
            s = t['s']
            idx = range(SIM_MIN_SAMPLES - 1, len(s) - SIM_MIN_SAMPLES - 15)
            occl = [i for i in idx if s[i][ii] > SIM_IOU]
            cut = rng.choice(occl or list(idx))
            gap = rng.uniform(*SIM_GAP)
            f0 = s[cut][fi]
            t1 = dict(t, key=t['key'] + '#a', s=s[:cut + 1], end=f0)
            rest = [r for r in s[cut + 1:] if r[fi] > f0 + gap * FPS]
            t2 = dict(t, key=t['key'] + '#b', s=rest, start=rest[0][fi])
            lo, hi = f0 - 15 * FPS, f0 + 15 * FPS
            near = [x for k, x in base.items() if k != t['key'] and x['end'] >= lo and x['start'] <= hi]
            trial = {'q': q, 'key': t['key'], 'cut': f0, 'gap_s': round(gap, 2), 'occluded': bool(occl)}
            for mode in ('S', 'D'):
                tr = [x for x in (prep(x, cols) for x in near + ([t1, t2] if mode == 'S' else [t1])) if x]
                links = relink(tr)
                a_out = [l['to'] for l in links if l['from'] == t1['key']]
                b_in = [l['from'] for l in links if l['to'] == t2['key']]
                if mode == 'S':
                    r = 'right' if a_out == [t2['key']] else 'wrong' if (a_out or b_in) else 'missed'
                else:
                    r = 'wrong' if a_out else 'none'
                trial[mode] = r
                out[mode][r] += 1
                pq[mode][r] += 1
            out['trials'].append(trial)
        out['per_q'][q] = pq
        print(q, pq)
    n = sum(out['S'].values())
    out['K1_S_wrong'] = round(out['S']['wrong'] / n, 4)
    out['K2_D_wrong'] = round(out['D']['wrong'] / n, 4)
    out['K3_S_right'] = round(out['S']['right'] / n, 4)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / 'sim.json').write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding='utf-8')
    print('trials', n, 'K1', out['K1_S_wrong'], 'K2', out['K2_D_wrong'], 'K3', out['K3_S_right'])


CLEAN_WIN = 3 * FPS
CLEAN_SPAN = FPS
CLEAN_V = 10.0
SIM2_N = 1600
SIM2_SEED = 5302
SIM2_K = (0, 14)


def jumps(t, cols, f0):
    """2판 3.1: 끊는 점 ±3초 안에서 1초 이상 떨어진 지면 표본 사이 평균 속도가 10 m/s를 넘는가."""
    fi, gx, gy = cols.index('frame'), cols.index('ground_X_m'), cols.index('ground_Y_m')
    g = [(r[fi], r[gx], r[gy]) for r in t['s'] if r[gx] is not None and abs(r[fi] - f0) <= CLEAN_WIN]
    for i, a in enumerate(g):
        b = next((x for x in g[i + 1:] if x[0] - a[0] >= CLEAN_SPAN), None)
        if b and math.dist(a[1:], b[1:]) / ((b[0] - a[0]) / FPS) > CLEAN_V:
            return True
    return False


def trial(t, cols, base, cut, rest, v=1):
    """t를 끊는 점 cut(표본 번호)까지 T1, rest(표본 목록)를 T2로 나눠 S·D 결과를 낸다."""
    fi = cols.index('frame')
    s = t['s']
    f0 = s[cut][fi]
    t1 = dict(t, key=t['key'] + '#a', s=s[:cut + 1], end=f0)
    t2 = dict(t, key=t['key'] + '#b', s=rest, start=rest[0][fi])
    lo, hi = f0 - 15 * FPS, f0 + 15 * FPS
    near = [x for k, x in base.items() if k != t['key'] and x['end'] >= lo and x['start'] <= hi]
    out = {}
    for mode in ('S', 'D'):
        tr = [x for x in (prep(x, cols) for x in near + ([t1, t2] if mode == 'S' else [t1])) if x]
        links = relink(tr, v)
        a_out = [l['to'] for l in links if l['from'] == t1['key']]
        b_in = [l['from'] for l in links if l['to'] == t2['key']]
        if mode == 'S':
            out[mode] = 'right' if a_out == [t2['key']] else 'wrong' if (a_out or b_in) else 'missed'
        else:
            out[mode] = 'wrong' if a_out else 'none'
        out[mode + '_link'] = (a_out or b_in or [None])[0]
    return out


def wilson(k, n, z=1.96):
    p = k / n
    c = (p + z * z / (2 * n)) / (1 + z * z / n)
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return [round(c - h, 4), round(c + h, 4)]


def sim2():
    """2판(문서 3절): 정답 정리한 인공 끊기 1,600회 + 1판 522회 정리 참고값."""
    rng = random.Random(SIM2_SEED)
    data, pool = {}, []
    for q in (1, 2, 3, 4):
        p = load_json(AUTO / f'players-q{q}.json')
        cols = p['columns']
        fi = cols.index('frame')
        skip = excluded_frames(q, True)
        data[q] = (cols, {t['key']: t for t in p['tracks']})
        pool += [(q, t) for t in p['tracks'] if t['end'] - t['start'] >= SURVIVE_FRAMES and len(t['s']) >= 2 * SIM_MIN_SAMPLES + 15
                 and not any(skip(r[fi]) for r in t['s'])]
    trials, excluded = [], 0
    tally = {'S': {'right': 0, 'wrong': 0, 'missed': 0}, 'D': {'wrong': 0, 'none': 0}}
    while len(trials) < SIM2_N:
        q, t = rng.choice(pool)
        cols, base = data[q]
        fi, ii = cols.index('frame'), cols.index('max_iou_with_other_person')
        s = t['s']
        idx = range(SIM_MIN_SAMPLES - 1, len(s) - SIM_MIN_SAMPLES - 15)
        occl = [i for i in idx if s[i][ii] > SIM_IOU]
        cut = rng.choice(occl or list(idx))
        k = rng.randint(*SIM2_K)
        if jumps(t, cols, s[cut][fi]):
            excluded += 1
            continue
        rest = s[cut + k + 1:]
        r = trial(t, cols, base, cut, rest)
        trials.append({'q': q, 'key': t['key'], 'cut': s[cut][fi], 'k': k, 'gap_frames': rest[0][fi] - s[cut][fi], 'occluded': bool(occl), **r})
        tally['S'][r['S']] += 1
        tally['D'][r['D']] += 1
    n = len(trials)
    res = {'seed': SIM2_SEED, 'pool_tracks': len(pool), 'pool_per_q': {q: sum(1 for x, _ in pool if x == q) for q in (1, 2, 3, 4)},
           'trials': n, 'excluded_by_clean': excluded, 'tally': tally,
           'per_q': {q: {'n': sum(1 for x in trials if x['q'] == q), 'S_wrong': sum(1 for x in trials if x['q'] == q and x['S'] == 'wrong')} for q in (1, 2, 3, 4)},
           'distinct_tracks': len({(x['q'], x['key']) for x in trials}),
           'gap_frames_not_k': sum(1 for x in trials if x['gap_frames'] != (x['k'] + 1) * 5),
           'K1_S_wrong': round(tally['S']['wrong'] / n, 4), 'K1_wilson95': wilson(tally['S']['wrong'], n),
           'K2_D_wrong': round(tally['D']['wrong'] / n, 4), 'K2_wilson95': wilson(tally['D']['wrong'], n),
           'K3_S_right': round(tally['S']['right'] / n, 4)}
    # 참고: 1판 522회에 3.1 정리만 적용(결과는 1판 sim.json 그대로)
    v1 = load_json(OUT / 'sim.json')['trials']
    kept = [x for x in v1 if not jumps(data[x['q']][1][x['key']], data[x['q']][0], x['cut'])]
    res['v1_cleaned'] = {'kept': len(kept), 'dropped': len(v1) - len(kept),
                         'S_wrong': sum(1 for x in kept if x['S'] == 'wrong'), 'D_wrong': sum(1 for x in kept if x['D'] == 'wrong'),
                         'S_right': sum(1 for x in kept if x['S'] == 'right'),
                         'dropped_S_wrong': sorted(x['key'] for x in v1 if x['S'] == 'wrong' and x not in kept)}
    (OUT / 'sim2.json').write_text(json.dumps({**res, 'trial_list': trials}, ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps(res, ensure_ascii=False))


SIM3_SEED = 5303
SIM3_G = (1, 15)   # 공백 G = 5 × (1–15) 프레임


def sim3():
    """3판(문서 6.1): 프레임 기준 공백 인공 끊기 1,600회. 3판 규칙으로 판정, 같은 표본에 1판 규칙은 참고."""
    rng = random.Random(SIM3_SEED)
    data, pool = {}, []
    for q in (1, 2, 3, 4):
        p = load_json(AUTO / f'players-q{q}.json')
        cols = p['columns']
        fi = cols.index('frame')
        skip = excluded_frames(q, True)
        data[q] = (cols, {t['key']: t for t in p['tracks']})
        pool += [(q, t) for t in p['tracks'] if t['end'] - t['start'] >= SURVIVE_FRAMES and len(t['s']) >= 2 * SIM_MIN_SAMPLES + 15
                 and not any(skip(r[fi]) for r in t['s'])]
    trials, cleaned, redrawn = [], 0, 0
    while len(trials) < SIM2_N:
        q, t = rng.choice(pool)
        cols, base = data[q]
        fi, ii = cols.index('frame'), cols.index('max_iou_with_other_person')
        s = t['s']
        idx = range(SIM_MIN_SAMPLES - 1, len(s) - SIM_MIN_SAMPLES - 15)
        occl = [i for i in idx if s[i][ii] > SIM_IOU]
        cut = rng.choice(occl or list(idx))
        g = 5 * rng.randint(*SIM3_G)
        f0 = s[cut][fi]
        j = next((i for i, r in enumerate(s) if r[fi] == f0 + g), None)
        if j is None:
            redrawn += 1
            continue
        if jumps(t, cols, f0):
            cleaned += 1
            continue
        rest = s[j:]
        r3 = trial(t, cols, base, cut, rest, 3)
        r1 = trial(t, cols, base, cut, rest, 1)
        trials.append({'q': q, 'key': t['key'], 'cut': f0, 'gap_frames': g, 'occluded': bool(occl), **r3,
                       'v1': {'S': r1['S'], 'D': r1['D']}})
    n = len(trials)

    def tally(get):
        return {'S': {k: sum(1 for x in trials if get(x)['S'] == k) for k in ('right', 'wrong', 'missed')},
                'D': {k: sum(1 for x in trials if get(x)['D'] == k) for k in ('wrong', 'none')}}
    t3, t1 = tally(lambda x: x), tally(lambda x: x['v1'])
    res = {'seed': SIM3_SEED, 'pool_tracks': len(pool), 'trials': n, 'redrawn_missing_sample': redrawn, 'excluded_by_clean': cleaned,
           'distinct_tracks': len({(x['q'], x['key']) for x in trials}),
           'per_q': {q: {'n': sum(1 for x in trials if x['q'] == q), 'S_wrong': sum(1 for x in trials if x['q'] == q and x['S'] == 'wrong')} for q in (1, 2, 3, 4)},
           'v3': t3, 'K1_S_wrong': round(t3['S']['wrong'] / n, 4), 'K1_wilson95': wilson(t3['S']['wrong'], n),
           'K2_D_wrong': round(t3['D']['wrong'] / n, 4), 'K2_wilson95': wilson(t3['D']['wrong'], n), 'K3_S_right': round(t3['S']['right'] / n, 4),
           'v1_same_trials': t1, 'v1_S_wrong': round(t1['S']['wrong'] / n, 4), 'v1_D_wrong': round(t1['D']['wrong'] / n, 4), 'v1_S_right': round(t1['S']['right'] / n, 4)}
    (OUT / 'sim3.json').write_text(json.dumps({**res, 'trial_list': trials}, ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps(res, ensure_ascii=False))


def sim3c():
    """참고(판정 밖): sim3.json의 같은 1,600회를 규칙 '3c'로 다시 돌린다."""
    d = load_json(OUT / 'sim3.json')
    data = {q: (lambda p: (p['columns'], {t['key']: t for t in p['tracks']}))(load_json(AUTO / f'players-q{q}.json')) for q in (1, 2, 3, 4)}
    tally = {'S': {'right': 0, 'wrong': 0, 'missed': 0}, 'D': {'wrong': 0, 'none': 0}}
    for x in d['trial_list']:
        cols, base = data[x['q']]
        t, fi = base[x['key']], cols.index('frame')
        s = t['s']
        cut = next(i for i, r in enumerate(s) if r[fi] == x['cut'])
        j = next(i for i, r in enumerate(s) if r[fi] == x['cut'] + x['gap_frames'])
        r = trial(t, cols, base, cut, s[j:], '3c')
        tally['S'][r['S']] += 1
        tally['D'][r['D']] += 1
    n = len(d['trial_list'])
    res = {'rule': '3c', 'trials': n, 'tally': tally, 'S_wrong': round(tally['S']['wrong'] / n, 4), 'S_wrong_wilson95': wilson(tally['S']['wrong'], n),
           'D_wrong': round(tally['D']['wrong'] / n, 4), 'S_right': round(tally['S']['right'] / n, 4)}
    (OUT / 'sim3c.json').write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps(res, ensure_ascii=False))


SIM4_SEED = 5304
SIM4_TRIES = 20
CHECK_N_PER_Q = 10
CHECK_CLIP = 2 * FPS


def sim4():
    """4판 참고 시험(문서 9.2): 1–3판 시험에 안 쓴 추적마다 끊기 1회."""
    used = set()
    for f, k in (('sim.json', 'trials'), ('sim2.json', 'trial_list'), ('sim3.json', 'trial_list')):
        used |= {(x['q'], x['key']) for x in load_json(OUT / f)[k]}
    rng = random.Random(SIM4_SEED)
    trials, dropped, pool_n = [], 0, 0
    for q in (1, 2, 3, 4):
        p = load_json(AUTO / f'players-q{q}.json')
        cols = p['columns']
        fi, ii = cols.index('frame'), cols.index('max_iou_with_other_person')
        skip = excluded_frames(q, True)
        base = {t['key']: t for t in p['tracks']}
        pool = [t for t in p['tracks'] if t['end'] - t['start'] >= SURVIVE_FRAMES and len(t['s']) >= 2 * SIM_MIN_SAMPLES + 15
                and not any(skip(r[fi]) for r in t['s']) and (q, t['key']) not in used]
        pool_n += len(pool)
        for t in pool:
            s = t['s']
            idx = range(SIM_MIN_SAMPLES - 1, len(s) - SIM_MIN_SAMPLES - 15)
            occl = [i for i in idx if s[i][ii] > SIM_IOU]
            for _ in range(SIM4_TRIES):
                cut = rng.choice(occl or list(idx))
                g = 5 * rng.randint(*SIM3_G)
                f0 = s[cut][fi]
                j = next((i for i, r in enumerate(s) if r[fi] == f0 + g), None)
                if j is not None and not jumps(t, cols, f0):
                    break
            else:
                dropped += 1
                continue
            r = trial(t, cols, base, cut, s[j:], 4)
            trials.append({'q': q, 'key': t['key'], 'cut': f0, 'gap_frames': g, 'occluded': bool(occl), **r})
    n = len(trials)
    S = {k: sum(1 for x in trials if x['S'] == k) for k in ('right', 'wrong', 'missed')}
    D = {k: sum(1 for x in trials if x['D'] == k) for k in ('wrong', 'none')}
    res = {'seed': SIM4_SEED, 'used_tracks_before': len(used), 'pool_unused': pool_n, 'dropped_no_cut': dropped, 'trials': n, 'S': S, 'D': D,
           'K1_S_wrong': round(S['wrong'] / n, 4), 'K1_wilson95': wilson(S['wrong'], n),
           'K2_D_wrong': round(D['wrong'] / n, 4), 'K2_wilson95': wilson(D['wrong'], n), 'K3_S_right': round(S['right'] / n, 4),
           'per_q': {q: sum(1 for x in trials if x['q'] == q) for q in (1, 2, 3, 4)}}
    (OUT / 'sim4.json').write_text(json.dumps({**res, 'trial_list': trials}, ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps(res, ensure_ascii=False))


def sample4():
    """K6(문서 9.3): 4판 대응표에서 쿼터마다 10쌍, 확인 페이지 analysis/work/issue53/check/index.html."""
    rng = random.Random(SIM4_SEED)
    names = {}
    for v in json.loads((ROOT / 'docs/video-inventory.json').read_text(encoding='utf-8-sig')):
        for q in (1, 2, 3, 4):
            if f' {q}Q ' in v['name']:
                names[q] = v['name']
    items = []
    for q in (1, 2, 3, 4):
        p = load_json(AUTO / f'players-q{q}.json')
        cols = p['columns']
        fi = cols.index('frame')
        box = [cols.index(c) for c in ('x0', 'y0', 'x1', 'y1')]
        tk = {t['key']: t for t in p['tracks']}
        skip = excluded_frames(q, True)
        rows = []
        for l in load_json(OUT / f'links4-q{q}.json')['links']:
            a, b = tk[l['from']], tk[l['to']]
            fa, fb = a['s'][-1][fi], b['s'][0][fi]
            if not (skip(fa) or skip(fb)):
                rows.append((l, a, b, fa, fb))
        for l, a, b, fa, fb in rng.sample(rows, CHECK_N_PER_Q):
            items.append({'q': q, 'video': names[q], 'from': l['from'], 'to': l['to'], 'end': fa, 'start': fb,
                          'gap_s': l['gap_s'], 'd_m': l['d_m'], 'pool': len(rows),
                          'a': [[r[fi]] + [r[i] for i in box] for r in a['s'] if r[fi] >= fa - CHECK_CLIP],
                          'b': [[r[fi]] + [r[i] for i in box] for r in b['s'] if r[fi] <= fb + CHECK_CLIP]})
    order = list(range(len(items)))
    rng.shuffle(order)   # 쿼터 순서대로 보이지 않게 섞는다
    items = [dict(items[i], id=k + 1) for k, i in enumerate(order)]
    (OUT / 'sample40.json').write_text(json.dumps({'seed': SIM4_SEED, 'rule': 4, 'items': items}, ensure_ascii=False, indent=1), encoding='utf-8')
    page = (ROOT / 'analysis/relink_check_template.html').read_text(encoding='utf-8')
    page = page.replace('__ITEMS__', json.dumps([{k: it[k] for k in ('id', 'q', 'video', 'end', 'start', 'a', 'b')} for it in items], ensure_ascii=False))
    (OUT / 'check').mkdir(parents=True, exist_ok=True)
    (OUT / 'check/index.html').write_text(page, encoding='utf-8')
    print('items', len(items), 'pool per q', {q: next(it['pool'] for it in items if it['q'] == q) for q in (1, 2, 3, 4)})


def sample():
    """K6: 홀드아웃·보호 구간 밖 이은 쌍에서 무작위 40개."""
    rng = random.Random(SEED)
    rows = []
    for q in (1, 2, 3, 4):
        p = load_json(AUTO / f'players-q{q}.json')
        fi = p['columns'].index('frame')
        tk = {t['key']: t for t in p['tracks']}
        skip = excluded_frames(q, True)
        for l in load_json(OUT / f'links-q{q}.json')['links']:
            a, b = tk[l['from']], tk[l['to']]
            fa, fb = a['s'][-1][fi], b['s'][0][fi]
            if skip(fa) or skip(fb):
                continue
            rows.append({'q': q, 'from': l['from'], 'to': l['to'], 'end_frame': fa, 'start_frame': fb,
                         'end_s': round(fa / FPS, 2), 'start_s': round(fb / FPS, 2), 'gap_s': l['gap_s'], 'd_m': l['d_m']})
    pick = sorted(rng.sample(rows, min(40, len(rows))), key=lambda r: (r['q'], r['end_frame']))
    for i, r in enumerate(pick, 1):
        r['id'] = i
    (OUT / 'sample40.json').write_text(json.dumps({'pool': len(rows), 'seed': SEED, 'items': pick}, ensure_ascii=False, indent=1), encoding='utf-8')
    print('pool', len(rows), 'picked', len(pick))


if __name__ == '__main__':
    {'export': export, 'eval': evaluate, 'sim': sim, 'sim2': sim2, 'sample': sample,
     'export3': lambda: export(3), 'eval3': lambda: evaluate(3), 'sim3': sim3,
     'export3c': lambda: export('3c'), 'eval3c': lambda: evaluate('3c'), 'sim3c': sim3c,
     'export4': lambda: export(4), 'eval4': lambda: evaluate(4), 'sim4': sim4, 'sample4': sample4}[sys.argv[1]]()
