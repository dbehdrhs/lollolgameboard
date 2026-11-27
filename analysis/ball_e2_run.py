"""#25 E2 실행: plan → (roidetect) → tune → final.

  plan          analysis/work/issue25/q{q}-items.json, q{q}-meta.json
                - B 가리기 구간(#22 ball_eval_mask와 같은 seed 22, 58구간): 지운 표본마다 양성 영역(예측 주변) + 음성 영역(공에서 600 px 옮김)
                - 1·2Q 대상: 관측 없는 표본 중 3초 안에 화면 관측이 있는 것(holdout 채점용. 조정에는 쓰지 않는다)
  (detect)      python3 scripts/analysis_probe.py roidetect --quarter q --wasm-files default --items analysis/work/issue25/q{q}-items.json --detect-out analysis/work/issue25/det-q{q}
  tune          B 양성·음성으로 받아들이기 매개변수 격자 비교 → tune.json (holdout 프레임 없음)
  final         정한 매개변수로 1·2Q 대상에 받아들이기 → 추적 다시 → holdout 한 번 채점(재사용 표시)
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from analysis import ball_data as D  # noqa: E402
from analysis import ball_e2 as E2  # noqa: E402
from analysis import ball_track as BT  # noqa: E402
from analysis import ball_eval_mask as M  # noqa: E402

W = E2.WORK
SHIFT = 600


def inside(p, r):
    return r['x'] <= p[0] < r['x'] + r['w'] and r['y'] <= p[1] < r['y'] + r['h']


def neg_rois(rois, truth):
    for dx, dy in ((SHIFT, 0), (-SHIFT, 0), (0, 300), (0, -300), (SHIFT, 250), (-SHIFT, -250)):
        rr = [{**r, 'id': 'n' + r['id'], 'x': r['x'] + dx, 'y': r['y'] + dy} for r in rois]
        # roiRun은 화면 안으로 옮겨 맞추므로 맞춘 뒤 위치로 검사한다
        fit = [{**r, 'x': max(0, min(1280 - r['w'], r['x'])), 'y': max(0, min(720 - r['h'], r['y']))} for r in rr]
        if not any(inside(truth, r) for r in fit) and not any(_overlap(a, b) for a in fit for b in rois):
            return fit
    return None


def _overlap(a, b):
    return not (a['x'] + a['w'] <= b['x'] or b['x'] + b['w'] <= a['x'] or a['y'] + a['h'] <= b['y'] or b['y'] + b['h'] <= a['y'])


def plan():
    wins = M.pick_windows(63, 22)
    ho = D.holdout_frames()
    per_q = {q: {'items': {}, 'meta': []} for q in (1, 2, 3, 4)}
    mos = {}
    for w in wins:
        q = w['q']
        if q not in mos:
            mos[q] = E2.motions_of(q)
        mo, persons = mos[q]
        smp = D.build(q)['samples']
        masked = [smp[k]['i'] for k in range(w['start'], w['start'] + w['len'])]
        obs = {k: v for k, v in E2.obs_pixels(q).items() if k not in set(masked)}
        keys = sorted(obs)
        for k in range(w['start'], w['start'] + w['len']):
            s = smp[k]; i = s['i']
            c = next(c for c in s['cands'] if c['k'] == s['b2t']['k'])
            pr = E2.predict(i, obs, keys, mo)
            if pr is None:
                continue
            pred, tau, ref = pr
            pos = E2.rois_for(pred, tau)
            pos = [{**r, 'x': max(0, min(1280 - r['w'], r['x'])), 'y': max(0, min(720 - r['h'], r['y']))} for r in pos]
            neg = neg_rois(pos, c['px'])
            per_q[q]['items'][i] = pos + (neg or [])
            per_q[q]['meta'].append({'kind': 'B', 'i': i, 'tau': round(tau, 2), 'pred': [round(v, 1) for v in pred], 'ref': ref, 'truth': c['px'], 'truth_size': c['size'],
                                     'pos': pos, 'neg': neg, 'win': [masked[0], masked[-1]], 'near_holdout': D.near_holdout(q, i, ho)})
    for q in (1, 2):   # holdout 채점용 대상(#22 추적 E 없음 상태 기준)
        if q not in mos:
            mos[q] = E2.motions_of(q)
        mo, persons = mos[q]
        d = D.build(q)
        st = BT.track(D.track_frames(d['samples']), d['dims'])
        obs = E2.obs_pixels(q, st)
        keys = sorted(obs)
        n = 0
        for s in d['samples']:
            i = s['i']
            if i in obs or D.protected(i) or i in per_q[q]['items']:
                continue
            pr = E2.predict(i, obs, keys, mo)
            if pr is None:
                continue
            pred, tau, ref = pr
            rois = [{**r, 'x': max(0, min(1280 - r['w'], r['x'])), 'y': max(0, min(720 - r['h'], r['y']))} for r in E2.rois_for(pred, tau)]
            if not (-20 <= pred[0] < 1300 and -20 <= pred[1] < 740):
                continue
            per_q[q]['items'][i] = rois
            per_q[q]['meta'].append({'kind': 'T', 'i': i, 'tau': round(tau, 2), 'pred': [round(v, 1) for v in pred], 'ref': ref, 'rois': rois, 'state': (st.get(i) or {}).get('st', 'no_field')})
            n += 1
        print(q, 'targets', n)
    for q, v in per_q.items():
        if not v['items']:
            continue
        items = [{'index': i, 'rois': r} for i, r in sorted(v['items'].items())]
        E2.write_items(W / f'q{q}-items.json', items)
        (W / f'q{q}-meta.json').write_text(json.dumps(v['meta']), encoding='utf-8')
        print(q, 'items', len(items), 'inferences', sum(len(x['rois']) for x in items), 'B', sum(1 for m in v['meta'] if m['kind'] == 'B'))


def load_det(q):
    p = W / f'det-q{q}' / 'detections.json'
    return {f['index']: f for f in json.loads(p.read_text(encoding='utf-8'))['frames']} if p.exists() else {}


def tune():
    """B 양성(예측 주변 영역의 후보로 공을 12 px 안에 찾음) / 음성(옮긴 영역에서 무엇이든 받아들임 = 오검출)."""
    rows = []
    for q in (1, 2, 3, 4):
        mp = W / f'q{q}-meta.json'
        if not mp.exists():
            continue
        det = load_det(q)
        _, persons = E2.motions_of(q)
        for m in json.loads(mp.read_text(encoding='utf-8')):
            if m['kind'] != 'B' or m['i'] not in det:
                continue
            cs = det[m['i']]['candidates']
            pos = [c for c in cs if any(inside(((c['bbox_px'][0] + c['bbox_px'][2]) / 2, (c['bbox_px'][1] + c['bbox_px'][3]) / 2), r) for r in m['pos'])]
            neg = [c for c in cs if m['neg'] and any(inside(((c['bbox_px'][0] + c['bbox_px'][2]) / 2, (c['bbox_px'][1] + c['bbox_px'][3]) / 2), r) for r in m['neg'])]
            # 음성의 예측 위치 = 옮긴 영역 가운데(예측이 틀린 경우 흉내)
            npred = None
            if m['neg']:
                xs = [r['x'] + r['w'] / 2 for r in m['neg']]; ys = [r['y'] + r['h'] / 2 for r in m['neg']]
                npred = (sum(xs) / len(xs), sum(ys) / len(ys))
            rows.append({'q': q, **m, 'pos_c': pos, 'neg_c': neg, 'npred': npred, 'persons': persons.get(m['i'], [])})
    grid = []
    for s_min in (0.05, 0.1, 0.15, 0.2, 0.3, 0.4, 0.5):
        for g0 in (20.0, 30.0, 45.0):
            for gv in (100.0, 150.0, 200.0, 250.0):
                a = {**E2.A, 'S_MIN': s_min, 'G0': g0, 'GV': gv}
                tp = fp_pos = fn = fp_neg = nneg = 0
                for r in rows:
                    b = E2.accept(r['pos_c'], r['pred'], r['tau'], r['ref'], r['persons'], a)
                    if b and math.dist(b['px'], r['truth']) <= 12:
                        tp += 1
                    else:
                        fn += 1
                        if b:
                            fp_pos += 1
                    if r['npred'] is not None:
                        nneg += 1
                        fp_neg += bool(E2.accept(r['neg_c'], r['npred'], r['tau'], r['ref'], r['persons'], a))
                grid.append({'S_MIN': s_min, 'G0': g0, 'GV': gv, 'recall': round(tp / max(1, tp + fn), 3), 'tp': tp, 'wrong_in_pos': fp_pos,
                             'neg_accept_rate': round(fp_neg / max(1, nneg), 3), 'neg_n': nneg})
    W.mkdir(parents=True, exist_ok=True)
    (W / 'tune.json').write_text(json.dumps({'n_pos': len(rows), 'grid': grid}, indent=1), encoding='utf-8')
    for g in sorted(grid, key=lambda g: (-g['recall'], g['neg_accept_rate']))[:12]:
        print(g)
    return rows, grid


def accepted_targets(q, a=None):
    """1·2Q 대상 표본에서 E2가 받아들인 공 {프레임: 후보}."""
    a = a or E2.A
    det = load_det(q)
    _, persons = E2.motions_of(q)
    out = {}
    for m in json.loads((W / f'q{q}-meta.json').read_text(encoding='utf-8')):
        if m['kind'] != 'T' or m['i'] not in det:
            continue
        b = E2.accept(det[m['i']]['candidates'], tuple(m['pred']), m['tau'], m['ref'], persons.get(m['i'], []), a)
        if b:
            out[m['i']] = b
    return out


def tracked_with_e2(q, acc):
    """E2 공을 B2t 자리에 넣고(경기장 좌표가 있으면) #22 추적을 다시 돌린다."""
    d = D.build(q)
    app, hdr = D.app_frames(q)
    to_board = D.mapper(q, hdr)
    cam = d['camera']
    frames = D.track_frames(d['samples'])
    for f in frames:
        b = acc.get(f['i'])
        if f['b2t'] is None and b:
            g = to_board(f['i'], b['px'])
            if g is None:
                continue
            dist = math.sqrt((g[0] - cam[0]) ** 2 + (g[1] - cam[1]) ** 2 + cam[2] ** 2)
            f['b2t'] = {'X': round(g[0], 2), 'Y': round(g[1], 2), 'conf': 'obs' if b['score'] >= 0.3 else 'low', 'px': b['px'], 'size': b['size'], 'dist': dist, 's': b['score']}
    return BT.track(frames, d['dims'])


def final():
    """holdout-v2 한 번 채점(#22에서 진단에 썼으므로 '재사용(오염 가능)'). 기준선 B2t와 같은 프레임 짝 비교."""
    from analysis import labels as L
    from analysis.ball_eval_holdout import binom_two_sided, per_frame, LABELS
    labels = {k: v for k, v in L.load_labels(LABELS, 1).items() if v['rater'] != 'dev-test'}
    base = json.loads((ROOT / 'qa/human-labels/dets-b2t.json').read_text(encoding='utf-8'))
    new, why = {}, {}
    for q in (1, 2):
        acc = accepted_targets(q)
        st = tracked_with_e2(q, acc)
        nofield = {s['i'] for s in D.build(q)['samples'] if s['b2t'] and next((c['X'] is None for c in s['cands'] if c['k'] == s['b2t']['k']), True)}
        for k, v in base.items():
            kq, f = int(k[1:].split('_')[0]), int(k.split('_')[1])
            if kq != q:
                continue
            s = st.get(f)
            if s and s['st'] == 'obs' and s.get('px'):
                new[k] = {'ball': [[s['px'][0], s['px'][1], 1.0]], 'persons': v['persons']}; why[k] = 'obs:' + str(s.get('src'))
            elif v['ball'] and (s is None or f in nofield):
                new[k] = {'ball': v['ball'], 'persons': v['persons']}; why[k] = 'b2t_passthrough'
            elif f in acc:
                new[k] = {'ball': [[acc[f]['px'][0], acc[f]['px'][1], 1.0]], 'persons': v['persons']}; why[k] = 'e2_pixel_only'
            else:
                new[k] = {'ball': [], 'persons': v['persons']}; why[k] = (s or {}).get('st', 'none')
        print(q, 'E2 accepted', len(acc))
    ext = lambda d: {(int(k[1:].split('_')[0]), int(k.split('_')[1])): {'ball': x['ball'], 'persons': x['persons']} for k, x in d.items()}
    summ = {}
    for name, d in (('b2t', base), ('new_e2', new)):
        summ[name] = {f'r{int(r)}': {k: L.score(labels, ext(d), ball_r=r)['ball'][k] for k in ('precision', 'recall', 'tp', 'fp', 'fn', 'tn')} for r in (6.0, 12.0, 20.0)}
    pb, pn = per_frame(labels, base), per_frame(labels, new)
    b = sum(1 for k in pb if pb[k]['correct'] and not pn[k]['correct']); c = sum(1 for k in pb if pn[k]['correct'] and not pb[k]['correct'])
    res = {'note': 'holdout-v2 재사용(#22에서 진단에 씀 → 오염 가능). 매개변수는 B 가리기 구간·시뮬레이션으로만 정했다.',
           'params': dict(E2.A), 'summary': summ,
           'paired': {'base_only_correct': b, 'new_only_correct': c, 'p_exact_two_sided': round(binom_two_sided(b, c), 4),
                      'fp_removed': sum(1 for k in pb if pb[k]['fp'] and not pn[k]['fp']), 'fp_added': sum(1 for k in pb if pn[k]['fp'] and not pb[k]['fp'])},
           'source_counts': {x: list(why.values()).count(x) for x in sorted(set(why.values()))}}
    (W / 'holdout-final.json').write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding='utf-8')
    (W / 'dets-new_e2.json').write_text(json.dumps(new), encoding='utf-8')
    print(json.dumps(res, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    {'plan': plan, 'tune': tune, 'final': final}[sys.argv[1]]()
