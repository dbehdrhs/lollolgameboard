"""#52 평가 C1–C4(docs/research/ball-physics-52.md 0.3): #22 balltrack-q* ↔ 물리 후처리 balltrack-phys-q*.

  python3 -m analysis.ball_phys52_eval → analysis/work/issue52/eval-c1-c4.json

- C1–C3: analysis/quality_report의 같은 함수(track_rows_metrics)로 전 구간과 holdout 제외를 잰다.
- C4: analysis.events.build를 저장된 r·v 그대로, 공 자료만 바꿔 다시 돌린다. 먼저 원래 공 자료로 저장된 events-q*와 같은지 확인한다.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from analysis import events as E  # noqa: E402
from analysis import quality_report as Q  # noqa: E402
from analysis.ball_phys import OUT, field_head  # noqa: E402

AUTO = ROOT / 'app/auto-v5'


def shots_with_jump(evs, jumps):
    shots = [e for e in evs if e['type'] == 'shot']
    near = sum(1 for s in shots if any(abs(f / Q.FPS - s['t']) <= Q.SHOT_WIN_S for f in jumps))
    return {'shots': len(shots), 'with_jump': near}


def build_with(q, ball_doc, params):
    orig = E.load_quarter
    E.load_quarter = lambda qq: (ball_doc, *orig(qq)[1:])
    try:
        return E.build(q, params)
    finally:
        E.load_quarter = orig


def main():
    res = {'quarters': {}}
    for q in (1, 2, 3, 4):
        ym, shift = field_head(q)
        base_path, phys_path = AUTO / f'balltrack-q{q}.json', OUT / f'balltrack-phys-q{q}.json'
        row = {}
        for mode in ('all', 'dev'):
            skip = Q.excluded_frames(q, mode == 'dev')
            b, bj = Q.track_rows_metrics(base_path, ym, shift, skip)
            p, pj = Q.track_rows_metrics(phys_path, ym, shift, skip)
            keep = ('obs', 'est', 'unknown', 'jumps_over_40', 'longest_unknown_s')
            row[mode] = {'base': {k: b[k] for k in keep}, 'phys': {k: p[k] for k in keep}}
        stored = json.loads((AUTO / f'events-q{q}.json').read_text(encoding='utf-8'))
        params = stored['params']
        base_doc = json.loads(base_path.read_text(encoding='utf-8'))
        phys_doc = json.loads(phys_path.read_text(encoding='utf-8'))
        again = build_with(q, base_doc, params)
        reproduced = again['events'] == stored['events']
        new = build_with(q, phys_doc, params)
        _, bj_all = Q.track_rows_metrics(base_path, ym, shift, Q.excluded_frames(q, False))
        _, pj_all = Q.track_rows_metrics(phys_path, ym, shift, Q.excluded_frames(q, False))
        row['events'] = {'reproduced_stored': reproduced,
                         'base': {**stored['summary']['events'], **shots_with_jump(stored['events'], bj_all)},
                         'phys': {**new['summary']['events'], **shots_with_jump(new['events'], pj_all)}}
        row['changes'] = phys_doc['changes52']
        res['quarters'][q] = row
    tot = lambda key, mode: sum(res['quarters'][q][mode][key]['jumps_over_40'] for q in (1, 2, 3, 4))
    res['C1'] = {m: {'base': tot('base', m), 'phys': tot('phys', m), 'reduction': round(1 - tot('phys', m) / tot('base', m), 3)} for m in ('all', 'dev')}
    res['C2_unknown_pp'] = {m: {q: round(100 * (res['quarters'][q][m]['phys']['unknown'] - res['quarters'][q][m]['base']['unknown']), 2) for q in (1, 2, 3, 4)} for m in ('all', 'dev')}
    res['C3_obs_pp'] = {m: {q: round(100 * (res['quarters'][q][m]['phys']['obs'] - res['quarters'][q][m]['base']['obs']), 2) for q in (1, 2, 3, 4)} for m in ('all', 'dev')}
    out = OUT / 'eval-c1-c4.json'
    out.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps({k: res[k] for k in ('C1', 'C2_unknown_pp', 'C3_obs_pp')}, ensure_ascii=False))
    for q in (1, 2, 3, 4):
        print(q, json.dumps(res['quarters'][q]['events'], ensure_ascii=False))


if __name__ == '__main__':
    main()
