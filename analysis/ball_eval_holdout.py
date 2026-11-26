"""#22 holdout-v2(사람 정답 100장) 최종 채점: 기존 B2t(앱 기본)와 새 추적(관측 obs만, E 없음/있음)을 같은 프레임 짝으로 비교한다.

- 기준선 검출 = qa/human-labels/dets-b2t.json(reviewer가 만든 B2t 묶음, obs 1.0·low 0.5 → 둘 다 표시되는 공).
- 새 추적 = 그 프레임 상태가 obs일 때 고른 후보의 화면 점(px). est·unknown은 공 검출로 세지 않는다(추정은 검출이 아님).
  앱에 내보내지 않은 프레임, 또는 B2t 공 후보에 경기장 좌표가 없는 프레임(지평선 위·대응 실패)은 새 추적이 판단할 수 없으므로 B2t 공을 그대로 쓴다
  (앱 작전판에도 그 공은 원래 그려지지 않는다).
- 채점은 analysis/labels.py score()와 같다(공 점수 ≥0.3, 반경 12 px, 보이는 공만 정답, 불확실 제외). 반경 6·20 px도 함께 낸다.
- 짝 비교: 보이는 공 프레임에서 맞음이 바뀐 프레임 수(기준만 맞음 b, 새것만 맞음 c), 정확 이항 양측 p.
holdout은 매개변수 조정에 쓰지 않았다(이 스크립트는 마지막 채점만 한다). 정답 파일은 읽기만 한다.
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from analysis import labels as L  # noqa: E402
from analysis import ball_e as E  # noqa: E402
from analysis import ball_track as BT  # noqa: E402

LABELS = ROOT / 'analysis/work/labels'
OUT = ROOT / 'analysis/work/issue22/holdout'


def binom_two_sided(b, c):
    n, k = b + c, min(b, c)
    if n == 0:
        return 1.0
    p = sum(math.comb(n, i) for i in range(0, k + 1)) / 2 ** n
    return min(1.0, 2 * p)


def new_dets(base, use_e):
    from analysis import ball_data as D
    out = {}
    for q in sorted({int(k[1:].split('_')[0]) for k in base}):
        frames, dims = E.frames_with_e(q, None if use_e else {})
        st = BT.track(frames, dims)
        # B2t 공 후보에 경기장 좌표가 없는 표본(지평선 위·대응 실패): 새 추적이 판단할 수 없으므로 B2t 공을 그대로 둔다
        nofield = {s['i'] for s in D.build(q)['samples'] if s['b2t'] and next((c['X'] is None for c in s['cands'] if c['k'] == s['b2t']['k']), True)}
        for k, v in base.items():
            kq, f = int(k[1:].split('_')[0]), int(k.split('_')[1])
            if kq != q:
                continue
            s = st.get(f)
            if s is None:   # 앱에 내보내지 않은 프레임(경기장 좌표 없음): 새 추적은 판단하지 않으므로 B2t 공을 그대로 둔다
                out[k] = {'ball': v['ball'], 'persons': v['persons'], 'state': {'st': 'no_field', 'why': None, 'src': 'b2t_passthrough'}}
                continue
            if s['st'] != 'obs' and f in nofield:
                out[k] = {'ball': v['ball'], 'persons': v['persons'], 'state': {'st': 'no_field', 'why': 'b2t_without_field_coords', 'src': 'b2t_passthrough'}}
                continue
            ball = [[s['px'][0], s['px'][1], 1.0]] if s['st'] == 'obs' and s.get('px') else []
            out[k] = {'ball': ball, 'persons': v['persons'], 'state': None if not s else {x: s.get(x) for x in ('st', 'why', 'src')}}
    return out


def per_frame(labels, dets, r=12.0):
    res = {}
    for key, lab in labels.items():
        if lab['status'] != 'done':
            continue
        k = f'q{key[0]}_{key[1]:06d}'
        if k not in dets:
            continue
        st, xy, _, _ = L.truth_of(lab)
        bp = [c for c in dets[k]['ball'] if c[2] >= 0.3]
        bp = max(bp, key=lambda c: c[2]) if bp else None
        res[k] = {'truth': st, 'pred': bp is not None, 'correct': bool(st == 'visible' and bp and math.dist(bp[:2], xy) <= r), 'fp': bool(bp and not (st == 'visible' and math.dist(bp[:2], xy) <= r) and st != 'uncertain')}
    return res


def main():
    labels = {k: v for k, v in L.load_labels(LABELS, 1).items() if v['rater'] != 'dev-test'}
    base = json.loads((ROOT / 'qa/human-labels/dets-b2t.json').read_text(encoding='utf-8'))
    OUT.mkdir(parents=True, exist_ok=True)
    variants = {'b2t': base, 'new_noE': new_dets(base, False), 'new_E': new_dets(base, True)}
    for name, d in variants.items():
        (OUT / f'dets-{name}.json').write_text(json.dumps(d), encoding='utf-8')
    ext = lambda d: {(int(k[1:].split('_')[0]), int(k.split('_')[1])): {'ball': v['ball'], 'persons': v['persons']} for k, v in d.items()}
    summary = {}
    for name, d in variants.items():
        summary[name] = {}
        for r in (6.0, 12.0, 20.0):
            s = L.score(labels, ext(d), ball_r=r)['ball']
            summary[name][f'r{int(r)}'] = {k: s[k] for k in ('precision', 'recall', 'tp', 'fp', 'fn', 'tn', 'uncertain_frames', 'uncertain_with_pred')}
    pf = {name: per_frame(labels, d) for name, d in variants.items()}
    pairs = {}
    for name in ('new_noE', 'new_E'):
        b = sum(1 for k in pf['b2t'] if pf['b2t'][k]['correct'] and not pf[name][k]['correct'])
        c = sum(1 for k in pf['b2t'] if pf[name][k]['correct'] and not pf['b2t'][k]['correct'])
        fpb = sum(1 for k in pf['b2t'] if pf['b2t'][k]['fp'] and not pf[name][k]['fp'])
        fpc = sum(1 for k in pf['b2t'] if pf[name][k]['fp'] and not pf['b2t'][k]['fp'])
        pairs[name] = {'base_only_correct': b, 'new_only_correct': c, 'p_exact_two_sided': round(binom_two_sided(b, c), 4),
                       'fp_removed': fpb, 'fp_added': fpc,
                       'changed_frames': sorted(k for k in pf['b2t'] if pf['b2t'][k]['correct'] != pf[name][k]['correct'] or pf['b2t'][k]['fp'] != pf[name][k]['fp'])}
    states = {}
    for k, v in variants['new_E'].items():
        s = v.get('state') or {}
        states[s.get('st') or 'none'] = states.get(s.get('st') or 'none', 0) + 1
    res = {'summary': summary, 'paired_vs_b2t': pairs, 'new_E_states_at_holdout': states, 'params': dict(BT.P)}
    (OUT / 'result.json').write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps({'summary': summary, 'pairs': {k: {x: y for x, y in v.items() if x != 'changed_frames'} for k, v in pairs.items()}, 'states': states}, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
