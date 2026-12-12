# #68 시간 보간 전후 비교(docs/minimap-temporal-rules.md '재는 법'). 정답 순간은 이미 조정에 쓴 자료라 참고 값이다.
# 프로젝트 폴더에서 Windows Python: python -m analysis.calib65.eval68 --match ID [--before 폴더] [--after 폴더] [--holdout] [--out F]
import sys, os, json, glob, math, argparse
sys.path.insert(0, '.')
sys.path.insert(0, 'analysis/truth64')
import pairjudge as J, balljudge as B, score as S, counts as CN
from analysis.calib65 import tfill as T

HIT_M, WINDOW = S.HIT_M, (0, -1, 1, -2, 2)
HOLD_STEP, HOLD_HALF = 10, 25   # 가림 시험: 관측 표본 10개마다 하나, 앞뒤 25프레임 표본을 가린다(틈 ≥ 50프레임)


def load(d):
    return {fr['i']: fr for fn in sorted(glob.glob(d + '/field-q*-*.json')) for fr in json.load(open(fn, encoding='utf-8'))['frames']}


def ball_any(f):
    bs = [o for o in (f or {}).get('o', []) if o['k'] == 'b']
    return bs[0] if bs else None


def ball_truth(frames, moments, t1, dims):
    r = {'hit': 0, 'den': 0, 'none': 0, 'hit_est': 0}
    for m in moments:
        b = (t1.get(m['id']) or {}).get('ball')
        if not (b and b.get('kind') == 'pos' and 0 <= b['X'] <= dims['length'] and abs(b['Y']) <= dims['width'] / 2): continue
        r['den'] += 1
        p = next((q for q in (ball_any(frames.get(m['frame'] + d)) for d in WINDOW) if q), None)
        if p is None: r['none'] += 1
        elif math.hypot(p['X'] - b['X'], p['Y'] - b['Y']) < HIT_M: r['hit'] += 1; r['hit_est'] += p.get('conf') == 'est'
    return r


def ball_shown(frames):
    ser = [(i, b['X'], b['Y'], b.get('conf')) for i in sorted(frames) for b in [ball_any(frames[i])] if b]
    n, k = B.breaks(ser)
    return {'shown': B.shown(ser), 'share': round(B.shown(ser) / len(frames), 4), 'observed': sum(s[3] != 'est' for s in ser), 'est': sum(s[3] == 'est' for s in ser), 'pairs': n, 'breaks': k}


def players(frames, moments, t1):
    miss = exc = pts = 0
    for m in moments:
        n = t1[m['id']]['n']; p = sum(1 for o in frames.get(m['frame'], {'o': []})['o'] if o['k'] == 'p')
        miss += max(0, n - p); exc += max(0, p - n); pts += p
    steps = jumps = 0; prev = {}; tot = est = 0
    for i in sorted(frames):
        cur = {str(o['key']): (o['X'], o['Y']) for o in frames[i]['o'] if o['k'] == 'p'}
        tot += len(cur); est += sum(1 for o in frames[i]['o'] if o['k'] == 'p' and o.get('est'))
        for k, p in cur.items():
            if k in prev: steps += 1; jumps += math.hypot(p[0] - prev[k][0], p[1] - prev[k][1]) > J.JUMP_M
        prev = cur
    return {'missing': miss, 'excess': exc, 'points_at_moments': pts, 'points': tot, 'est_points': est, 'jump_rate': round(jumps / steps, 6) if steps else None}


def holdout(cfg, frames):
    """관측 표본을 가리고 채운 값과 견준다(사람 정답 없이 재는 추정 오차). 선수 자료는 보간 전 것(frames = 보간 전 지도)."""
    tr = T.tracks_of(frames)
    team = {k: v.get('team') for k, v in json.load(open(cfg['teams'], encoding='utf-8'))['teams'].items()} if cfg.get('teams') else {}
    cid, members = T.chains_of(tr, T.stitch(tr, team)); cpos = T.chain_pos(tr, members)
    ball = {i: (b['X'], b['Y']) for i, f in frames.items() for b in [S.ball_of(f)] if b}
    dims = json.load(open(sorted(glob.glob(cfg['v5'] + '/field-q*-*.json'))[0], encoding='utf-8'))['dims_assumed']
    cands, nf = T.load_cands(cfg, frames, dims); cands, _ = T.clutter(cands, nf)
    fs = sorted(ball); res = {}
    for name, use in (('all', ('path', 'hold', 'lin')), ('no_hold', ('path', 'lin')), ('lin_only', ('lin',))):
        errs, why = [], {}
        for i in fs[::HOLD_STEP]:
            S2 = {j: p for j, p in ball.items() if abs(j - i) > HOLD_HALF and abs(j - i) <= 400}
            C2 = {j: c for j, c in cands.items() if j not in ball and abs(j - i) <= 400}   # 표본이 있던 프레임의 후보는 모두 뺀다(가린 관측이 후보로 되돌아오지 않게)
            add = T.fill_ball(S2, C2, cpos, use=use); o = add.get(i)
            if o is None:   # 고른 경로 후보 사이의 짧은 틈은 앱이 잇는다(같은 식으로 견준다)
                S3 = {**S2, **{j: (q['X'], q['Y']) for j, q in add.items() if q.get('src') == 'path'}}
                lo, hi = max((j for j in S3 if j < i), default=None), min((j for j in S3 if j > i), default=None)
                if lo is not None and hi is not None and hi - lo <= T.APP_GAP and math.hypot(S3[hi][0] - S3[lo][0], S3[hi][1] - S3[lo][1]) / ((hi - lo) / T.FPS) <= B.MAX_SPEED:
                    w = (i - lo) / (hi - lo); o = {'X': S3[lo][0] + (S3[hi][0] - S3[lo][0]) * w, 'Y': S3[lo][1] + (S3[hi][1] - S3[lo][1]) * w, 'why': 'app'}
            if o:
                errs.append(math.hypot(o['X'] - ball[i][0], o['Y'] - ball[i][1])); k = o.get('why') or o['src']; why.setdefault(k, []).append(errs[-1])
        errs.sort(); med = lambda v: round(sorted(v)[len(v) // 2], 2) if v else None
        res[name] = {'hidden': len(fs[::HOLD_STEP]), 'filled': len(errs), 'median_m': med(errs), 'p90_m': round(errs[int(len(errs) * .9)], 2) if errs else None,
                     'within_5m': round(sum(e < HIT_M for e in errs) / len(errs), 3) if errs else None, 'by_why': {k: (len(v), med(v)) for k, v in why.items()}}
    return res


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--match', default='261206_01'); ap.add_argument('--before'); ap.add_argument('--after'); ap.add_argument('--holdout', action='store_true'); ap.add_argument('--out')
    a = ap.parse_args()
    cfg = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'matches.json'), encoding='utf-8'))[a.match]
    maps = {'a': cfg['v5'], 'before': a.before or cfg['out'], 'after': a.after or cfg['fill_out']}
    moments = json.load(open(cfg['moments'], encoding='utf-8'))['moments'] if cfg.get('truth') and os.path.exists(cfg['truth']) else []
    t1 = S.tagged(open(cfg['truth'], encoding='utf-8').read(), 'truth64-json') if moments else {}
    res = {'match': a.match, 'maps': maps}
    for k, d in maps.items():
        fr = load(d); dims = json.load(open(sorted(glob.glob(d + '/field-q*-*.json'))[0], encoding='utf-8'))['dims_assumed']
        res[k] = {'frames': len(fr), 'ball': ball_shown(fr), 'players': players(fr, moments, t1), **({'ball_truth': ball_truth(fr, moments, t1, dims)} if moments else {})}
    if a.holdout: res['holdout'] = holdout(cfg, load(maps['before']))
    b, f = res['before'], res['after']
    res['better'] = {'ball_shown': f['ball']['share'] > b['ball']['share'], 'players_missing': f['players']['missing'] <= b['players']['missing'],
                     **({'ball_hit': f['ball_truth']['hit'] > b['ball_truth']['hit'], 'ball_none': f['ball_truth']['none'] < b['ball_truth']['none']} if moments else {})}
    if a.out: json.dump(res, open(a.out, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print(json.dumps(res, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
