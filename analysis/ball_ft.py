"""#25 3단계: 학습한 공 검출기(ft, RF-DETR 공 미세 조정)를 #22 추적이 예측한 공 주변 영역 안에서만 쓴다(PM 결정 댓글 7278757240).

화면 전체 검색 결과는 쓰지 않는다. 대상·영역·게이트는 #25 E2와 같다(analysis/ball_e2.py: 관측 없는 5fps 표본, 3초 안 화면 관측을 카메라 보정으로 옮긴 예측,
τ ≤ 0.4초 280 px 하나 / 그 밖 2×2, 게이트 30 + 150·τ px, 크기비 0.5–2.2). 점수 하한만 ft용으로 valid에서 다시 정한다.

단계(WSL python = 이 파일, 학습 venv = analysis/work/train/ft_ball25.py):
  negplan   valid(각 쿼터 900–960초, 학습에 없음) 표본마다 공이 없는 영역 묶음 3개 → analysis/work/issue25/ft/valid_neg.json
            - B 338쌍의 (τ, 기준 크기)를 무작위로 빌려 E2 영역 꼴을 만든다. 하나는 선수 발·머리 둘레(어려운 음성), 둘은 화면 아무 곳.
            - 그 프레임의 공 후보(점수 ≥0.15)·추적 관측 위치가 영역 둘레 24 px 안에 있으면 쓰지 않는다(숨은 공을 음성으로 세지 않게).
            - holdout ±10초, 보호 구간, B 구간 ±3초, 사용자 장면 ±10초(plan.json 제외 목록)와 겹치는 표본은 뺀다.
  targets   네 쿼터 E2 대상(관측 없는 표본, 보호 구간 제외) → analysis/work/issue25/ft/q{q}-targets.json
  (venv)    ft_ball25.py valid → 하한, B 다시 재기 / ft_ball25.py targets → q{q}-cands.json
  export    하한 이상으로 받아들인 공을 B2t 빈자리에 넣고 #22 추적을 다시 돌려 app/auto-v5/balltrack-ft-q{q}.json(새 파일)로 낸다.
            기존 balltrack-q*.json·field-q*.json·index.json은 바꾸지 않는다.
"""
from __future__ import annotations

import hashlib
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
from analysis import ball_e2 as E2  # noqa: E402
from analysis import ball_track as BT  # noqa: E402

W = ROOT / 'analysis/work/issue25/ft'
B_META = ROOT / 'analysis/work/train/ball25/b_meta.json'
PLAN = ROOT / 'analysis/work/issue25/learn/plan.json'
DEV = (22500, 24000)   # 900–960초
G0, GV, SIZE = E2.A['G0'], E2.A['GV'], E2.A['SIZE']
MATCH_PX = 12


def fit(r):
    return {**r, 'x': int(max(0, min(1280 - r['w'], round(r['x'])))), 'y': int(max(0, min(720 - r['h'], round(r['y']))))}


def accept(cands, pred, tau, ref, thr):
    """ft 받아들이기(eval_ball25.accept와 같음): 점수 ≥ 하한, 예측에서 G0 + GV·τ px 안, 크기비 SIZE 안, 그 가운데 최고 점수.
    cands: [{score, px, size}]"""
    best = None
    for c in cands or []:
        if c['score'] < thr or math.dist(c['px'], pred) > G0 + GV * tau:
            continue
        if ref and c.get('size') and not (SIZE[0] <= c['size'] / ref <= SIZE[1]):
            continue
        if best is None or c['score'] > best['score']:
            best = c
    return best


def negplan(n_per=3, seed=2513):
    rng = random.Random(seed)
    geo = [(m['tau'], m['ref']) for m in json.loads(B_META.read_text(encoding='utf-8'))]
    ex = json.loads(PLAN.read_text(encoding='utf-8'))['exclusions']
    out, cnt = [], {}
    for q in (1, 2, 3, 4):
        exq = ex[str(q)]
        d = D.build(q)
        st = BT.track(D.track_frames(d['samples']), d['dims'])
        _, persons = E2.motions_of(q)
        n = skipped = 0
        for s in d['samples']:
            i = s['i']
            if not (DEV[0] <= i < DEV[1]) or any(a <= i <= b for a, b, _ in exq) or D.protected(i):
                continue
            avoid = [tuple(c['px']) for c in s['cands'] if c['s'] >= 0.15]
            v = st.get(i)
            if v and v.get('px'):
                avoid.append(tuple(v['px']))
            boxes = persons.get(i, [])
            for k in range(n_per):
                got = None
                for _ in range(40):
                    tau, ref = rng.choice(geo)
                    if k == 0 and boxes:
                        b = rng.choice(boxes); h = b[3] - b[1]
                        cx = rng.uniform(b[0], b[2]); cy = b[3] - rng.uniform(0, 0.1) * h if rng.random() < 0.7 else b[1] + 0.06 * h
                    else:
                        cx, cy = rng.uniform(0, 1280), rng.uniform(0, 720)
                    rois = [fit(r) for r in E2.rois_for((cx, cy), tau)]
                    if any(r['x'] - 24 <= p[0] < r['x'] + r['w'] + 24 and r['y'] - 24 <= p[1] < r['y'] + r['h'] + 24 for r in rois for p in avoid):
                        continue
                    pred = (sum(r['x'] + r['w'] / 2 for r in rois) / len(rois), sum(r['y'] + r['h'] / 2 for r in rois) / len(rois))
                    got = {'q': q, 'i': i, 'kind': 'person' if k == 0 and boxes else 'any', 'tau': tau, 'ref': ref, 'pred': [round(pred[0], 1), round(pred[1], 1)], 'rois': rois}
                    break
                if got:
                    out.append(got); n += 1
                else:
                    skipped += 1
        cnt[q] = {'neg': n, 'skipped': skipped}
        print(q, cnt[q], flush=True)
    W.mkdir(parents=True, exist_ok=True)
    (W / 'valid_neg.json').write_text(json.dumps({'rule': negplan.__doc__ or 'see module doc', 'seed': seed, 'counts': cnt, 'items': out}), encoding='utf-8')
    print('total', len(out), 'frames', len({(o['q'], o['i']) for o in out}))


def targets():
    for q in (1, 2, 3, 4):
        mo, _ = E2.motions_of(q)
        d = D.build(q)
        st = BT.track(D.track_frames(d['samples']), d['dims'])
        obs = E2.obs_pixels(q, st)
        keys = sorted(obs)
        items = []
        for s in d['samples']:
            i = s['i']
            if i in obs or D.protected(i):
                continue
            pr = E2.predict(i, obs, keys, mo)
            if pr is None:
                continue
            pred, tau, ref = pr
            if not (-20 <= pred[0] < 1300 and -20 <= pred[1] < 740):
                continue
            items.append({'i': i, 'tau': round(tau, 2), 'pred': [round(v, 1) for v in pred], 'ref': ref, 'rois': [fit(r) for r in E2.rois_for(pred, tau)],
                          'state': (st.get(i) or {}).get('st', 'no_field')})
        W.mkdir(parents=True, exist_ok=True)
        (W / f'q{q}-targets.json').write_text(json.dumps(items), encoding='utf-8')
        print(q, 'targets', len(items), 'inferences', sum(len(x['rois']) for x in items), Counter(x['state'] for x in items), flush=True)


def accepted(q, thr):
    """q{q}-cands.json(venv 출력)에서 하한 이상으로 받아들인 공 {프레임: 후보}."""
    tg = {t['i']: t for t in json.loads((W / f'q{q}-targets.json').read_text(encoding='utf-8'))}
    cands = json.loads((W / f'q{q}-cands.json').read_text(encoding='utf-8'))
    out = {}
    for k, cs in cands.items():
        t = tg[int(k)]
        b = accept([{**c, 'px': tuple(c['px'])} for c in cs], tuple(t['pred']), t['tau'], t['ref'], thr)
        if b:
            out[int(k)] = b
    return out


def tracked(q, acc):
    """받아들인 ft 공을 B2t 빈자리에 넣고(경기장 좌표가 있을 때만) #22 추적을 다시 돌린다(ball_e2_run.tracked_with_e2와 같음)."""
    d = D.build(q)
    _, hdr = D.app_frames(q)
    to_board = D.mapper(q, hdr)
    cam = d['camera']
    frames = D.track_frames(d['samples'])
    added = 0
    for f in frames:
        b = acc.get(f['i'])
        if f['b2t'] is None and b:
            g = to_board(f['i'], b['px'])
            if g is None:
                continue
            dist = math.sqrt((g[0] - cam[0]) ** 2 + (g[1] - cam[1]) ** 2 + cam[2] ** 2)
            f['b2t'] = {'X': round(g[0], 2), 'Y': round(g[1], 2), 'conf': 'obs', 'px': b['px'], 'size': b['size'], 'dist': dist, 's': b['score'], 'src_ft': True}
            added += 1
    return BT.track(frames, d['dims']), d['dims'], added, frames


def export(thr):
    from analysis import ball_export as BE
    rep = {}
    for q in (1, 2, 3, 4):
        acc = accepted(q, thr)
        st, dims, added, frames = tracked(q, acc)
        ftset = {f['i'] for f in frames if f['b2t'] and f['b2t'].get('src_ft')}
        rows = []
        for i in sorted(st):
            s = st[i]
            if s['st'] == 'unknown':
                rows.append([i, 2, None, None, None, s.get('why') or 'lost', None])
            elif s['st'] == 'est':
                rows.append([i, 1, s['X'], s['Y'], s['r'], s.get('why') or 'gap', None])
            else:
                src = 'ft' if i in ftset and str(s.get('src', '')).startswith('b2t') else (s.get('src') or '')
                rows.append([i, 0, s['X'], s['Y'], 0, src, round(s.get('s') or 0, 3)])
        doc = {'schema': 'lollolfc-ball-track/1', 'quarter': q, 'generated': time.strftime('%Y-%m-%d'), 'issue': 'GitHub #25 (stage 3)',
               'label': 'EXPERIMENT: #22 ball tracking + learned ball detector (RF-DETR fine-tuned on pseudo labels) re-searched only inside the predicted region. '
                        'obs = selected detection (src "ft" = learned detector), est = estimate with radius, unknown = not shown',
               'rule': 'same as balltrack-q*.json (GitHub #22); additionally, 5 fps samples without an observation are re-searched with the learned detector '
                       f'inside the region predicted from a screen observation within 3 s (camera-motion carried); accept score >= {thr}, '
                       f'within {G0:g} + {GV:g}*tau px of the prediction, size ratio {SIZE[0]}-{SIZE[1]}; no full-frame search',
               'params': dict(BT.P), 'ft_threshold': thr, 'ft_accepted': len(acc), 'ft_added_with_pitch_coords': added,
               'columns': ['frame', 'state(0 obs,1 est,2 unknown)', 'X', 'Y', 'radius_m', 'reason/src', 'score'], 'rows': rows}
        p = BE.OUT / f'balltrack-ft-q{q}.json'
        p.write_text(json.dumps(doc, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
        c = Counter(r[1] for r in rows)
        rep[q] = {'accepted': len(acc), 'added': added, 'obs': c[0], 'est': c[1], 'unknown': c[2], 'ft_obs': sum(1 for r in rows if r[1] == 0 and r[5] == 'ft'),
                  'bytes': p.stat().st_size, 'md5': hashlib.md5(p.read_bytes()).hexdigest()}
        print(q, rep[q], flush=True)
    (W / 'export.json').write_text(json.dumps({'threshold': thr, 'quarters': rep}, indent=1), encoding='utf-8')


# ---------------------------------------------------------------------------
# 4단계(PM 결정 댓글 7279820065): 예측 영역 밖의 ft 공도 새 관측의 시작점으로 받는다(경기장 안·시간 연속·영역 밖 하한).
# 규칙(측정 전 고정, docs/research/ball-detection-25.md 17절):
#   화면 전체 검색 = 2단계 장면과 같은 격자(420 px 정사각 12칸 → 560), 칸이 겹친 같은 공은 8 px 안이면 최고 점수 하나.
#   (가) 경기장 안: 판 좌표가 구장 바깥 PITCH_M(2 m) 안. 판 좌표 대응이 없는 프레임은 받지 않는다.
#   (나) 시간 연속: 바로 앞이나 뒤 표본(±5프레임 = 0.2초)에 같은 하한 이상·(가) 통과 ft 검출이 있고, 판 좌표 거리 ≤ LINK_V·0.2 + LINK_SLACK(35 m/s → 7 m + 1 m).
#   (다) 영역 밖 하한 OUT_THR: valid 어려운 음성(선수 발·머리 둘레 영역)에 (가)·(나)·하한을 통과한 검출이 들어가는 비율 ≤ 2.5% 가운데 valid 재현율 최대.
#   한 표본에서 (가)(나)(다)를 통과한 검출이 여럿이면 점수 최고 하나를 새 관측으로 쓴다. 예측 영역 안에서 받은 공(3단계 규칙, 하한 0.15)이 있으면 그것이 먼저다.
PITCH_M, LINK_V, LINK_SLACK, LINK_DF = 2.0, 35.0, 1.0, 5
OUT_THRS = [0.15, 0.2, 0.25, 0.3, 0.35, 0.4, 0.45, 0.5, 0.55, 0.6, 0.65, 0.7, 0.75]
SCENES3 = [(1250, 1450), (2400, 2600), (4200, 4400), (24450, 24650), (26800, 27000), (31300, 31500)]   # 3Q 사용자 장면(프레임)


def ffplan():
    """화면 전체 검색 대상 표본(쿼터별): 앱(#22 추적에서 관측 없는 표본, 보호 구간 제외) + 3Q 사용자 장면 전부 + valid 구간 표본 + B 338프레임과 앞뒤 표본."""
    ex = json.loads(PLAN.read_text(encoding='utf-8'))['exclusions']
    bm = json.loads(B_META.read_text(encoding='utf-8'))
    rep = {}
    for q in (1, 2, 3, 4):
        d = D.build(q)
        st = BT.track(D.track_frames(d['samples']), d['dims'])
        want = {}
        for s in d['samples']:
            i = s['i']
            if D.protected(i):
                continue
            if (st.get(i) or {}).get('st') != 'obs':
                want.setdefault(i, set()).add('app')
            if DEV[0] <= i < DEV[1] and not any(a <= i <= b for a, b, _ in ex[str(q)]):
                want.setdefault(i, set()).add('valid')
        if q == 3:
            for a, b in SCENES3:
                for i in range(a - a % 5, b, 5):
                    want.setdefault(i, set()).add('scene')
        for m in bm:
            if m['q'] == q:
                for k in (-LINK_DF, 0, LINK_DF):
                    if not D.protected(m['i'] + k):
                        want.setdefault(m['i'] + k, set()).add('B')
        items = [{'i': i, 'why': sorted(w)} for i, w in sorted(want.items())]
        W.mkdir(parents=True, exist_ok=True)
        (W / f'ff-q{q}.json').write_text(json.dumps(items), encoding='utf-8')
        rep[q] = {'frames': len(items), **Counter(x for it in items for x in it['why'])}
        print(q, rep[q], flush=True)


def ff_load(q):
    """ff-q{q}-cands.json(venv): {프레임: [{score, px, size}]} → 판 좌표를 붙인다(대응 없으면 X=None)."""
    _, hdr = D.app_frames(q)
    to_board = D.mapper(q, hdr)
    raw = json.loads((W / f'ff-q{q}-cands.json').read_text(encoding='utf-8'))
    out = {}
    for k, cs in raw.items():
        i = int(k); lst = []
        for c in cs:
            g = to_board(i, tuple(c['px']))
            lst.append({**c, 'px': tuple(c['px']), 'X': None if g is None else g[0], 'Y': None if g is None else g[1]})
        out[i] = lst
    return out


def ff_accept(ff, dims, thr):
    """(가)(나)(다)를 통과한 검출 {프레임: [후보, ...]}(점수 순)."""
    ok = {i: [c for c in cs if c['score'] >= thr and c['X'] is not None and not BT._out_of_pitch(c['X'], c['Y'], dims, PITCH_M)] for i, cs in ff.items()}
    lim = LINK_V * LINK_DF / FPS_ + LINK_SLACK
    out = {}
    for i, cs in ok.items():
        keep = [c for c in cs if any(math.dist((c['X'], c['Y']), (o['X'], o['Y'])) <= lim for j in (i - LINK_DF, i + LINK_DF) for o in ok.get(j, []))]
        if keep:
            out[i] = sorted(keep, key=lambda c: -c['score'])
    return out


FPS_ = 25.0


def ffvalid():
    """영역 밖 하한 정하기(B를 재기 전에 고정): valid 양성 121(진짜 공 12 px 안에 받은 검출) / 어려운 음성(선수 둘레 영역 안에 받은 검출)."""
    vl = json.loads((ROOT / 'analysis/work/train/ball25/valid_labels.json').read_text(encoding='utf-8'))
    neg = [n for n in json.loads((W / 'valid_neg.json').read_text(encoding='utf-8'))['items'] if n['kind'] == 'person']
    curve = []
    ffs = {q: ff_load(q) for q in (1, 2, 3, 4)}
    dims = {q: D.build(q)['dims'] for q in (1, 2, 3, 4)}
    for t in OUT_THRS:
        acc = {q: ff_accept(ffs[q], dims[q], t) for q in ffs}
        pos = [l for l in vl if l['i'] in ffs[l['q']]]
        tp = sum(1 for l in pos if any(math.dist(c['px'], l['px']) <= MATCH_PX for c in acc[l['q']].get(l['i'], [])))
        nn = [n for n in neg if n['i'] in ffs[n['q']]]
        fp = sum(1 for n in nn if any(r['x'] <= c['px'][0] < r['x'] + r['w'] and r['y'] <= c['px'][1] < r['y'] + r['h'] for c in acc[n['q']].get(n['i'], []) for r in n['rois']))
        curve.append({'thr': t, 'recall': round(tp / max(1, len(pos)), 3), 'tp': tp, 'n_pos': len(pos), 'hard_neg_rate': round(fp / max(1, len(nn)), 4), 'fp': fp, 'n_neg': len(nn)})
        print(curve[-1], flush=True)
    ok = [c for c in curve if c['hard_neg_rate'] <= 0.025]
    thr = max(ok, key=lambda c: (c['recall'], c['thr']))['thr'] if ok else max(OUT_THRS)
    (W / 'ff-valid.json').write_text(json.dumps({'rule': 'hard negatives (person regions) accept <= 2.5% after pitch(2 m)+continuity; max valid recall', 'params': {'PITCH_M': PITCH_M, 'LINK_V': LINK_V, 'LINK_SLACK': LINK_SLACK}, 'curve': curve, 'out_thr': thr}, indent=1), encoding='utf-8')
    print('OUT_THR', thr)


def ff_out_of_region(acc_ff, i, rois):
    """영역 밖 규칙으로 받은 검출(예측 영역 rois 밖) 가운데 점수 최고 하나 또는 None."""
    inside = lambda p: any(r['x'] <= p[0] < r['x'] + r['w'] and r['y'] <= p[1] < r['y'] + r['h'] for r in rois or [])
    return next((c for c in acc_ff.get(i, []) if not inside(c['px'])), None)


def ffB():
    """B 3회째 재사용(4단계): 영역 안(3단계 규칙, b-inregion.json) + 영역 밖 규칙(ff-valid.json의 하한)."""
    thr = json.loads((W / 'ff-valid.json').read_text(encoding='utf-8'))['out_thr']
    rows = json.loads((W / 'b-inregion.json').read_text(encoding='utf-8'))
    bm = {(m['q'], m['i']): m for m in json.loads(B_META.read_text(encoding='utf-8'))}
    acc = {q: ff_accept(ff_load(q), D.build(q)['dims'], thr) for q in (1, 2, 3, 4)}
    tp = tp_in = tp_out = wrong_out = neg_in = neg_n = 0
    for r in rows:
        m = bm[(r['q'], r['i'])]
        if r['pos_ok']:
            tp += 1; tp_in += 1
        elif r['pos'] is None:
            c = ff_out_of_region(acc[r['q']], r['i'], m['pos'])
            if c and math.dist(c['px'], r['truth']) <= MATCH_PX:
                tp += 1; tp_out += 1
        # (ii) 영역 밖 규칙이 진짜 공이 아닌 곳을 받은 프레임(예측 영역과 무관하게 화면 전체에서)
        if any(math.dist(c['px'], r['truth']) > MATCH_PX for c in acc[r['q']].get(r['i'], [])[:1]):
            wrong_out += 1
        if r['neg_accept'] is not None:
            neg_n += 1; neg_in += r['neg_accept']
    n = len(rows)
    res = {'note': 'B 3회째 재사용(4단계). 하한·조건은 valid에서 정하고 문서 17절에 먼저 적었다.', 'out_thr': thr, 'n': n,
           'recall': round(tp / n, 3), 'tp': tp, 'tp_in_region': tp_in, 'tp_out_region': tp_out,
           'neg_in_region_rate': round(neg_in / max(1, neg_n), 3), 'neg_in_region': neg_in, 'neg_n': neg_n,
           'out_wrong_frame_rate': round(wrong_out / n, 3), 'out_wrong_frames': wrong_out}
    (W / 'ff-B.json').write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps(res, ensure_ascii=False))


def export4():
    """4단계 앱 자료: 영역 안(3단계 하한 0.15) + 영역 밖 새 관측(ff-valid.json의 하한) → 추적 → balltrack-ft-q{q}.json(같은 파일 이름, 같은 형식).
    영역 밖에서 새로 시작한 관측은 출처 'ftnew'(앱이 '새로 시작'으로 따로 적는다), 영역 안은 'ft'."""
    from analysis import ball_export as BE
    out_thr = json.loads((W / 'ff-valid.json').read_text(encoding='utf-8'))['out_thr']
    rep = {}
    for q in (1, 2, 3, 4):
        acc = accepted(q, 0.15)
        tg = {t['i']: t for t in json.loads((W / f'q{q}-targets.json').read_text(encoding='utf-8'))}
        dims = D.build(q)['dims']
        accff = ff_accept(ff_load(q), dims, out_thr)
        d = D.build(q)
        st0 = BT.track(D.track_frames(d['samples']), d['dims'])
        new = {}
        for i, cs in accff.items():
            if i in acc or (st0.get(i) or {}).get('st') == 'obs' or D.protected(i):
                continue
            c = ff_out_of_region(accff, i, (tg.get(i) or {}).get('rois'))
            if c:
                new[i] = {'score': c['score'], 'px': c['px'], 'size': c['size'], 'new': True}
        both = {**new, **acc}
        st, dims, added, frames = tracked(q, both)
        src = {f['i']: ('ftnew' if f['i'] in new else 'ft') for f in frames if f['b2t'] and f['b2t'].get('src_ft')}
        rows = []
        for i in sorted(st):
            s = st[i]
            if s['st'] == 'unknown':
                rows.append([i, 2, None, None, None, s.get('why') or 'lost', None])
            elif s['st'] == 'est':
                rows.append([i, 1, s['X'], s['Y'], s['r'], s.get('why') or 'gap', None])
            else:
                rows.append([i, 0, s['X'], s['Y'], 0, src[i] if i in src and str(s.get('src', '')).startswith('b2t') else (s.get('src') or ''), round(s.get('s') or 0, 3)])
        doc = {'schema': 'lollolfc-ball-track/1', 'quarter': q, 'generated': time.strftime('%Y-%m-%d'), 'issue': 'GitHub #25 (stage 4)',
               'label': 'EXPERIMENT: #22 ball tracking + learned ball detector (RF-DETR fine-tuned on pseudo labels). obs src "ft" = re-found inside the predicted region, '
                        '"ftnew" = new observation started from a full-frame detection outside the predicted region',
               'rule': f'same as balltrack-q*.json (GitHub #22); plus inside-region re-search (score >= 0.15, gate {G0:g}+{GV:g}*tau px, size {SIZE[0]}-{SIZE[1]}); '
                       f'plus full-frame detections outside the region (12 tiles) accepted when on pitch (<= {PITCH_M:g} m outside), linked to a detection in the previous/next 0.2 s sample '
                       f'(<= {LINK_V:g} m/s + {LINK_SLACK:g} m) and score >= {out_thr}',
               'params': dict(BT.P), 'ft_threshold': 0.15, 'out_threshold': out_thr, 'ft_in_region': len(acc), 'ft_new': len(new), 'added_with_pitch_coords': added,
               'columns': ['frame', 'state(0 obs,1 est,2 unknown)', 'X', 'Y', 'radius_m', 'reason/src', 'score'], 'rows': rows}
        pth = BE.OUT / f'balltrack-ft-q{q}.json'
        pth.write_text(json.dumps(doc, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
        c = Counter(r[1] for r in rows)
        rep[q] = {'in_region': len(acc), 'new': len(new), 'added': added, 'obs': c[0], 'est': c[1], 'unknown': c[2],
                  'obs_ft': sum(1 for r in rows if r[1] == 0 and r[5] == 'ft'), 'obs_ftnew': sum(1 for r in rows if r[1] == 0 and r[5] == 'ftnew'),
                  'md5': hashlib.md5(pth.read_bytes()).hexdigest()}
        (W / f'stage4-q{q}-new.json').write_text(json.dumps({str(k): v for k, v in new.items()}), encoding='utf-8')
        print(q, rep[q], flush=True)
    (W / 'export4.json').write_text(json.dumps({'out_thr': out_thr, 'quarters': rep}, indent=1), encoding='utf-8')


def scenes4():
    """사용자 확인 자료(3Q 6장면): 표본마다 기존 B2t 공, 2단계 화면 전체 초록(칸 40 px마다 최고, 하한 0.15 이상 위 2개), 4단계 앱 결과(실측 공 화면 위치·출처, 추정/위치 불명).
    초록이 4단계에서 살았는지(같은 표본 12 px 안 ft 실측), 빠졌으면 왜인지((가) 경기장 밖·대응 없음, (나) 연속 없음, (다) 영역 밖 하한 미만, 그 표본은 다른 관측이 있음)를 센다. → scenes4.json"""
    out_thr = json.loads((W / 'ff-valid.json').read_text(encoding='utf-8'))['out_thr']
    q = 3
    ff = ff_load(q); dims = D.build(q)['dims']
    acc_in = accepted(q, 0.15)
    new = {int(k): v for k, v in json.loads((W / f'stage4-q{q}-new.json').read_text(encoding='utf-8')).items()}
    rows = {r[0]: r for r in json.loads((ROOT / 'app/auto-v5/balltrack-ft-q3.json').read_text(encoding='utf-8'))['rows']}
    b2t = json.loads((ROOT / 'analysis/work/issue25/learn/b2t_px.json').read_text(encoding='utf-8'))
    okpitch = lambda c: c['X'] is not None and not BT._out_of_pitch(c['X'], c['Y'], dims, PITCH_M)
    acc_ff = ff_accept(ff, dims, out_thr)
    plan = json.loads(PLAN.read_text(encoding='utf-8'))['scenes']
    res = []
    for n, sc in enumerate(plan, 1):
        smp = []
        cnt = Counter()
        for i in range(sc['start'] - sc['start'] % 5, sc['end'], 5):
            best = {}
            for c in ff.get(i, []):
                if c['score'] >= 0.15:
                    k = (round(c['px'][0] / 40), round(c['px'][1] / 40))
                    if k not in best or c['score'] > best[k]['score']:
                        best[k] = c
            greens = sorted(best.values(), key=lambda c: -c['score'])[:2]
            r = rows.get(i)
            s4 = None
            if r and r[1] == 0:
                if r[5] == 'ftnew' and i in new:
                    s4 = {'px': list(new[i]['px']), 'src': 'ftnew'}
                elif r[5] == 'ft' and i in acc_in:
                    s4 = {'px': list(acc_in[i]['px']), 'src': 'ft'}
                elif f'{q}:{i}' in b2t:
                    s4 = {'px': b2t[f'{q}:{i}'], 'src': 'b2t'}
                else:
                    s4 = {'px': None, 'src': r[5] or 'obs'}
            gi = []
            for g in greens:
                kept = bool(s4 and s4['px'] and s4['src'] in ('ft', 'ftnew') and math.dist(s4['px'], g['px']) <= MATCH_PX)
                if kept:
                    why = 'kept'
                elif not okpitch(g):
                    why = 'off_pitch_or_no_map'
                elif g['score'] < out_thr:
                    why = 'below_out_thr'
                elif not any(math.dist(g['px'], c['px']) <= 1e-6 for c in acc_ff.get(i, [])):
                    why = 'no_continuity'
                elif s4 and s4['src'] == 'b2t':
                    why = 'sample_has_b2t'
                else:
                    why = 'other(track filter or another pick)'
                cnt[why] += 1
                gi.append({'px': list(g['px']), 'score': g['score'], 'X': g['X'], 'Y': g['Y'], 'why': why})
            smp.append({'i': i, 'b2t': b2t.get(f'{q}:{i}'), 'greens': gi, 's4': s4, 'state': None if not r else r[1]})
        res.append({'scene': n, 'kind': sc['kind'], 't0_s': sc['t0_s'], 'samples': smp,
                    'n_samples': len(smp), 'b2t_samples': sum(1 for x in smp if x['b2t']), 'green_samples': sum(1 for x in smp if x['greens']),
                    'stage4_ft_samples': sum(1 for x in smp if x['s4'] and x['s4']['src'] in ('ft', 'ftnew')),
                    'stage4_ftnew_samples': sum(1 for x in smp if x['s4'] and x['s4']['src'] == 'ftnew'),
                    'stage4_obs_samples': sum(1 for x in smp if x['state'] == 0), 'green_fate': dict(cnt)})
        print({k: v for k, v in res[-1].items() if k != 'samples'}, flush=True)
    (W / 'scenes4.json').write_text(json.dumps({'out_thr': out_thr, 'scenes': res}, ensure_ascii=False), encoding='utf-8')


# ---------------------------------------------------------------------------
# 5단계(PM 결정 댓글 7313407294): 사용자 장면 초록 후보를 사람이 '공 맞음/아님'으로 확인해 영역 밖 하한을 다시 정한다. 규칙은 문서 24절(뽑기 전 고정).
LABEL = ROOT / 'analysis/work/issue25/label'
BINS = [(0.15, 0.3), (0.3, 0.45), (0.45, 0.65), (0.65, 1.01)]
PER_BIN, MAX_N, SEED5 = 10, 40, 2525
CONF_MIN = 0.85


def label_pick():
    """24절 규칙으로 확인 후보(최대 40)를 뽑는다 → label/items.json(점수 포함, 페이지에는 점수를 넣지 않는다)"""
    import random
    q = 3
    d4 = json.loads((W / 'scenes4.json').read_text(encoding='utf-8'))
    ff = ff_load(q); dims = D.build(q)['dims']
    okp = lambda c: c['X'] is not None and not BT._out_of_pitch(c['X'], c['Y'], dims, PITCH_M)
    lim = LINK_V * LINK_DF / FPS_ + LINK_SLACK
    pool = []
    for sc in d4['scenes']:
        for x in sc['samples']:
            i = x['i']
            for g in x['greens']:
                if g['X'] is None or BT._out_of_pitch(g['X'], g['Y'], dims, PITCH_M):
                    continue
                if not any(okp(o) and o['score'] >= 0.15 and math.dist((g['X'], g['Y']), (o['X'], o['Y'])) <= lim for j in (i - LINK_DF, i + LINK_DF) for o in ff.get(j, [])):
                    continue
                if x['b2t'] and math.dist(g['px'], x['b2t']) <= MATCH_PX:
                    continue
                pool.append({'q': q, 'i': i, 'scene': sc['scene'], 'px': [round(v, 1) for v in g['px']], 'score': g['score'], 'X': round(g['X'], 2), 'Y': round(g['Y'], 2)})
    rng = random.Random(SEED5)
    key = lambda c: (c['q'], c['i'], c['px'][0], c['px'][1])
    chosen, rest = [], []
    for lo, hi in BINS:
        b = sorted([c for c in pool if lo <= c['score'] < hi], key=key)
        if len(b) <= PER_BIN:
            chosen += b
        else:
            pick = rng.sample(b, PER_BIN); chosen += pick
            rest += [c for c in b if c not in pick]
    need = MAX_N - len(chosen)
    if need > 0 and rest:
        chosen += rng.sample(sorted(rest, key=key), min(need, len(rest)))
    rng.shuffle(chosen)
    for k, c in enumerate(chosen, 1):
        c['id'] = k
    LABEL.mkdir(parents=True, exist_ok=True)
    (LABEL / 'items.json').write_text(json.dumps({'rule': '문서 24절', 'seed': SEED5, 'pool': len(pool), 'pool_by_bin': [sum(1 for c in pool if lo <= c['score'] < hi) for lo, hi in BINS],
                                                 'chosen_by_bin': [sum(1 for c in chosen if lo <= c['score'] < hi) for lo, hi in BINS], 'items': chosen}, ensure_ascii=False, indent=1), encoding='utf-8')
    print('pool', len(pool), [sum(1 for c in pool if lo <= c['score'] < hi) for lo, hi in BINS], 'chosen', len(chosen), [sum(1 for c in chosen if lo <= c['score'] < hi) for lo, hi in BINS])


def label_threshold(code):
    """사용자 결과 문자열(L1:oxo?...)로 24절 규칙의 영역 밖 하한을 낸다 → label/result.json"""
    items = json.loads((LABEL / 'items.json').read_text(encoding='utf-8'))['items']
    marks = code.split(':', 1)[1].strip()
    assert len(marks) == len(items), (len(marks), len(items))
    for it, m in zip(items, marks):
        it['mark'] = m
    hard = {c['thr']: c['hard_neg_rate'] for c in json.loads((W / 'ff-valid.json').read_text(encoding='utf-8'))['curve']}
    rows = []
    for t in OUT_THRS:
        j = [it for it in items if it['score'] >= t and it['mark'] in 'ox']
        yes = sum(1 for it in j if it['mark'] == 'o')
        rows.append({'thr': t, 'judged': len(j), 'yes': yes, 'yes_rate': round(yes / len(j), 3) if j else None, 'hard_neg_rate': hard.get(t),
                     'ok': bool(j) and yes / len(j) >= CONF_MIN and hard.get(t, 1) <= 0.025})
    ok = [r for r in rows if r['ok']]
    thr = min(r['thr'] for r in ok) if ok else 0.65
    res = {'code': code, 'counts': {m: marks.count(m) for m in 'ox?-'}, 'curve': rows, 'out_thr': thr, 'fallback': not ok,
           'note': '하한 결정과 평가에 같은 자료를 씀(낙관 편향)', 'items': items}
    (LABEL / 'result.json').write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding='utf-8')
    for r in rows:
        print(r)
    print('OUT_THR', thr, 'fallback' if not ok else '')


if __name__ == '__main__':
    cmd = sys.argv[1]
    if cmd == 'label_threshold':
        label_threshold(sys.argv[2])
    elif cmd == 'export':
        export(float(sys.argv[2]))
    else:
        {'negplan': negplan, 'targets': targets, 'ffplan': ffplan, 'ffvalid': ffvalid, 'ffB': ffB, 'export4': export4, 'scenes4': scenes4, 'label_pick': label_pick}[cmd]()
