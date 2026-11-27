"""#25 학습형 공 검출기 자료 계획(사람 표시 없음). WSL python에서 공 위치 목록만 만든다. 영상 해독·잘라내기는 학습 venv의 build_ball_crops.py가 한다.

의사 정답(공 위치, 화면 px):
- sample: 5fps 표본의 B2 공(점수 ≥0.5)이면서 #22 추적에서 관측(obs)으로 남고(크기 일관성·튀는 관측 제거 통과),
  0.4초 안 이웃 관측과 위치가 이어지는 것(경기장 좌표 평균 속도 ≤20 m/s)
- interp: 이어지는 두 sample(5프레임 간격) 사이 1–4프레임. 앞뒤 점을 카메라 보정으로 그 프레임에 옮겨 시간 비례로 섞는다.
  두 점을 서로의 프레임으로 옮긴 차이가 40 px 넘으면(직선 이동 아님) 쓰지 않는다.
제외(학습·valid 모두):
- holdout-v2 각 프레임 ±10초, 보호 구간 300–310·600–610초(±10초)
- B 가리기 58구간(평가용) ±3초
- 사용자 재생 평가 6장면 ±10초
- valid(모델 고르기 전용): 각 쿼터 900–960초. 학습에 넣지 않는다.
한계: 의사 정답은 지금 검출기가 높은 점수로 찾은 공이라 쉬운 공에 치우친다. 먼·흐린 공은 잘라낸 영역을 줄여(축소) 작게 보이게 하고 흐림을 넣어 흉내 낸다.
사용: python3 analysis/ball_learn_data.py → analysis/work/issue25/learn/plan.json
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

OUT = ROOT / 'analysis/work/issue25/learn'
DEV = (22500, 24000)       # 900–960초
FPS = 25


def windows_excl():
    ex = {q: [] for q in (1, 2, 3, 4)}
    for (q, f) in D.holdout_frames():
        ex[q].append((f - 250, f + 250, 'holdout'))
    for q in ex:
        for a, b in D.PROTECTED:
            ex[q].append((a - 250, b + 250, 'protected'))
    for w in M.pick_windows(63, 22):
        smp = D.build(w['q'])['samples']
        a, b = smp[w['start']]['i'], smp[w['start'] + w['len'] - 1]['i']
        ex[w['q']].append((a - 75, b + 75, 'B'))
    return ex


def in_ex(ex, q, i, kinds=None):
    return any(a <= i <= b and (kinds is None or k in kinds) for a, b, k in ex[q])


def pick_scenes(ex):
    """3·4Q '먼 공' 3, '빠른 공' 3 (8초 창, 2초 간격으로 훑음). 기존 검출이 적은 창을 고른다."""
    cands = {'far': [], 'fast': []}
    for q in (3, 4):
        d = D.build(q); cam = d['camera']
        smp = [s for s in d['samples'] if s['exported']]
        by = {s['i']: s for s in smp}
        lo, hi = smp[0]['i'], smp[-1]['i']
        for start in range(lo, hi - 200, 50):
            end = start + 200
            if in_ex(ex, q, start) or in_ex(ex, q, end) or (DEV[0] - 250 <= end and start <= DEV[1] + 250):
                continue
            ss = [by[i] for i in range(start - start % 5, end, 5) if i in by]
            if len(ss) < 30:
                continue
            sus = sum(1 for s in ss if s['sus']) / len(ss)
            obs = [s for s in ss if s['app_ball']]
            cov = len(obs) / len(ss)
            if sus > 0.2 or len(obs) < 4:
                continue
            dist = sorted(math.dist(s['app_ball'][:2], cam[:2]) for s in obs)
            med = dist[len(dist) // 2]
            sp = [math.dist(a['app_ball'][:2], b['app_ball'][:2]) / ((b['i'] - a['i']) / FPS) for a, b in zip(obs, obs[1:]) if b['i'] - a['i'] == 5]
            vmax = max([v for v in sp if v <= 35], default=0)   # 35 m/s 넘는 쌍은 오검출 점프로 보고 뺀다
            if med >= 55 and cov <= 0.5:
                cands['far'].append((cov, -med, q, start, round(med, 1), round(cov, 2), round(vmax, 1)))
            if 15 <= vmax <= 35 and cov <= 0.6:
                cands['fast'].append((-vmax, cov, q, start, round(med, 1), round(cov, 2), round(vmax, 1)))
    out = []
    for kind in ('far', 'fast'):
        got = []
        for c in sorted(cands[kind]):
            q, start = c[2], c[3]
            if any(g['q'] == q and abs(g['start'] - start) < 750 for g in got + out):
                continue
            got.append({'kind': kind, 'q': q, 'start': start, 'end': start + 200, 't0_s': round(start / FPS, 1), 't1_s': round((start + 200) / FPS, 1),
                        'ball_dist_median_m': c[4], 'old_coverage': c[5], 'max_speed_mps': c[6]})
            if len(got) == 3:
                break
        out += got
    return out


def main():
    ex = windows_excl()
    scenes = pick_scenes(ex)
    for s in scenes:
        ex[s['q']].append((s['start'] - 250, s['end'] + 250, 'user_scene'))
    labels, counts = [], {}
    for q in (1, 2, 3, 4):
        d = D.build(q)
        mo, _ = E2.motions_of(q)
        st = BT.track(D.track_frames(d['samples']), d['dims'])
        good = {}
        for s in d['samples']:
            i = s['i']; v = st.get(i)
            if not (s['b2t'] and s['b2t']['src'] == 'B2_score' and v and v['st'] == 'obs' and str(v.get('src', '')).startswith('b2t')):
                continue
            c = next(c for c in s['cands'] if c['k'] == s['b2t']['k'])
            if c['s'] < 0.5:
                continue
            good[i] = (c['px'], c['size'], (v['X'], v['Y']))
        ok = {}
        for i, (px, size, xy) in good.items():
            for j in (i - 5, i + 5, i - 10, i + 10):
                if j in good and math.dist(xy, good[j][2]) <= 20 * abs(j - i) / FPS + 2:
                    ok[i] = (px, size); break
        cnt = {'sample': 0, 'interp': 0, 'valid': 0, 'excluded': 0}
        for i, (px, size) in ok.items():
            if in_ex(ex, q, i):
                cnt['excluded'] += 1; continue
            split = 'valid' if DEV[0] <= i < DEV[1] else 'train'
            labels.append({'q': q, 'i': i, 'px': [round(px[0], 1), round(px[1], 1)], 'size': size, 'kind': 'sample', 'split': split})
            cnt['valid' if split == 'valid' else 'sample'] += 1
            j = i + 5
            if j in ok and split == 'train' and not in_ex(ex, q, j):
                fwd, back = E2.carry(px, i, j, mo), E2.carry(ok[j][0], j, i, mo)
                if fwd is None or back is None or math.dist(fwd, ok[j][0]) > 40:
                    continue
                for f in range(i + 1, j):
                    a, b = E2.carry(px, i, f, mo), E2.carry(ok[j][0], j, f, mo)
                    if a is None or b is None:
                        break
                    w = (f - i) / 5
                    labels.append({'q': q, 'i': f, 'px': [round(a[0] + (b[0] - a[0]) * w, 1), round(a[1] + (b[1] - a[1]) * w, 1)],
                                   'size': round(size + (ok[j][1] - size) * w, 2), 'kind': 'interp', 'split': 'train'})
                    cnt['interp'] += 1
        counts[q] = cnt
        print(q, cnt, flush=True)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / 'plan.json').write_text(json.dumps({'rules': __doc__, 'scenes': scenes, 'counts': counts, 'exclusions': {q: [(a, b, k) for a, b, k in v] for q, v in ex.items()}, 'labels': labels}, ensure_ascii=False), encoding='utf-8')
    print(json.dumps(scenes, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
