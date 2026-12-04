"""#45 먼 영역 확대 검출(타일) 1판, 공 쪽 WSL 단계. 규칙은 docs/research/far-tile-detect-45.md 0절(측정 전에 고정).

venv 단계(analysis/far_tile45.py)가 낸 먼 타일 후보(analysis/work/issue45/far-q{q}-cands.json)를 #25 4단계 화면 전체 후보(ff-q{q}-cands.json, 12칸)와
8 px 안 중복 하나로 합친 뒤, #25 4단계(ball_ft.export4)와 같은 규칙(영역 안 0.15, 영역 밖 ff-valid 하한, 경기장 안 2 m, 앞뒤 0.2초 이어짐)으로 추적한다.
기존 자료(app/auto-v5/*, analysis/work/issue25/*)는 바꾸지 않는다. 결과는 analysis/work/issue45/.

  python3 -m analysis.ball_far45 export     # balltrack-far-q{q}.json + export.json
  python3 -m analysis.ball_far45 bmask      # B 가리기 시험(B 4회째 재사용) → bmask.json
  python3 -m analysis.ball_far45 metrics    # 세 자료(base, ft, far)의 '모름' 비율·공 튐 수 → metrics.json
  python3 -m analysis.ball_far45 events     # #39 규칙을 far 공 자료로 다시 돌려 E1 40항목 비교(참고) → events-far-q{q}.json, events-e1.json
  python3 -m analysis.ball_far45 pick40     # 먼 타일 때문에 새로 생긴 실측 표본 무작위 40개(seed 4545) → pick40.json
"""
from __future__ import annotations

import json
import math
import random
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from analysis import ball_data as D  # noqa: E402
from analysis import ball_ft as BF  # noqa: E402
from analysis import ball_track as BT  # noqa: E402

W45 = ROOT / 'analysis/work/issue45'
AUTO = ROOT / 'app/auto-v5'
QS = (1, 2, 3, 4)
JUMP_MS = 40.0   # #22 ballMaxSpeed
E1 = 'ooxoooxoo?ooo?xxxxoxooooooooxoxooooxoooo'


def merged_raw(q, use_far=True):
    """{프레임: [{score, px, size, far}]}: 12칸 후보 + 먼 타일 후보, 점수 순으로 8 px 안 하나"""
    base = json.loads((BF.W / f'ff-q{q}-cands.json').read_text(encoding='utf-8'))
    far = json.loads((W45 / f'far-q{q}-cands.json').read_text(encoding='utf-8')) if use_far else {}
    out = {}
    for k in set(base) | set(far):
        cs = sorted([{**c, 'far': False} for c in base.get(k, [])] + [{**c, 'far': True} for c in far.get(k, [])], key=lambda c: -c['score'])
        keep = []
        for c in cs:
            if all(math.dist(c['px'], o['px']) > 8 for o in keep):
                keep.append(c)
        out[k] = keep
    return out


def ff_load_merged(q, use_far=True):
    _, hdr = D.app_frames(q)
    to_board = D.mapper(q, hdr)
    out = {}
    for k, cs in merged_raw(q, use_far).items():
        i = int(k); lst = []
        for c in cs:
            g = to_board(i, tuple(c['px']))
            lst.append({**c, 'px': tuple(c['px']), 'X': None if g is None else g[0], 'Y': None if g is None else g[1]})
        out[i] = lst
    return out


def build(q, use_far=True):
    """ball_ft.export4와 같은 계산(출력 위치만 다름). 반환: rows, new(영역 밖 새 관측), 통계"""
    out_thr = json.loads((BF.W / 'ff-valid.json').read_text(encoding='utf-8'))['out_thr']
    acc = BF.accepted(q, 0.15)
    tg = {t['i']: t for t in json.loads((BF.W / f'q{q}-targets.json').read_text(encoding='utf-8'))}
    d = D.build(q)
    accff = BF.ff_accept(ff_load_merged(q, use_far), d['dims'], out_thr)
    st0 = BT.track(D.track_frames(d['samples']), d['dims'])
    new = {}
    for i, cs in accff.items():
        if i in acc or (st0.get(i) or {}).get('st') == 'obs' or D.protected(i):
            continue
        c = BF.ff_out_of_region(accff, i, (tg.get(i) or {}).get('rois'))
        if c:
            new[i] = {'score': c['score'], 'px': c['px'], 'size': c['size'], 'new': True, 'far': c.get('far', False)}
    st, _, added, frames = BF.tracked(q, {**new, **acc})
    src = {f['i']: ('ftnew' if f['i'] in new else 'ft') for f in frames if f['b2t'] and f['b2t'].get('src_ft')}
    rows = []
    for i in sorted(st):
        s = st[i]
        if s['st'] == 'unknown':
            rows.append([i, 2, None, None, None, s.get('why') or 'lost', None])
        elif s['st'] == 'est':
            rows.append([i, 1, s['X'], s['Y'], s['r'], s.get('why') or 'gap', None])
        else:
            tag = src[i] if i in src and str(s.get('src', '')).startswith('b2t') else (s.get('src') or '')
            if tag == 'ftnew' and new.get(i, {}).get('far'):
                tag = 'farnew'
            rows.append([i, 0, s['X'], s['Y'], 0, tag, round(s.get('s') or 0, 3)])
    return rows, new, {'out_thr': out_thr, 'in_region': len(acc), 'new': len(new), 'new_from_far': sum(1 for v in new.values() if v['far']), 'added': added}


def export():
    W45.mkdir(parents=True, exist_ok=True)
    rep = {}
    for q in QS:
        t0 = time.time()
        rows, new, st = build(q)
        doc = {'schema': 'lollolfc-ball-track/1', 'quarter': q, 'generated': time.strftime('%Y-%m-%d'), 'issue': 'GitHub #45 (far-area tile zoom, v1)',
               'label': 'EXPERIMENT: #25 stage-4 ball tracking + far-area 2x tile detections (6 tiles of 280 px -> 560). obs src "farnew" = new observation from a far-tile detection',
               'rule': 'docs/research/far-tile-detect-45.md section 0 (same acceptance as balltrack-ft-q*.json, thresholds not re-tuned)',
               'params': dict(BT.P), **st, 'columns': ['frame', 'state(0 obs,1 est,2 unknown)', 'X', 'Y', 'radius_m', 'reason/src', 'score'], 'rows': rows}
        (W45 / f'balltrack-far-q{q}.json').write_text(json.dumps(doc, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
        (W45 / f'far-q{q}-new.json').write_text(json.dumps({str(k): v for k, v in new.items()}), encoding='utf-8')
        c = Counter(r[1] for r in rows)
        rep[q] = {**st, 'obs': c[0], 'est': c[1], 'unknown': c[2], 'farnew_obs': sum(1 for r in rows if r[1] == 0 and r[5] == 'farnew'), 'sec': round(time.time() - t0)}
        print(q, rep[q], flush=True)
    (W45 / 'export.json').write_text(json.dumps(rep, indent=1), encoding='utf-8')


def bmask():
    """ball_ft.ffB와 같은 계산(B 4회째 재사용), 화면 전체 후보에 먼 타일 후보를 더함"""
    thr = json.loads((BF.W / 'ff-valid.json').read_text(encoding='utf-8'))['out_thr']
    rows = json.loads((BF.W / 'b-inregion.json').read_text(encoding='utf-8'))
    bm = {(m['q'], m['i']): m for m in json.loads(BF.B_META.read_text(encoding='utf-8'))}
    res = {}
    for name, use_far in (('stage4', False), ('far', True)):
        acc = {q: BF.ff_accept(ff_load_merged(q, use_far), D.build(q)['dims'], thr) for q in QS}
        tp = tp_out = wrong = 0
        for r in rows:
            m = bm[(r['q'], r['i'])]
            if r['pos_ok']:
                tp += 1
            elif r['pos'] is None:
                c = BF.ff_out_of_region(acc[r['q']], r['i'], m['pos'])
                if c and math.dist(c['px'], r['truth']) <= BF.MATCH_PX:
                    tp += 1; tp_out += 1
            if any(math.dist(c['px'], r['truth']) > BF.MATCH_PX for c in acc[r['q']].get(r['i'], [])[:1]):
                wrong += 1
        res[name] = {'n': len(rows), 'recall': round(tp / len(rows), 3), 'tp': tp, 'tp_out_region': tp_out, 'out_wrong_frame_rate': round(wrong / len(rows), 3), 'out_wrong_frames': wrong}
    res['note'] = 'B 4회째 재사용(#45). stage4 = #25 ff-B.json 다시 계산(같아야 함), far = 먼 타일 후보 더함. 하한·조건은 바꾸지 않음'
    (W45 / 'bmask.json').write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps(res, ensure_ascii=False))


def _rows(kind, q):
    p = {'base': AUTO / f'balltrack-q{q}.json', 'ft': AUTO / f'balltrack-ft-q{q}.json', 'far': W45 / f'balltrack-far-q{q}.json'}[kind]
    return json.loads(p.read_text(encoding='utf-8'))['rows']


def metrics():
    out = {}
    for kind in ('base', 'ft', 'far'):
        out[kind] = {}
        for q in QS:
            rows = [r for r in _rows(kind, q) if not D.protected(r[0])]
            c = Counter(r[1] for r in rows)
            obs = [r for r in rows if r[1] == 0]
            jumps = sum(1 for a, b in zip(obs, obs[1:]) if b[0] - a[0] == 5 and math.dist((a[2], a[3]), (b[2], b[3])) / 0.2 > JUMP_MS)
            out[kind][q] = {'n': len(rows), 'unknown_pct': round(100 * c[2] / len(rows), 1), 'est_pct': round(100 * c[1] / len(rows), 1), 'obs_pct': round(100 * c[0] / len(rows), 1), 'jumps': jumps}
    (W45 / 'metrics.json').write_text(json.dumps(out, indent=1), encoding='utf-8')
    for kind in out:
        print(kind, {q: (v['unknown_pct'], v['obs_pct'], v['jumps']) for q, v in out[kind].items()})


def events():
    from analysis import events as EV
    orig = EV.load_quarter

    def load_far(q):
        ball, players, dims = orig(q)
        return json.loads((W45 / f'balltrack-far-q{q}.json').read_text(encoding='utf-8')), players, dims
    params = json.loads((AUTO / 'events-q1.json').read_text(encoding='utf-8'))['params']
    EV.load_quarter = load_far
    docs = {}
    for q in QS:
        docs[q] = EV.build(q, params)
        (W45 / f'events-far-q{q}.json').write_text(json.dumps(docs[q], ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
    EV.load_quarter = orig
    items = json.loads((ROOT / 'docs/research/events-39-check-items.json').read_text(encoding='utf-8'))['items']
    res, tally = [], Counter()
    for it, mark in zip(items, E1):
        if it['type'] == 'direction':
            continue
        q, t, k = it['quarter'], it['t'], it['type']
        kept = any(e['type'] == k and abs(e['t'] - t) <= 1.0 for e in docs[q]['events'])
        res.append({'id': it['id'], 'q': q, 't': t, 'type': k, 'e1': mark, 'kept': kept}); tally[(mark, kept)] += 1
    summ = {'by_mark': {m: {'kept': tally[(m, True)], 'dropped': tally[(m, False)]} for m in 'ox?'},
            'counts': {q: dict(Counter(e['type'] for e in docs[q]['events'])) for q in QS},
            'counts_orig': {q: dict(Counter(e['type'] for e in json.loads((AUTO / f'events-q{q}.json').read_text(encoding='utf-8'))['events'])) for q in QS}}
    (W45 / 'events-e1.json').write_text(json.dumps({'summary': summ, 'items': res}, ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps(summ, ensure_ascii=False))


def pick40(seed=4545, n=40):
    pool = []
    for q in QS:
        for r in json.loads((W45 / f'balltrack-far-q{q}.json').read_text(encoding='utf-8'))['rows']:
            if r[1] == 0 and r[5] == 'farnew':
                pool.append((q, r[0]))
    new = {q: json.loads((W45 / f'far-q{q}-new.json').read_text(encoding='utf-8')) for q in QS}
    rng = random.Random(seed); rng.shuffle(pool)
    items = [{'id': k + 1, 'q': q, 'frame': i, 't': round(i / 25, 2), 'px': new[q][str(i)]['px'], 'score': new[q][str(i)]['score'], 'size': new[q][str(i)]['size']} for k, (q, i) in enumerate(pool[:n])]
    doc = json.dumps({'schema': 'lollolfc-far-check/1', 'seed': seed, 'pool': len(pool), 'items': items}, ensure_ascii=False, indent=1)
    (W45 / 'pick40.json').write_text(doc, encoding='utf-8')
    # PM 결정(12-04): 공 1판은 채택하지 않아 확인 페이지를 쓰지 않는다. 라이브에 연결된 app/auto-v5에는 쓰지 않는다(쓰지 않는 페이지는 analysis/work/issue45/check/ball-unused/)
    print('pool', len(pool), 'picked', len(items))


if __name__ == '__main__':
    {'export': export, 'bmask': bmask, 'metrics': metrics, 'events': events, 'pick40': pick40}[sys.argv[1] if len(sys.argv) > 1 else 'export']()
