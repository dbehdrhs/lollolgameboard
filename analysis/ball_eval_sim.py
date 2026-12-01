"""#22 A: 시뮬레이션 장면으로 기존 방식(B2t + 현재 표시)과 새 추적(+E)을 같은 프레임 짝으로 비교한다.

B2t는 실제 코드(analysis/ball_temporal.select)를 가짜 검출에 그대로 쓴다. B2 선택은 detect_core.selectBall과 같은 규칙(점수 ≥0.3, 직전 선택에서 80 px 안 가장 가까운 것, 없으면 최고 점수).
낮은 점수 후보의 구조 규칙은 몸통 중심부 규칙만 쓴다(픽셀 특징·골대 거리 파일은 시뮬레이션에 없다).
사용: python3 analysis/ball_eval_sim.py --scenes 250 --out analysis/work/issue22/sim
"""
from __future__ import annotations

import argparse
import json
import math
import random
import statistics as st
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from analysis import ball_sim as S  # noqa: E402
from analysis import ball_track as BT  # noqa: E402
from analysis.ball_temporal import select as b2t_select  # noqa: E402
from analysis.board_export import struct_reason  # noqa: E402
from analysis.field_ptz import backproject, project  # noqa: E402

SAMPLE = 5
ROI = 280
EPI_MIN = 10        # 가림 사건: 10프레임(0.4초) 이상 안 보였다가 다시 보임
REACQ_M = 2.0
WRONG_M = 5.0


def select_b2(cands, prev):
    """detect_core.selectBall과 같은 규칙: 점수 ≥0.3, 직전 선택에서 80 px 안 가장 가까운 것, 없으면 최고 점수."""
    ok = [k for k, c in enumerate(cands) if c['raw_class'] == 'sports_ball' and c['score'] >= 0.3]
    if not ok:
        return None
    ctr = lambda c: ((c['bbox_px'][0] + c['bbox_px'][2]) / 2, (c['bbox_px'][1] + c['bbox_px'][3]) / 2)
    if prev is not None:
        near = [(math.dist(ctr(cands[k]), prev), k) for k in ok]
        near = [x for x in near if x[0] <= 80]
        if near:
            return min(near)[1]
    return max(ok, key=lambda k: cands[k]['score'])


def to_cand(fr, c, src):
    b = c['bbox_px']; px = ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)
    g = backproject(fr['cam'], px)
    if g is None:
        return None
    d = math.dist(fr['cam']['C'], (g[0], g[1], 0.0))
    return {'X': g[0], 'Y': g[1], 's': c['score'], 'size': max(b[2] - b[0], b[3] - b[1]), 'dist': d, 'px': px, 'src': src, 'true': c.get('true')}


def run_scene(sc, rng, use_e=True, rng_e=None, use_e2=False):
    rng_e = rng_e or rng   # E 재탐색은 따로 된 난수열을 써서 기준선 검출이 E 사용 여부와 무관하게 같게 한다
    frs = sc['frames']; n = len(frs)
    dets, prev_px, prev_sel = {}, None, None
    for fr in frs:
        if fr['i'] % SAMPLE == 0:
            dets[fr['i']] = S.detect(rng, fr, prev_px)
        prev_px = fr['px'] if fr['seen'] else prev_px
    # B2 선택 + B2t(실제 코드)
    sel_b2 = {}
    for i in sorted(dets):
        k = select_b2(dets[i], prev_sel)
        sel_b2[i] = k
        if k is not None:
            b = dets[i][k]['bbox_px']; prev_sel = ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)
    pfr = []
    for fr in frs:
        i = fr['i']; cs = [dict(c) for c in dets.get(i, [])]
        for c in cs:
            if c['score'] < 0.3:
                c['struct_reject'] = struct_reason(c, fr['boxes'])
                if c['struct_reject'] == 'below_floor':   # 시뮬레이션: 하한은 B2t 기본(0.05)만 쓴다(실제 B2t 2판 하한 0.15와 같게)
                    pass
        pfr.append({'index': i, 'candidates': cs, 'ball_selected': sel_b2.get(i)})
        dets[i] = cs if i in dets else None
    motions = {fr['i']: fr['motion'] for fr in frs}
    sel = b2t_select(pfr, motions)
    base_balls = {}
    frames_in = []
    for fr in frs:
        i = fr['i']
        if i % SAMPLE:
            continue
        v = sel.get(i); cs = dets[i] or []
        b2t = None
        if v and v['source'] in ('B2_score', 'track_lowscore_candidate'):
            c = to_cand(fr, cs[v['candidate_index']], 'b2t')
            if c:
                b2t = {**c, 'conf': 'obs' if v['source'] == 'B2_score' else 'low'}
                base_balls[i] = (c['X'], c['Y'])
        pool = []
        for k, c in enumerate(cs):
            if v and v.get('candidate_index') == k:
                continue
            if 0.05 <= c['score'] < 0.3 and not c.get('struct_reject'):
                cc = to_cand(fr, c, 'low')
                if cc:
                    pool.append(cc)
        frames_in.append({'i': i, 'sus': False, 'reset_before': False, 'b2t': b2t, 'pool': pool, 'persons': fr['boxes'], 'kind': 'sample'})
    states = BT.track(frames_in, S.DIMS)
    e_frames = 0
    if use_e:
        # E: 관측이 없는 표본 근처(추정 중)만, 표본 사이 프레임까지 예측 위치 주변을 다시 찾는다
        keys = sorted(states)
        extra = []
        for fr in frs:
            i = fr['i']
            if i in states and states[i]['st'] == 'obs':
                continue
            d = BT.display_at(states, i, keys)
            if not d or d['st'] != 'est':
                continue
            pp = project(fr['cam'], (d['X'], d['Y'], 0.0))
            if pp is None:
                continue
            half = ROI / 2
            roi = (pp[0] - half, pp[1] - half, pp[0] + half, pp[1] + half)
            cs = S.detect(rng_e, fr, None, roi=roi)
            pool = [c2 for c2 in (to_cand(fr, c, 'E') for c in cs if not struct_reason(c, fr['boxes']) or c['score'] >= 0.3) if c2]
            e_frames += 1
            if i % SAMPLE == 0:
                for f in frames_in:
                    if f['i'] == i:
                        f['pool'] = f['pool'] + pool
            else:
                extra.append({'i': i, 'sus': False, 'reset_before': False, 'b2t': None, 'pool': pool, 'persons': fr['boxes'], 'kind': 'extra'})
        states = BT.track(frames_in + extra, S.DIMS)
    if use_e2:
        # #25 E2: 관측 없는 표본(위치 불명 포함)을 3초 안 화면 관측에서 카메라 보정으로 옮긴 위치 주변에서 다시 찾는다(실제와 같은 규칙)
        from analysis import ball_e2 as E2
        motions = {fr['i']: fr['motion'] for fr in frs}
        obs_px = {i: (tuple(v['px']), 8.0) for i, v in states.items() if v['st'] == 'obs' and v.get('px')}
        for f in frames_in:
            if f['b2t']:
                obs_px[f['i']] = (tuple(f['b2t']['px']), f['b2t']['size'])
        keys = sorted(obs_px)
        byi = {fr['i']: fr for fr in frs}
        added = 0
        for f in frames_in:
            i = f['i']
            if i in obs_px or (states.get(i) or {}).get('st') == 'obs':
                continue
            pr = E2.predict(i, obs_px, keys, motions)
            if pr is None:
                continue
            pred, tau, ref = pr
            fr = byi[i]; cs = []
            e_frames += 1
            if use_e2 in ('ft', 'ft4'):   # #25 3단계: 학습 검출기(ft) 흉내. B 실측 재현율·음성 받아들임에 맞춘 가짜 검출(detect_ft)
                from analysis import ball_ft as F
                b = F.accept(detect_ft(rng_e, fr, pred, tau, ref, E2.rois_for(pred, tau), FT_CAL), pred, tau, ref, FT_CAL['thr'])
                if b:
                    b = {**b, 'bbox_px': [b['px'][0] - b['size'] / 2, b['px'][1] - b['size'] / 2, b['px'][0] + b['size'] / 2, b['px'][1] + b['size'] / 2]}
            else:
                for r in E2.rois_for(pred, tau):
                    cs += S.detect(rng_e, fr, None, roi=(r['x'], r['y'], r['x'] + r['w'], r['y'] + r['h']))
                b = E2.accept(cs, pred, tau, ref, fr['boxes'])
            if b:
                c = to_cand(fr, b, 'E2')
                if c:
                    f['b2t'] = {**c, 'conf': 'obs' if b['score'] >= 0.3 else 'low'}; added += 1
        if use_e2 == 'ft4':   # #25 4단계: 예측 영역 밖 새 관측 흉내(B 실측: 영역 안에서 못 받은 프레임의 영역 밖 재현율, 화면 전체 오검출 프레임 비율)
            for f in frames_in:
                if f['b2t'] or (states.get(f['i']) or {}).get('st') == 'obs':
                    continue
                fr = byi[f['i']]; b = None
                if fr['seen'] and fr['px'] is not None and rng_e.random() < FT4_CAL['out_recall']:
                    sz = fr['size'] * math.exp(rng_e.gauss(0, 0.15)); cx, cy = fr['px'][0] + rng_e.gauss(0, 1.0), fr['px'][1] + rng_e.gauss(0, 1.0)
                    b = {'score': rng_e.uniform(FT4_CAL['thr'], 0.95), 'bbox_px': [cx - sz / 2, cy - sz / 2, cx + sz / 2, cy + sz / 2], 'true': True}
                elif rng_e.random() < FT4_CAL['out_wrong']:
                    cx, cy, sz = rng_e.uniform(0, S.IW), rng_e.uniform(S.IH * 0.25, S.IH), rng_e.uniform(4, 14)
                    b = {'score': rng_e.uniform(FT4_CAL['thr'], 0.9), 'bbox_px': [cx - sz / 2, cy - sz / 2, cx + sz / 2, cy + sz / 2], 'true': False}
                if b:
                    c = to_cand(fr, b, 'FT4')
                    if c and not BT._out_of_pitch(c['X'], c['Y'], S.DIMS, 2.0):
                        f['b2t'] = {**c, 'conf': 'obs'}; added += 1
        if added:
            states = BT.track(frames_in + (extra if use_e else []), S.DIMS)
    return states, base_balls, e_frames


FT4_CAL = {'thr': 0.5, 'out_recall': 0.5, 'out_wrong': 0.02}   # main()에서 analysis/work/issue25/ft/ff-B.json(B 3회째 재사용)으로 덮어쓴다
FT_CAL = {'thr': 0.5, 'recall': 0.9, 'neg': 0.02}   # main()에서 analysis/work/issue25/ft/eval-ft2.json(B 재사용 측정)으로 덮어쓴다


def detect_ft(rng, fr, pred, tau, ref, rois, cal):
    """학습 검출기 흉내(예측 영역 안만): 공이 보이고 영역 안이면 cal['recall'] 확률로 하한 이상 후보(정답 근처),
    그와 별개로 cal['neg'] 확률로 게이트 안 아무 곳에 하한 이상 가짜 후보(크기는 기준 크기 0.6–1.8배). B 가리기의 양성 재현율·음성 받아들임과 같은 뜻."""
    out = []
    inside = lambda p: any(r['x'] <= p[0] < r['x'] + r['w'] and r['y'] <= p[1] < r['y'] + r['h'] for r in rois)
    if fr['seen'] and fr['px'] is not None and inside(fr['px']) and rng.random() < cal['recall']:
        out.append({'score': rng.uniform(cal['thr'], 0.95), 'px': (fr['px'][0] + rng.gauss(0, 1.0), fr['px'][1] + rng.gauss(0, 1.0)),
                    'size': fr['size'] * math.exp(rng.gauss(0, 0.15)), 'true': True})
    if rng.random() < cal['neg']:
        g = 30 + 150 * tau; a = rng.uniform(0, 2 * math.pi); d = g * math.sqrt(rng.random())
        out.append({'score': rng.uniform(cal['thr'], 0.9), 'px': (pred[0] + d * math.cos(a), pred[1] + d * math.sin(a)), 'size': (ref or 8.0) * rng.uniform(0.6, 1.8), 'true': False})
    return out


def evaluate(scenes, seed=7, use_e=True, p=None, use_e2=False):
    rng = random.Random(seed)
    if p:
        BT.P.update(p)
    res = {'new': _acc(), 'base': _acc()}
    by_kind = {}
    per_scene = []
    e_total = 0
    for n_sc, sc in enumerate(scenes):
        states, base_balls, ef = run_scene(sc, rng, use_e, random.Random(seed * 100003 + n_sc), use_e2)
        e_total += ef
        frs = sc['frames']; keys = sorted(states)
        sus = {fr['i']: 0 for fr in frs}
        disp_new = {fr['i']: BT.display_at(states, fr['i'], keys) for fr in frs}
        disp_base = {fr['i']: BT.baseline_display(base_balls, sus, fr['i']) for fr in frs}
        for name, disp in (('new', disp_new), ('base', disp_base)):
            a = res[name]; ka = by_kind.setdefault((sc['kind'], name), _acc())
            for acc in (a, ka):
                _score(acc, sc, frs, disp, name, states if name == 'new' else None)
    return res, by_kind, e_total


def _acc():
    return {'reacq_s': [], 'reacq_err': [], 'reacq_fail': 0, 'episodes': 0, 'est_hit': 0, 'est_n': 0, 'wrong': 0, 'wrong_by': {}, 'shown': 0, 'frames': 0,
            'tp': 0, 'fp': 0, 'fn': 0, 'unknown_frames': 0, 'est_frames': 0, 'loft_err': []}


def _pos(d):
    if d is None:
        return None
    if isinstance(d, tuple):
        return d, 'obs'
    if d['st'] == 'unknown':
        return None
    return (d['X'], d['Y']), d['st']


def _score(acc, sc, frs, disp, name, states):
    ev = dict(sc['events']); t_def = next((f for f, e in sc['events'] if e == 'deflect'), None)
    for fr in frs:
        i = fr['i']; acc['frames'] += 1
        pos = _pos(disp.get(i))
        truth = (fr['X'], fr['Y'])
        if pos:
            acc['shown'] += 1
            if pos[1] == 'est':
                acc['est_frames'] += 1
            e = math.dist(pos[0], truth)
            if e > WRONG_M:
                acc['wrong'] += 1
                why = 'out' if not fr['in_pitch'] else ('occluded' if fr['occluded'] else ('offscreen' if not fr['in_img'] else ('after_deflect' if t_def is not None and 0 <= i - t_def <= 50 else ('in_air' if fr['Z'] > 0.5 else 'visible'))))
                acc['wrong_by'][why] = acc['wrong_by'].get(why, 0) + 1
        elif disp.get(i) is not None:
            acc['unknown_frames'] += 1
        # 표본 프레임 관측 정밀도·재현율(보이는 공만 정답, 2 m)
        if i % SAMPLE == 0:
            obs = pos and pos[1] == 'obs'
            if fr['seen']:
                if obs and math.dist(pos[0], truth) <= REACQ_M:
                    acc['tp'] += 1
                else:
                    acc['fn'] += 1
                    if obs:
                        acc['fp'] += 1
            elif obs:
                acc['fp'] += 1
    # 가림·화면 밖 사건 뒤 재포착
    k = 0
    while k < len(frs):
        if not frs[k]['seen']:
            j = k
            while j < len(frs) and not frs[j]['seen']:
                j += 1
            if j - k >= EPI_MIN and j < len(frs) and frs[j]['in_pitch']:
                acc['episodes'] += 1
                t0 = j
                before = _pos(disp.get(frs[j - 1]['i']))
                d0 = disp.get(frs[j - 1]['i'])
                if before and before[1] == 'est':
                    acc['est_n'] += 1
                    if math.dist(before[0], (frs[j]['X'], frs[j]['Y'])) <= d0['r'] + 1e-9:
                        acc['est_hit'] += 1
                got = None
                for m in range(j, min(len(frs), j + 75)):
                    pos = _pos(disp.get(frs[m]['i']))
                    if pos and pos[1] == 'obs' and math.dist(pos[0], (frs[m]['X'], frs[m]['Y'])) <= REACQ_M:
                        got = m; break
                if got is None:
                    acc['reacq_fail'] += 1
                else:
                    acc['reacq_s'].append((got - t0) / S.FPS)
                    pos = _pos(disp.get(frs[got]['i']))
                    acc['reacq_err'].append(math.dist(pos[0], (frs[got]['X'], frs[got]['Y'])))
            k = j
        else:
            k += 1


def summary(a):
    q = lambda v, p: sorted(v)[min(len(v) - 1, int(p * len(v)))] if v else None
    P = a['tp'] / (a['tp'] + a['fp']) if a['tp'] + a['fp'] else None
    R = a['tp'] / (a['tp'] + a['fn']) if a['tp'] + a['fn'] else None
    return {'episodes': a['episodes'], 'reacq_median_s': q(a['reacq_s'], .5), 'reacq_p90_s': q(a['reacq_s'], .9), 'reacq_fail_3s': a['reacq_fail'],
            'reacq_err_median_m': None if not a['reacq_err'] else round(q(a['reacq_err'], .5), 2), 'reacq_err_p90_m': None if not a['reacq_err'] else round(q(a['reacq_err'], .9), 2),
            'est_hit_rate': None if not a['est_n'] else round(a['est_hit'] / a['est_n'], 3), 'est_n': a['est_n'],
            'wrong_confident_frames': a['wrong'], 'wrong_by': dict(sorted(a['wrong_by'].items())), 'shown_frames': a['shown'], 'frames': a['frames'],
            'est_frames': a['est_frames'], 'sample_precision_2m': None if P is None else round(P, 3), 'sample_recall_2m': None if R is None else round(R, 3)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--scenes', type=int, default=250)
    ap.add_argument('--seed', type=int, default=22)
    ap.add_argument('--out', default=str(ROOT / 'analysis/work/issue22/sim'))
    a = ap.parse_args()
    t = time.time()
    scenes = S.make_scenes(a.scenes, a.seed)
    out = {'scenes': a.scenes, 'seed': a.seed, 'kinds': {k: sum(1 for s in scenes if s['kind'] == k) for k in S.TYPES}, 'det': S.DET, 'params': dict(BT.P)}
    ft = ROOT / 'analysis/work/issue25/ft/eval-ft2.json'
    variants = [('noE', False, False), ('E', True, False), ('E2', False, True), ('E+E2', True, True)]
    if ft.exists():   # #25 3단계: 학습 검출기(ft)를 예측 영역 안에서만(B 재사용 측정값으로 흉내)
        ev = json.loads(ft.read_text(encoding='utf-8'))
        FT_CAL.update(thr=ev['threshold_from_valid'], recall=ev['B_reuse']['recall'], neg=ev['B_reuse']['neg_accept_rate'])
        out['ft_cal'] = dict(FT_CAL)
        variants += [('E2ft', False, 'ft'), ('E+E2ft', True, 'ft')]
        f4 = ROOT / 'analysis/work/issue25/ft/ff-B.json'
        if f4.exists():
            b4 = json.loads(f4.read_text(encoding='utf-8'))
            miss = b4['n'] - b4['tp_in_region']
            FT4_CAL.update(thr=b4['out_thr'], out_recall=b4['tp_out_region'] / max(1, miss), out_wrong=b4['out_wrong_frame_rate'])
            out['ft4_cal'] = dict(FT4_CAL)
            variants += [('E2ft4', False, 'ft4')]
    for label, use_e, use_e2 in variants:
        res, by_kind, ef = evaluate(scenes, use_e=use_e, use_e2=use_e2)
        out[label] = {'all': {k: summary(v) for k, v in res.items()}, 'by_kind': {f'{k}/{n}': summary(v) for (k, n), v in sorted(by_kind.items())}, 'e_frames': ef}
    out['seconds'] = round(time.time() - t, 1)
    Path(a.out).mkdir(parents=True, exist_ok=True)
    (Path(a.out) / 'result.json').write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps({k: out[k] for k in ('kinds', 'seconds')}, ensure_ascii=False))
    for label in [v[0] for v in variants]:
        for n in ('base', 'new'):
            print(label, n, json.dumps(out[label]['all'][n], ensure_ascii=False))


if __name__ == '__main__':
    main()
