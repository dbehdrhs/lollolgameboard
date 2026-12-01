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


if __name__ == '__main__':
    cmd = sys.argv[1]
    if cmd == 'export':
        export(float(sys.argv[2]))
    else:
        {'negplan': negplan, 'targets': targets}[cmd]()
