"""#53 선수 추적 잇기 (docs/research/track-relink-53.md 0절). players-q*를 읽기만 하고 대응표를 따로 쓴다.

  python3 -m analysis.track_relink export   → analysis/work/issue53/links-q*.json
  python3 -m analysis.track_relink eval     → K4·K5 (전 구간 / 홀드아웃 제외)
  python3 -m analysis.track_relink sim      → K1–K3 인공 끊기 S·D (1판)
  python3 -m analysis.track_relink sim2     → 2판: 정답 정리한 인공 끊기 1,600회 (문서 3절)
  python3 -m analysis.track_relink sample   → K6 사람 확인용 40쌍
  python3 -m analysis.track_relink export3|eval3|sim3 → 3판 규칙(문서 6절)
  python3 -m analysis.track_relink export4|eval4|sim4|sample4 → 4판(문서 9절), sample4는 사람 확인 페이지를 만든다
  one5(학습 venv) → export5 → eval5: 5판(문서 11절), app/auto-v5/tracklinks-q*.json
"""
import json
import math
import random
import sys
from collections import Counter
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


# ---- 5판(문서 11절): 앱 묶음 자료·묶음 번호·지시 따라가기 측정·약점 조건 시험 ----
LINKS5 = 4                       # 4판 대응표를 쓴다
CROWD_GAP_F, CROWD_M = 15, 3.0   # 11.4: 공백 0.6초 이하, 3 m 안
PLAY_PAD = 2 * FPS               # 확인 페이지 재생: 끊기 앞 2초, 이은 뒤 2초


def one5():
    """11.2: '1' 판독 줄무늬 거르기 결과만 저장한다. opencv가 필요해 학습 venv(CPU)로 돌린다. 영상은 읽기만 한다."""
    from analysis import player_id as P
    OUT.mkdir(parents=True, exist_ok=True)
    for q in (1, 2, 3, 4):
        res = P.one_filter(q, load_json(P.OUT / f'reads-q{q}.json')['reads'])
        (OUT / f'one-q{q}.json').write_text(json.dumps([[k, f, list(bb), ok] for (k, f, bb), ok in res.items()]), encoding='utf-8')
        print(q, 'one reads', len(res), 'passed', sum(res.values()))


def valid_reads(q):
    """#34 2판 한 장 기준을 통과한 판독, 추적 키별."""
    from analysis import player_id as P
    ok1 = {(k, f, tuple(bb)): ok for k, f, bb, ok in load_json(OUT / f'one-q{q}.json')}
    by = {}
    for r in load_json(P.OUT / f'reads-q{q}.json')['reads']:
        if P.read_valid(r, ok1.get((r['key'], r['f'], tuple(r['bb'])), False)):
            by.setdefault(r['key'], []).append(r)
    return by


def group_votes(tracks, links, by):
    """11.2: 추적 2개 이상 묶음마다 판독을 모아 vote_v2 한 번. 묶음 키 목록은 시작 순."""
    from analysis.player_id import vote_v2
    g = groups([t['key'] for t in tracks], links)
    tk = {t['key']: t for t in tracks}
    members = {}
    for t in sorted(tracks, key=lambda t: (t['start'], t['key'])):
        members.setdefault(g[t['key']], []).append(t['key'])
    out = []
    for gid, keys in members.items():
        if len(keys) < 2:
            continue
        v = vote_v2([r for k in keys for r in by.get(k, [])])
        item = {'id': gid, 'keys': keys, 'vote': v['status']}
        if v['status'] == 'estimated':
            # 6판: 번호는 이긴 번호를 읽은 추적들의 확신 팀(판독 수로 다수)에만. 확신 팀이 그와 다른 추적은 뺀다
            tm = Counter(conf_team(tk[k]) for k in keys for r in by.get(k, []) if int(r['text']) == v['number'] and conf_team(tk[k]))
            team = tm.most_common(1)[0][0] if tm else None
            item.update(number=v['number'], number_conf=v['conf'], number_votes={str(k): n for k, n in v['votes'].items()},
                        number_team=team, number_keys=[k for k in keys if team is None or conf_team(tk[k]) in (None, team)])
        out.append(item)
    return out


def conf_team(t):
    """확신 팀(team_conf ≥ TEAM_CONF인 TEAMS 값) 또는 None. 묶음 섞임 정의(12.1)와 6판 번호 거르기에 쓴다."""
    return t['team'] if t.get('team') in TEAMS and (t.get('team_conf') or 0) >= TEAM_CONF else None


def with_group_numbers(tracks, glist):
    """묶음 번호를 붙인 추적 사본(원본은 그대로). 투표가 estimated가 아닌 묶음은 원래 번호."""
    num = {k: g['number'] for g in glist if 'number' in g for k in g.get('number_keys', g['keys'])}
    return [dict(t, number=num[t['key']]) if t['key'] in num else t for t in tracks]


def number_stats(tracks, grp, skip):
    """N1: 번호 붙은 추적 수·표본 수(시작이 skip 밖인 추적, 표본도 skip 밖만)."""
    n = [t for t in tracks if t.get('number') is not None and not skip(t['start'])]
    return {'tracks_numbered': len(n), 'samples_numbered': sum(1 for t in n for r in t['s'] if not skip(r[0])),
            **{k: v for k, v in track_metrics(tracks, grp, skip).items() if k in ('number_clashes', 'groups_with_two_numbers')}}


def clash_groups(tracks, grp):
    """N2 충돌(#51 정의)에 든 묶음 키."""
    span, num, team = {}, {}, {}
    for t in tracks:
        g = grp.get(t['key'], t['key'])
        a, b = span.get(g, (t['start'], t['end']))
        span[g] = (min(a, t['start']), max(b, t['end']))
        if t.get('number') is not None:
            num.setdefault(g, set()).add(t['number'])
            team[g] = t['team']
    ks, bad = list(num), set()
    for i, a in enumerate(ks):
        for b in ks[i + 1:]:
            if team[a] == team[b] and num[a] & num[b] and span[a][0] <= span[b][1] and span[b][0] <= span[a][1]:
                bad |= {a, b}
    return bad


def sample_at(t, f, step=5):
    """app/player_core.mjs sampleAt와 같은 규칙(표본 사이 보간, 표본 간격의 두 배 넘게 비면 없음). 반환 (X, Y) 또는 None."""
    if f < t['start'] or f > t['end']:
        return None
    s = [r for r in t['s'] if r[8] is not None]
    lo = max((i for i, r in enumerate(s) if r[0] <= f), default=None)
    if lo is None:
        return None
    a, b = s[lo], s[min(lo + 1, len(s) - 1)]
    if a[0] == f or b is a:
        return (a[8], a[9]) if a[0] == f else None
    if b[0] - a[0] > step * 2:
        return (a[8], a[9]) if f - a[0] <= step else None
    w = (f - a[0]) / (b[0] - a[0])
    return a[8] + (b[8] - a[8]) * w, a[9] + (b[9] - a[9]) * w


def crowded(a, b, alive, gap_f, min_n=2):
    """11.4: 공백 ≤ 0.6초 이음에서 A 끝·B 시작 3 m 안에 A·B 아닌 같은 팀 추적이 min_n개 이상인가. alive(f) → [(추적, (X, Y))]."""
    if gap_f > CROWD_GAP_F:
        return False
    team = a['team'] if a['team'] in ('team1', 'team2') else b['team'] if b['team'] in ('team1', 'team2') else None
    if team is None:
        return False
    near = set()
    for t, f in ((a, a['s'][-1][0]), (b, b['s'][0][0])):
        p = sample_at(t, f)
        if p is None:
            continue
        for o, q in alive(f):
            if o['key'] not in (a['key'], b['key']) and o['team'] == team and math.dist(p, q) <= CROWD_M:
                near.add(o['key'])
    return len(near) >= min_n


def play_window(end, start, skip, pad=PLAY_PAD):
    """11.5: 앞 구간 [A 끝−2초, A 끝]과 뒤 구간 [B 시작, B 시작+2초]에서 제외 프레임을 잘라 낸다.
    A 끝·B 시작이 모두 제외 밖이고 공백이 3초 이하라 사이 프레임은 제외 구간(250프레임 이상)에 들 수 없다. 못 쓰는 쪽은 None."""
    bad = [f for f in range(end - pad, end + 1) if skip(f)]
    a = (bad[-1] + 1 if bad else end - pad, end)
    bad = [f for f in range(start, start + pad + 1) if skip(f)]
    b = (start, bad[0] - 1 if bad else start + pad)
    return [list(a) if a[0] <= a[1] else None, list(b) if b[0] <= b[1] else None]


def follow_time(tk, nxt, key, f0, f1):
    """11.3: [f0, f1]에서 '따라감' 프레임 수. nxt가 있으면 이은 추적이 시작하면 넘어간다."""
    n, cur = 0, key
    for f in range(f0, f1 + 1):
        while nxt and cur in nxt and tk[nxt[cur]]['start'] <= f:
            cur = nxt[cur]
        n += sample_at(tk[cur], f) is not None
    return n


def export5():
    """11.1–11.2: app/auto-v5/tracklinks-q*.json. 먼저 추적별 다시 투표가 players-q 번호와 같은지 본다."""
    from analysis.player_id import vote_v2
    rep = {}
    for q in (1, 2, 3, 4):
        p = load_json(AUTO / f'players-q{q}.json')
        tracks, by = p['tracks'], valid_reads(q)
        now = {t['key']: t['number'] for t in tracks if t.get('number') is not None}
        again = {k: v['number'] for k, v in ((k, vote_v2(r)) for k, r in by.items()) if v['status'] == 'estimated'}
        if now != again:
            raise SystemExit(f'{q}Q: per-track re-vote differs from players-q numbers: {now} vs {again}')
        links = load_json(OUT / f'links{LINKS5}-q{q}.json')['links']
        glist = group_votes(tracks, links, by)
        grp = {k: g['id'] for g in glist for k in g['keys']}
        bad = clash_groups(with_group_numbers(tracks, glist), grp)
        dropped = []
        for g in glist:
            if g['id'] in bad and 'number' in g:
                dropped.append({'id': g['id'], 'number': g['number']})
                for k in ('number', 'number_conf', 'number_votes', 'number_team', 'number_keys'):
                    g.pop(k)
        doc = {'schema': 'lollolfc-tracklinks/1', 'quarter': q, 'issue': 'GitHub #53',
               'note': 'EXPERIMENT: rule-v4 links between players-q{q}.json tracks (docs/research/track-relink-53.md 9.1) and group jersey vote v5-group (11.2). '
                       'Original track keys and numbers unchanged; a group number applies only to number_keys (v6: tracks whose confident team differs from number_team are left out). Human check K6: 2 wrong of 40.'.format(q=q),
               'next': {l['from']: l['to'] for l in links},
               'groups': [{k: g[k] for k in ('id', 'keys', 'number', 'number_conf', 'number_votes', 'number_team', 'number_keys') if k in g} for g in glist]}
        (AUTO / f'tracklinks-q{q}.json').write_text(json.dumps(doc, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
        rep[q] = {'track_numbers_match': True, 'groups': len(glist), 'group_votes': dict(sorted(Counter(g['vote'] for g in glist).items())), 'dropped_for_clash': dropped}
        print(q, rep[q])
    (OUT / 'export5.json').write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding='utf-8')


def eval5():
    """11.2 N1–N3, 11.3 S1·S2 따라감 시간, 11.4 약점 조건 시험 → analysis/work/issue53/eval5.json."""
    res = {'numbers': {}, 'follow': {}, 'crowd': {}}
    k6 = load_json(OUT / 'sample40.json')['items']
    marks = 'ooxooooooooooooooooooo?ooooooxoooooooooo'   # 10.4절 사용자 결과
    for q in (1, 2, 3, 4):
        p = load_json(AUTO / f'players-q{q}.json')
        tracks = p['tracks']
        doc = load_json(AUTO / f'tracklinks-q{q}.json')
        grp = {k: g['id'] for g in doc['groups'] for k in g['keys']}
        after = with_group_numbers(tracks, doc['groups'])
        r = {}
        for name, hold in (('all', False), ('excl_holdout', True)):
            skip = excluded_frames(q, hold)
            r[name] = {'before': number_stats(tracks, grp, skip), 'after': number_stats(after, grp, skip)}
        r['groups'] = len(doc['groups'])
        r['groups_numbered'] = sum('number' in g for g in doc['groups'])
        r['vote_conflict'] = load_json(OUT / 'export5.json')[str(q)]['group_votes'].get('unconfirmed_conflict', 0)
        res['numbers'][q] = r
        # 11.4 약점 조건
        tk = {t['key']: t for t in tracks}
        by_f = {}
        for t in tracks:
            for row in t['s']:
                by_f.setdefault(row[0], []).append(t)

        def alive(f):
            cand = {t['key']: t for d in range(-10, 11) for t in by_f.get(f + d, [])}
            return [(t, pt) for t in cand.values() if (pt := sample_at(t, f)) is not None]
        links = load_json(OUT / f'links{LINKS5}-q{q}.json')['links']
        c = {}
        for min_n in (2, 1):
            blocked = [l for l in links if crowded(tk[l['from']], tk[l['to']], alive, tk[l['to']]['s'][0][0] - tk[l['from']]['s'][-1][0], min_n)]
            bk = {(l['from'], l['to']) for l in blocked}
            keep = [l for l in links if (l['from'], l['to']) not in bk]
            surv = {}
            for name, hold in (('all', False), ('excl_holdout', True)):
                skip = excluded_frames(q, hold)
                surv[name] = {'v4': track_metrics(tracks, groups(list(tk), links), skip)['survive_8s'],
                              'with_rule': track_metrics(tracks, groups(list(tk), keep), skip)['survive_8s']}
            k6b = [(it['id'], marks[it['id'] - 1]) for it in k6 if it['q'] == q and (it['from'], it['to']) in bk]
            c[f'ge{min_n}'] = {'links': len(links), 'blocked': len(blocked), 'survive_8s': surv, 'k6_blocked': k6b}
        res['crowd'][q] = c
        if q == 1:   # 11.3 S1·S2 (tests/app_issue26_check.js와 같은 키 고르기)
            nxt = doc['next']
            ok = lambda t, f: sample_at(t, f) is not None
            f46, f55 = 46 * FPS, 55 * FPS
            s1 = sorted([t for t in tracks if t['team'] == 'team1' and ok(t, f46) and t['end'] >= f46 + 6 * FPS], key=lambda t: -t['end'])[0]
            s2 = sorted([t for t in tracks if t['team'] == 'team1' and ok(t, f55) and f55 + 2 * FPS < t['end'] < f55 + 7.5 * FPS],
                        key=lambda t: abs(t['end'] - (f55 + 5 * FPS)))[0]
            skip = excluded_frames(q, True)
            for name, t, t0, span in (('S1', s1, 46, 5), ('S2', s2, 55, 8)):
                f0, f1 = t0 * FPS, (t0 + span) * FPS
                chain, k = [t['key']], t['key']
                while k in nxt:
                    k = nxt[k]
                    chain.append(k)
                lim = next(f for f in range(f0, 4 * 60 * 60 * FPS) if skip(f))   # 첫 홀드아웃·보호 프레임
                res['follow'][name] = {'key': t['key'], 'span_s': span, 'before_s': follow_time(tk, None, t['key'], f0, f1) / FPS,
                                       'after_s': follow_time(tk, nxt, t['key'], f0, f1) / FPS, 'chain': chain,
                                       'chain_end_s': round(min(tk[chain[-1]]['end'], lim) / FPS, 2), 'first_excluded_s': lim / FPS,
                                       'after_to_excluded_s': follow_time(tk, nxt, t['key'], f0, lim - 1) / FPS,
                                       'before_to_excluded_s': follow_time(tk, None, t['key'], f0, lim - 1) / FPS}
    (OUT / 'eval5.json').write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps(res, ensure_ascii=False)[:4000])


if __name__ == '__main__':
    {'export': export, 'eval': evaluate, 'sim': sim, 'sim2': sim2, 'sample': sample,
     'export3': lambda: export(3), 'eval3': lambda: evaluate(3), 'sim3': sim3,
     'export3c': lambda: export('3c'), 'eval3c': lambda: evaluate('3c'), 'sim3c': sim3c,
     'export4': lambda: export(4), 'eval4': lambda: evaluate(4), 'sim4': sim4, 'sample4': sample4,
     'one5': one5, 'export5': export5, 'eval5': eval5}[sys.argv[1]]()
