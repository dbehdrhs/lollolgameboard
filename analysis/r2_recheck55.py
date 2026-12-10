"""#55 R2 다시 보기(docs/research/realtime-r2-recheck-55.md 0절): 6판 2Q 순서 처리는 그대로 두고 견줄 오프라인 맵만 #54 3판(r54c)으로 바꾼다. CPU만.

  python.exe -m analysis.r2_recheck55      # → analysis/work/issue55/r2-recheck.json
"""
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from analysis import realtime_r2 as R2, fieldline61 as L6  # noqa: E402
from analysis.fieldkp61_train import rows5  # noqa: E402

ORIG = R2.offline_map
NEW = lambda q: json.loads((ROOT / f'analysis/work/issue54/map-q{q}-r54c.json').read_text(encoding='utf-8'))


def changed(q):
    a, b = ORIG(q)['frames'], NEW(q)['frames']
    return {int(k) for k in set(a) | set(b) if (a.get(k) or {}).get('a') != (b.get(k) or {}).get('a') or (a.get(k) or {}).get('T') != (b.get(k) or {}).get('T')}


def stats(per, keep):
    acc = [p for p in per if p['i'] in keep and p['ok'] and p.get('feet')]
    feet = [d for p in acc for d in p['feet']]
    return {'frames': len(acc), 'K1_foot_m_median': round(float(np.median(feet)), 3) if feet else None,
            'K4_over3m': round(sum(np.median(p['feet']) > 3 for p in acc) / len(acc), 4) if acc else None}


def main():
    ch = {q: changed(q) for q in (1, 2, 3, 4)}
    train = rows5('train') + rows5('val')
    m1 = {q: [sum(r['q'] == q and r['i'] in ch[q] for r in train), sum(r['q'] == q for r in train)] for q in (1, 3, 4)}
    rows = L6.set_rows('eval')
    pk = {int(k): v for k, v in json.loads((L6.D / 'peaks-q2-eval-run5.json').read_text(encoding='utf-8')).items()}
    mk, thr = L6.load_masks('eval'), L6.params()['thr_px']
    per0, of0 = L6.run_seq(2, rows, mk, pk, thr)
    s0 = L6.summary(per0, of0)
    if (s0['accepted'], s0['K1_foot_m_median']) != (946, 4.583):
        raise SystemExit(f'6판 값이 다시 나오지 않는다: {s0}')
    R2.offline_map = NEW
    per1, of1 = L6.run_seq(2, rows, mk, pk, thr)
    judged = {r['i'] for r in rows if not r['sus'] and r['i'] in of0}
    both, chj = judged & of1, judged & ch[2]
    out = {'M1': {'by_q': m1, 'changed': sum(v[0] for v in m1.values()), 'total': len(train)},
           'M2': {'changed': len(chj), 'judged': len(judged)},
           'M3': {'orig_all': stats(per0, both), 'r54c_all': stats(per1, both), 'orig_changed': stats(per0, chj & of1), 'r54c_changed': stats(per1, chj & of1)},
           'changed_frames': {q: len(ch[q]) for q in ch}, 'check': {'accepted': s0['accepted'], 'K1': s0['K1_foot_m_median']}}
    d = ROOT / 'analysis/work/issue55'
    d.mkdir(exist_ok=True)
    (d / 'r2-recheck.json').write_text(json.dumps(out, indent=1), encoding='utf-8')
    print(json.dumps(out))


if __name__ == '__main__':
    main()
