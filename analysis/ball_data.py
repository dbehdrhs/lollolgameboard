"""#22 공 추적 입력 자료: 쿼터마다 5fps 공 표본의 후보(화면 px·경기장 좌표·크기)와 B2t 선택, 프레임 상태(sus·컷·앱 내보냄)를 한 번에 모은다.

원래 검출 자료(analysis/work/full/q*/ball, app/auto-v5/field-*)는 읽기만 한다.
경기장 좌표 변환은 앱 자료(app/auto-v5, v5.5/v5.5d)를 만든 것과 같은 대응을 쓴다(1·2Q map-qN-r3drk, 3·4Q map-qN-r4frk, fit-J, 흰 선 기준 폭 정규화).
같은 B2t 공에서 앱 자료 좌표를 재현하는 비율은 약 89%이고, 나머지도 차이는 1 m 미만이다(기준 화면 일부가 내보낸 뒤 다시 맞춰짐).
그래서 B2t 공 좌표는 앱 자료 값을 그대로 쓰고, 새 후보에만 이 변환을 쓴다.
"""
from __future__ import annotations

import glob
import json
import math
import pickle
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from analysis.board_export import load_chunks, b2t_full  # noqa: E402
from analysis.field_export import ground  # noqa: E402
from analysis.track import is_reset  # noqa: E402

MAPS = {1: 'map-q1-r3drk.json', 2: 'map-q2-r3drk.json', 3: 'map-q3-r4frk.json', 4: 'map-q4-r4frk.json'}
FIT = ROOT / 'analysis/work/field/fit-J.json'
FPS = 25
SAMPLE = 5
CACHE = ROOT / 'analysis/work/issue22/cache'
BALL_D = 0.22   # 공 지름 m


def app_frames(q):
    """앱 자료: 프레임 → {'sus', 'ball': (X, Y, conf) | None}. 머리말(치수·카메라·y_map)."""
    out, hdr = {}, None
    for p in sorted(glob.glob(str(ROOT / f'app/auto-v5/field-q{q}-*.json'))):
        d = json.loads(Path(p).read_text(encoding='utf-8'))
        hdr = hdr or {k: v for k, v in d.items() if k != 'frames'}
        for f in d['frames']:
            b = next((o for o in f['o'] if o['k'] == 'b'), None)
            out[f['i']] = {'sus': f['sus'], 'ball': (b['X'], b['Y'], b['conf']) if b else None}
    return out, hdr


def mapper(q, hdr):
    """화면 px → 판 좌표(m). 앱 자료와 같은 대응·폭 정규화. 대응이 없으면 None."""
    fit = json.loads(FIT.read_text(encoding='utf-8'))
    mp = json.loads((ROOT / 'analysis/work/field' / MAPS[q]).read_text(encoding='utf-8'))
    anc = {int(k): (v['cam'] if 'cam' in v else {'Hg': v['Hg']}) for k, v in mp['anchors'].items()}
    fr = {int(k): v for k, v in mp['frames'].items() if v.get('a') is not None}
    ym, W, ysh = hdr.get('y_map'), hdr['dims_assumed']['width'], hdr.get('y_shift', 0.0)
    bw = 20.16 * fit.get('box_w_scale', 1.0)

    def by(y):
        if not ym:
            return y + ysh
        a, sg, hw, to = abs(y), (1 if y >= 0 else -1), W / 2, ym['touch_obs']
        m = a if a <= bw else (bw + (a - bw) * (hw - bw) / (to - bw) if a <= to else hw + (a - to))
        return sg * m + ysh

    def f(i, p):
        r = fr.get(i)
        if not r:
            return None
        g = ground(anc[r['a']], r['T'], p)
        return None if g is None else (g[0], by(g[1]))
    return f


def build(q, force=False):
    """쿼터 q의 공 표본 자료(캐시). 반환 dict:
    samples: [{i, sus, exported, reset_before, b2t: {'k', 'src'} | None, app_ball, cands: [{k, s, px, size, X, Y, dist, struct}]}]
    camera: (X, Y, Z), dims"""
    CACHE.mkdir(parents=True, exist_ok=True)
    cp = CACHE / f'q{q}.pkl'
    if cp.exists() and not force:
        return pickle.loads(cp.read_bytes())
    frames = load_chunks(ROOT / f'analysis/work/full/q{q}/persons')
    motions = {f['index']: {**f['motion'], 'histL1': f['motion'].get('histL1', 0)} for f in frames if f.get('motion')}
    ball_frames = load_chunks(ROOT / f'analysis/work/full/q{q}/ball')
    fp, gp = ROOT / f'analysis/work/board/ballfeat-q{q}.json', ROOT / f'analysis/work/board/goaldist-q{q}.json'
    feats = json.loads(fp.read_text(encoding='utf-8')) if fp.exists() else None
    goal = json.loads(gp.read_text(encoding='utf-8')) if gp.exists() else None
    stats = {}
    sel, cands_of = b2t_full(frames, ball_frames, motions, ROOT / f'analysis/work/field/map-q{q}-v2.json', FIT, stats, feats, goal)
    app, hdr = app_frames(q)
    to_board = mapper(q, hdr)
    cam = (hdr['camera']['X'], hdr['camera']['Y'], hdr['camera']['Z'])
    persons = {f['index']: [c['bbox_px'] for c in f['modes']['full']['candidates'] if c['raw_class'] == 'person' and c['score'] >= .3]
               for f in frames if 'full' in f.get('modes', {})}
    samples = []
    prev = None
    for i in sorted(sel):
        cs = []
        for k, c in enumerate(cands_of(i)):
            if c['raw_class'] != 'sports_ball' or c['score'] < 0.05 or c.get('in_ignore_region'):
                continue
            b = c['bbox_px']; px = ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)
            g = to_board(i, px)
            d = None if g is None else math.sqrt((g[0] - cam[0]) ** 2 + (g[1] - cam[1]) ** 2 + cam[2] ** 2)
            cs.append({'k': k, 's': round(c['score'], 4), 'px': (round(px[0], 1), round(px[1], 1)), 'size': round(max(b[2] - b[0], b[3] - b[1]), 2),
                       'X': None if g is None else round(g[0], 2), 'Y': None if g is None else round(g[1], 2), 'dist': None if d is None else round(d, 2),
                       'struct': c.get('struct_reject')})
        v = sel[i]
        b2t = {'k': v['candidate_index'], 'src': v['source']} if v['source'] in ('B2_score', 'track_lowscore_candidate') else None
        reset = prev is not None and any(is_reset(motions.get(j)) or motions.get(j) is None for j in range(prev + 1, i + 1))
        a = app.get(i)
        samples.append({'i': i, 'sus': a['sus'] if a else None, 'exported': a is not None, 'reset_before': reset, 'b2t': b2t,
                        'app_ball': a['ball'] if a else None, 'cands': cs, 'persons': [[round(x, 1) for x in p] for p in persons.get(i, [])]})
        prev = i
    out = {'quarter': q, 'samples': samples, 'camera': cam, 'dims': hdr['dims_assumed'], 'struct_stats': stats}
    cp.write_bytes(pickle.dumps(out))
    return out


def holdout_frames():
    """사람 정답 holdout-v2 프레임 {(q, frame)} — 최종 채점 전용(조정·학습에 쓰지 않는다)."""
    h = json.loads((ROOT / 'analysis/work/labels/holdout-v2.json').read_text(encoding='utf-8'))
    return {(f['quarter'], f['frame']) for f in h['frames']}


def near_holdout(q, i, ho, margin=250):
    """조정용 자료에서 뺄 프레임(holdout ±10초)."""
    return any(hq == q and abs(hf - i) <= margin for hq, hf in ho)


PROTECTED = ((7500, 7750), (15000, 15250))


def protected(i):
    return any(a <= i < b for a, b in PROTECTED)


def track_frames(samples, mask=frozenset(), lo=None, hi=None):
    """캐시 표본 → ball_track 입력 프레임. mask에 든 표본은 검출을 모두 지운다(가리기 시험). 앱에 내보내지 않은 프레임은 뺀다."""
    out, pending = [], False
    for s in samples:
        i = s['i']
        if (lo is not None and i < lo) or (hi is not None and i > hi):
            continue
        if not s['exported']:
            pending = True             # 앱에 없는 프레임(보정 실패로 빠진 초)은 추적을 끊는다
            continue
        b2t, pool = None, []
        if i not in mask:
            sel = s['b2t']['k'] if s['b2t'] else None
            for c in s['cands']:
                if c['X'] is None:
                    continue
                if c['k'] == sel:
                    X, Y = (s['app_ball'][0], s['app_ball'][1]) if s['app_ball'] else (c['X'], c['Y'])
                    b2t = {'X': X, 'Y': Y, 'conf': s['app_ball'][2] if s['app_ball'] else ('obs' if c['s'] >= 0.3 else 'low'), 'px': c['px'], 'size': c['size'], 'dist': c['dist'], 's': c['s']}
                elif c['s'] < 0.3 and c['struct'] is None and c['s'] >= 0.05:
                    pool.append({'X': c['X'], 'Y': c['Y'], 's': c['s'], 'size': c['size'], 'dist': c['dist'], 'px': c['px'], 'src': 'low'})
        out.append({'i': i, 'sus': bool(s['sus']), 'reset_before': s['reset_before'] or pending, 'b2t': b2t, 'pool': pool, 'persons': s['persons'], 'kind': 'sample'})
        pending = False
    return out


if __name__ == '__main__':
    for q in [int(x) for x in sys.argv[1:]] or [1, 2, 3, 4]:
        d = build(q, force=True)
        s = d['samples']
        print(q, 'samples', len(s), 'b2t', sum(1 for x in s if x['b2t']), 'exported', sum(x['exported'] for x in s),
              'cands', sum(len(x['cands']) for x in s), 'app_ball', sum(1 for x in s if x['app_ball']))
