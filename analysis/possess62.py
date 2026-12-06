"""#62 공 소유자·팀 배정 진단(docs/research/possess-62.md). 원 자료는 읽기만 한다. 결과는 analysis/work/issue62/(git 밖).

  python3 -m analysis.possess62 diag      # R42 뺏김마다 앞·뒤 소유 조각의 추적·팀·team_conf·공 거리·경합 → diag.json
  python3 -m analysis.possess62 metrics   # 사람 정답 없는 자동 지표(묶음 팀 일관성, 쿼터별 팀 비율, gk·other 후보) → metrics.json
"""
import json
import math
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from analysis import events as E  # noqa: E402
from analysis import events42 as X  # noqa: E402

OUT = ROOT / 'analysis/work/issue62'
ITEMS = E.AUTO / 'events-check-items-r42.json'
R42 = 'oxo?oxxoxxooxxoooo?xoooxo'   # 사용자 결과 #42 12-06 02:39Z
CONF = 0.6                          # #53 conf_team과 같은 확신 문턱


def mmss(t):
    return f'{int(t // 60)}분 {t % 60:.1f}초'


def raw_keys(q):
    """(프레임, X, Y) → 원 추적 키. 묶음 키로 바뀐 표에서 원 추적을 되찾는다."""
    _, players, _ = E.load_quarter(q)
    out = {}
    for t in players['tracks']:
        for s in t['s']:
            if s[6] is not None and s[7] is not None:
                out[(s[0], s[6], s[7])] = (t, s)
    return out


def at(tab, f, key, raw):
    """프레임 f에서 키 key 선수와 공의 관계."""
    s = tab[f]
    bx, by = s['b'][1], s['b'][2]
    me = [p for p in s['p'] if p[0] == key]
    if not me:
        return None
    k, team, px, py, conf = me[0]
    t, rs = raw.get((f, px, py), ({}, None))
    d = math.hypot(px - bx, py - by)
    others = sorted((math.hypot(Xo - bx, Yo - by), ko, tm) for ko, tm, Xo, Yo, _ in s['p'] if ko != key)
    return {'group': k, 'track': t.get('key'), 'team': team, 'team_guess': t.get('team_guess'), 'team_conf': round(conf, 2),
            'd_ball': round(d, 2), 'second': [round(others[0][0], 2), others[0][2]] if others else None,
            'ball_state': s['b'][0], 'sus': s['sus'], 'frame': f, 'bbox_px': [round(v) for v in rs[1:5]] if rs else None}


def diag_cmd():
    items = json.loads(ITEMS.read_text(encoding='utf-8'))['items']
    summ = json.loads((ROOT / 'analysis/work/issue42/summary.json').read_text(encoding='utf-8'))
    p = summ['params3']
    cache, rows = {}, []
    for i, it in enumerate(items):
        if it['type'] != 'turnover':
            continue
        q = it['quarter']
        if q not in cache:
            ball, players, dims = X.load_quarter(q, 'b52', True)
            tab = E.sample_table(ball, players)
            att = E.attack(tab)
            segs = X.possession2(tab, p['r'], att['defends_low_x'], dims['length'])
            groups = json.loads((E.AUTO / f'tracklinks-q{q}.json').read_text(encoding='utf-8'))['groups']
            cache[q] = (tab, segs, raw_keys(q), {g['id']: g['keys'] for g in groups})
        tab, segs, raw, gkeys = cache[q]
        k = next(j for j, b in enumerate(segs) if b['key'] == it['to'] and round(b['f0'] / X.FPS, 2) == it['t'])
        a, b = segs[k - 1], segs[k]
        lost_near = min((math.hypot(Xo - tab[b['f0']]['b'][1], Yo - tab[b['f0']]['b'][2]) for _, tm, Xo, Yo, _ in tab[b['f0']]['p'] if tm == a['raw_team']), default=None)
        rows.append({'id': it['id'], 'mark': R42[i], 'quarter': q, 't': it['t'], 'mmss': mmss(it['t']), 'ball': it['ball'],
                     'lost': it['lost'], 'team': it['team'],
                     'a': {**at(tab, a['f1'], a['key'], raw), 't0': round(a['f0'] / X.FPS, 1), 't1': round(a['f1'] / X.FPS, 1), 'n': a['n'],
                           'group_keys': gkeys.get(a['key'], [a['key']])},
                     'b': {**at(tab, b['f0'], b['key'], raw), 't0': round(b['f0'] / X.FPS, 1), 't1': round(b['f1'] / X.FPS, 1), 'n': b['n'],
                           'group_keys': gkeys.get(b['key'], [b['key']])},
                     'gap_s': round((b['f0'] - a['f1']) / X.FPS, 1),
                     'lost_team_nearest_at_b': round(lost_near, 2) if lost_near is not None else None})
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / 'diag.json').write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding='utf-8')
    for r in rows:
        a, b = r['a'], r['b']
        print(r['id'], r['mark'], f"{r['quarter']}Q {r['t']}({r['mmss']})", r['ball'], 'gap', r['gap_s'],
              '| A', a['track'], a['team'], a['team_conf'], 'd', a['d_ball'], 'n', a['n'], 'g', len(a['group_keys']), '2nd', a['second'],
              '| B', b['track'], b['team'], b['team_conf'], 'd', b['d_ball'], 'n', b['n'], 'g', len(b['group_keys']), '2nd', b['second'],
              'lostnear', r['lost_team_nearest_at_b'])


def metrics_cmd():
    """사람 정답 없는 지표. 모든 쿼터, 추적 표본 단위."""
    ho = E.holdout_frames()
    out = {}
    for q in (1, 2, 3, 4):
        _, players, dims = E.load_quarter(q)
        groups = json.loads((E.AUTO / f'tracklinks-q{q}.json').read_text(encoding='utf-8'))['groups']
        L = dims['length']
        by_key = {t['key']: t for t in players['tracks']}
        n_s = lambda t: sum(1 for s in t['s'] if not E.excluded(q, s[0], ho))
        share = Counter()
        for t in players['tracks']:
            share[t['team']] += n_s(t)
        tot = sum(share.values())
        # 묶음 팀 일관성: 확신 팀(team1/team2, conf ≥ 0.6) 표본 다수와 다른 확신 표본 비율
        mixed, cons_n, cons_bad = 0, 0, 0
        for g in groups:
            c = Counter()
            for k in g['keys']:
                t = by_key.get(k)
                if t and t['team'] in ('team1', 'team2') and (t.get('team_conf') or 0) >= CONF:
                    c[t['team']] += n_s(t)
            if len(c) > 1:
                mixed += 1
            if c:
                cons_n += sum(c.values())
                cons_bad += sum(c.values()) - max(c.values())
        # gk 후보가 양쪽 페널티 구역(골라인에서 16.5 m) 밖에 있는 표본, team1/team2인데 확신 낮은 표본
        gk_out = sum(1 for t in players['tracks'] if t['team'] == 'gk' for s in t['s']
                     if not E.excluded(q, s[0], ho) and s[6] is not None and 16.5 < s[6] < L - 16.5)
        gk_all = share['gk']
        low = sum(n_s(t) for t in players['tracks'] if t['team'] in ('team1', 'team2') and (t.get('team_conf') or 0) < CONF)
        # 프레임마다 team1·team2 선수 수
        per_f = defaultdict(Counter)
        for t in players['tracks']:
            for s in t['s']:
                if not E.excluded(q, s[0], ho):
                    per_f[s[0]][t['team']] += 1
        n1 = sum(c['team1'] for c in per_f.values()) / max(len(per_f), 1)
        n2 = sum(c['team2'] for c in per_f.values()) / max(len(per_f), 1)
        out[q] = {'samples': tot, 'team_share': {k: round(v / tot, 3) for k, v in sorted(share.items())},
                  'groups': len(groups), 'groups_mixed_team': mixed,
                  'group_conflict_share': round(cons_bad / cons_n, 4) if cons_n else None,
                  'gk_samples': gk_all, 'gk_outside_box': gk_out,
                  'team12_lowconf_share': round(low / tot, 3),
                  'per_frame_team1': round(n1, 2), 'per_frame_team2': round(n2, 2)}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / 'metrics.json').write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps(out, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    {'diag': diag_cmd, 'metrics': metrics_cmd}[sys.argv[1]]()
