"""#22 B: 실제 영상 '가리기 시험'. 공이 확실히 이어 보이는 구간의 검출을 일부러 0.4–2초 지우고,
기존 방식(B2t + 현재 표시)과 새 추적이 지운 구간을 어떻게 보이는지 같은 표본 짝으로 비교한다.

구간 고르기(사람 판정 없음, 숫자만):
- 1–4Q 5fps 표본에서 B2t 관측이 점수 ≥0.3(B2)으로 연달아 있고, 앱에 내보낸 프레임이며, 보정 의심(sus)·컷이 없고,
  이웃 표본 사이 속도 ≤20 m/s, 가속 변화가 작은(이웃 속도 차 ≤6 m/s) 구간
- 지울 길이 2–10표본(0.4–2.0초) + 앞 3표본 + 뒤 3표본이 모두 이 조건을 만족
- holdout-v2 ±10초, 보호 구간은 뺀다. 구간끼리 겹치지 않는다. seed 고정 무작위
정답 = 지우기 전 B2t 공 위치(같은 자료의 높은 점수 관측. 사람 정답 아님). 그래서 쉬운 경우에 치우친다(진짜 가림보다 쉬움).
E 재탐색은 이 시험에 넣지 않는다(실제 영상에서는 지운 구간에도 공이 보여 E가 찾아 버리므로).
사용: python3 analysis/ball_eval_mask.py --n 60 --out analysis/work/issue22/mask
"""
from __future__ import annotations

import argparse
import json
import math
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from analysis import ball_data as D  # noqa: E402
from analysis import ball_track as BT  # noqa: E402

PRE, POST = 3, 3
WRONG_M = 5.0


def smooth_runs(q, samples, ho):
    """조건을 만족하는 연속 표본 구간들 [(시작 index, 끝 index)] (samples 목록 위치)."""
    ok = []
    for k, s in enumerate(samples):
        good = (s['exported'] and not s['sus'] and s['b2t'] and s['b2t']['src'] == 'B2_score' and s['app_ball']
                and not D.near_holdout(q, s['i'], ho) and not D.protected(s['i']))
        if good and k > 0:
            p = samples[k - 1]
            good = s['i'] - p['i'] == D.SAMPLE and not s['reset_before']
        ok.append(bool(good))
    runs, k = [], 0
    while k < len(samples):
        if ok[k]:
            j = k
            while j + 1 < len(samples) and ok[j + 1]:
                j += 1
            runs.append((k, j)); k = j + 1
        else:
            k += 1
    out = []
    for a, b in runs:   # 속도·가속 조건으로 더 자른다
        seg = [a]
        for k in range(a + 1, b + 1):
            p0, p1 = samples[k - 1]['app_ball'], samples[k]['app_ball']
            v1 = math.hypot(p1[0] - p0[0], p1[1] - p0[1]) / 0.2
            dv = 0.0
            if k - 1 > seg[0]:
                pm = samples[k - 2]['app_ball']
                v0 = ((p0[0] - pm[0]) / 0.2, (p0[1] - pm[1]) / 0.2)
                dv = math.hypot((p1[0] - p0[0]) / 0.2 - v0[0], (p1[1] - p0[1]) / 0.2 - v0[1])
            if v1 <= 20 and dv <= 6:
                seg.append(k)
            else:
                if len(seg) >= PRE + 2 + POST:
                    out.append((seg[0], seg[-1]))
                seg = [k]
        if len(seg) >= PRE + 2 + POST:
            out.append((seg[0], seg[-1]))
    return out


def pick_windows(n, seed=22):
    ho = D.holdout_frames()
    rng = random.Random(seed)
    cands = []
    for q in (1, 2, 3, 4):
        smp = D.build(q)['samples']
        for a, b in smooth_runs(q, smp, ho):
            cands.append((q, a, b))
    rng.shuffle(cands)
    wins, used = [], {}
    k = 0
    while len(wins) < n and k < 50 * n:
        L = 2 + (len(wins) % 9)          # 지울 길이 2–10표본(0.4–2.0초)을 고르게
        k += 1
        fit = [(q, a, b) for q, a, b in cands if b - a + 1 >= PRE + L + POST]
        if not fit:
            continue
        q, a, b = fit[rng.randrange(len(fit))]
        start = rng.randint(a + PRE, b - POST - L + 1)
        r = (start - PRE, start + L + POST)
        if any(not (r[1] < u[0] or r[0] > u[1]) for u in used.get(q, [])):
            continue
        used.setdefault(q, []).append(r)
        smp = D.build(q)['samples']
        p0, p1 = smp[start - 1]['app_ball'], smp[start + L]['app_ball']
        wins.append({'q': q, 'start': start, 'len': L, 'speed_mps': round(math.hypot(p1[0] - p0[0], p1[1] - p0[1]) / ((L + 1) * 0.2), 2)})
    return wins


def run(wins):
    rows = []
    for w in wins:
        smp = D.build(w['q'])['samples']
        masked = [smp[k]['i'] for k in range(w['start'], w['start'] + w['len'])]
        truth = {smp[k]['i']: smp[k]['app_ball'][:2] for k in range(w['start'] - PRE, w['start'] + w['len'] + POST)}
        lo, hi = masked[0] - 250, masked[-1] + 250
        frames = D.track_frames(smp, frozenset(masked), lo, hi)
        states = BT.track(frames, D.build(w['q'])['dims'])
        # 기준선: 앱 공(B2t)에서 지운 표본만 뺀 뒤 현재 표시 규칙(25fps 프레임 단위)
        balls = {s['i']: s['app_ball'][:2] for s in smp if s['app_ball'] and lo <= s['i'] <= hi and s['i'] not in set(masked)}
        sus = {}
        for s in smp:
            if lo <= s['i'] <= hi and s['exported']:
                for f in range(s['i'], s['i'] + D.SAMPLE):
                    sus[f] = s['sus']
        row = {'q': w['q'], 'frames': [masked[0], masked[-1]], 'len_s': round(w['len'] * 0.2, 1), 'speed_mps': w['speed_mps'], 'new': [], 'base': []}
        for i in masked:
            t = truth[i]
            s = states.get(i)
            if s and s['st'] != 'unknown':
                e = math.dist((s['X'], s['Y']), t)
                row['new'].append({'i': i, 'st': s['st'], 'err': round(e, 2), 'r': s.get('r', 0), 'hit': e <= s.get('r', 0) + 1e-9 if s['st'] == 'est' else None})
            else:
                row['new'].append({'i': i, 'st': 'unknown', 'why': s.get('why') if s else None})
            b = BT.baseline_display(balls, sus, i)
            row['base'].append({'i': i, 'st': 'shown' if b else 'none', **({'err': round(math.dist(b, t), 2)} if b else {})})
        # 재등장(지운 구간 다음 첫 표본): 그 직전 추정 범위가 재등장 위치를 포함하는지, 재등장 표본에서 obs가 2 m 안인지
        nxt = smp[w['start'] + w['len']]['i']
        last = states.get(masked[-1])
        row['reappear'] = {'i': nxt, 'prev_est_hit': (math.dist((last['X'], last['Y']), truth[nxt]) <= last['r']) if last and last['st'] == 'est' else None,
                           'new_obs_ok': bool(states.get(nxt) and states[nxt]['st'] == 'obs' and math.dist((states[nxt]['X'], states[nxt]['Y']), truth[nxt]) <= 2.0),
                           'base_ok': bool(BT.baseline_display(balls, sus, nxt) and math.dist(BT.baseline_display(balls, sus, nxt), truth[nxt]) <= 2.0)}
        rows.append(row)
    return rows


def summarize(rows):
    q = lambda v, p: None if not v else round(sorted(v)[min(len(v) - 1, int(p * len(v)))], 2)
    est = [x for r in rows for x in r['new'] if x['st'] == 'est']
    new_shown = [x for r in rows for x in r['new'] if x['st'] != 'unknown']
    base_shown = [x for r in rows for x in r['base'] if x['st'] == 'shown']
    n_masked = sum(len(r['new']) for r in rows)
    re_est = [r['reappear']['prev_est_hit'] for r in rows if r['reappear']['prev_est_hit'] is not None]
    by_len = {}
    for r in rows:
        k = 'short(≤0.8s)' if r['len_s'] <= 0.8 else ('mid(1.0–1.4s)' if r['len_s'] <= 1.4 else 'long(1.6–2.0s)')
        d = by_len.setdefault(k, {'windows': 0, 'masked': 0, 'new_est': 0, 'new_est_hit': 0, 'new_wrong': 0, 'base_shown': 0, 'base_wrong': 0})
        d['windows'] += 1; d['masked'] += len(r['new'])
        for x in r['new']:
            if x['st'] == 'est':
                d['new_est'] += 1; d['new_est_hit'] += bool(x['hit'])
            if x['st'] != 'unknown' and x['err'] > WRONG_M:
                d['new_wrong'] += 1
        for x in r['base']:
            if x['st'] == 'shown':
                d['base_shown'] += 1; d['base_wrong'] += x['err'] > WRONG_M
    sp = sorted(r['speed_mps'] for r in rows)
    return {'windows': len(rows), 'masked_samples': n_masked, 'speed_mps_p10_p50_p90': [q(sp, .1), q(sp, .5), q(sp, .9)], 'fast_windows_ge5mps': sum(v >= 5 for v in sp),
            'new': {'shown': len(new_shown), 'est': len(est), 'est_hit_rate': None if not est else round(sum(bool(x['hit']) for x in est) / len(est), 3),
                    'est_err_median_m': q([x['err'] for x in est], .5), 'est_err_p90_m': q([x['err'] for x in est], .9),
                    'wrong_confident': sum(1 for x in new_shown if x['err'] > WRONG_M), 'reappear_prev_est_hit_rate': None if not re_est else round(sum(re_est) / len(re_est), 3), 'reappear_prev_est_n': len(re_est),
                    'reappear_obs_ok': sum(r['reappear']['new_obs_ok'] for r in rows)},
            'base': {'shown': len(base_shown), 'err_median_m': q([x['err'] for x in base_shown], .5), 'err_p90_m': q([x['err'] for x in base_shown], .9),
                     'wrong_confident': sum(1 for x in base_shown if x['err'] > WRONG_M), 'reappear_ok': sum(r['reappear']['base_ok'] for r in rows)},
            'by_length': by_len}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--n', type=int, default=60)
    ap.add_argument('--seed', type=int, default=22)
    ap.add_argument('--out', default=str(ROOT / 'analysis/work/issue22/mask'))
    a = ap.parse_args()
    wins = pick_windows(a.n, a.seed)
    rows = run(wins)
    sm = summarize(rows)
    Path(a.out).mkdir(parents=True, exist_ok=True)
    (Path(a.out) / 'result.json').write_text(json.dumps({'seed': a.seed, 'params': dict(BT.P), 'summary': sm, 'windows': rows}, ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps(sm, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
