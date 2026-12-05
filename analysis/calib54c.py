"""#54 3판(docs/research/calib-54.md 5절): 2판 41조각에 카메라 연속성 조건·대칭 후보 비교를 더하고, 받아들인 후보 전부를 그림 판독 관문에 통과시킨다.

  python.exe -m analysis.calib54c bounds               # 1·3·4Q 정상 사슬에서 구간 길이별 변화량 99% → bounds-r54c.json (커밋 전에 고정)
  python.exe -u -m analysis.calib54c candidates        # 영상 읽기 + GPU → cand-r54c.json, 그림 verify-r54c/(git 밖, reviewer 판독)
  python.exe -u -m analysis.calib54c apply --q 3       # reviewer 판독(verify-r54c/judgment.json)의 맞음·일부만 → map-q3-r54c.json, series, export
  python3 -m analysis.calib54c eval                    # C1–C5(2판과 같은 정의) → eval-r54c.json
"""
import json
import math
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'analysis/work/field'))
from analysis.calib54 import OUT, FIELD, AUTO, FPS, load, status_by_second  # noqa: E402
import analysis.calib54b as B  # noqa: E402

TAG = 'r54c'
L_BINS = ((2, 5), (6, 10), (11, 20), (21, 40), (41, 80), (81, 160), (161, 100000))
L_SAMPLE = (2, 3, 4, 5, 6, 8, 10, 12, 15, 20, 25, 30, 40, 50, 60, 80, 100, 120, 160, 200, 300)
BOUND_PCT = 99
MIN_SAMPLES = 100             # 칸 표본이 이보다 적으면 그 칸 범위 없음 → 그 칸 조각은 버림
NEW_ANCHOR = 3_000_000


APPROX_MAX_PX = 4.0           # 4판 카메라 근사가 오프라인 대응 선 점에서 이 값(중앙값)보다 멀면 쓰지 않는다(4판 REP_MAX)


def x_ofb(cam, T):
    """calib54.x_of에 4판 풀이 범위(tilt −0.6–0.8, |roll| ≤ 0.15, f 500–5000)를 걸고, 근사 오차 중앙값 ≤ 4 px일 때만 돌려준다."""
    from scipy.optimize import least_squares
    from analysis.fieldline61 import frame_px, inside, P
    from analysis.fieldkp61_cam import proj, ROLL_BOUND, F_BOUND
    uv, ok = frame_px(cam, T, P)
    ins = inside(uv, ok)
    if ins.sum() < 40:
        return None
    lo, hi = [-np.inf, -0.6, -ROLL_BOUND, F_BOUND[0]], [np.inf, 0.8, ROLL_BOUND, F_BOUND[1]]
    x0 = np.clip([cam['pan'], cam['tilt'], cam['roll'], cam['f']], np.array(lo) + 1e-9, np.array(hi) - 1e-9)
    r = least_squares(lambda x: (proj(x, P[ins])[0] - uv[ins]).ravel(), x0, bounds=(lo, hi), loss='soft_l1', f_scale=3.0, max_nfev=200)
    e = np.median(np.hypot(*(proj(r.x, P[ins])[0] - uv[ins]).T))
    return r.x if e <= APPROX_MAX_PX else None


def wrap(a):
    return (a + math.pi) % (2 * math.pi) - math.pi


def ok_cams(q):
    """정상 초(제외 구간 밖)의 첫 프레임 대응 → 4판 카메라 근사 {초: x}"""
    mp = load(FIELD / B.MAPS[q])
    anc = {int(k): v['cam'] for k, v in mp['anchors'].items()}
    skip = B.excluded(q)
    out = {}
    for s, v in status_by_second(q).items():
        r = mp['frames'].get(str(s * FPS))
        if v == 'ok' and r and not skip(s * FPS) and 'cam' in mp['anchors'][str(r['a'])]:
            x = x_ofb(anc[r['a']], r['T'])
            if x is not None:
                out[s] = x
    return out


def interp(xa, xb, w):
    """pan(감아 돌림)·tilt·roll 선형, f 로그 선형"""
    d = wrap(xb[0] - xa[0])
    return np.array([wrap(xa[0] + d * w), xa[1] + (xb[1] - xa[1]) * w, xa[2] + (xb[2] - xa[2]) * w, math.exp(math.log(xa[3]) + (math.log(xb[3]) - math.log(xa[3])) * w)])


def dev(x, e):
    return np.array([abs(wrap(x[0] - e[0])), abs(x[1] - e[1]), abs(math.log(x[3]) - math.log(e[3]))])


def bin_of(L):
    return next((i for i, (a, b) in enumerate(L_BINS) if a <= L <= b), None)


def bounds_cmd():
    """5.2: 1·3·4Q 정상 초 a, b(= a + L, 정상), 가운데 m(정상)에서 실제 카메라와 a·b 보간의 차이(|Δpan|, |Δtilt|, |Δlog f|). L 칸별 99% 값."""
    samples = {i: [] for i in range(len(L_BINS))}
    for q in (1, 3, 4):
        xs = ok_cams(q)
        for a in sorted(xs):
            for L in L_SAMPLE:
                b, m = a + L, a + L // 2
                if b in xs and m in xs and m != a:
                    samples[bin_of(L)].append(dev(xs[m], interp(xs[a], xs[b], (m - a) / L)).tolist())
    out = {'pct': BOUND_PCT, 'bins': []}
    for i, (lo, hi) in enumerate(L_BINS):
        s = np.array(samples[i])
        out['bins'].append({'L': [lo, hi], 'n': len(s), 'bound': np.percentile(s, BOUND_PCT, axis=0).round(5).tolist() if len(s) >= MIN_SAMPLES else None})
    (OUT / f'bounds-{TAG}.json').write_text(json.dumps(out, indent=1), encoding='utf-8')
    print(json.dumps(out))


def look_at(C, G):
    d = np.asarray(G, float) - np.asarray(C, float)
    return math.atan2(d[1], d[0]), math.asin(-d[2] / np.linalg.norm(d))


def sym_starts(e, L):
    """기대 카메라가 보는 지면 점 G(광축 ∩ z = 0)의 좌우(X → 2L − X)·상하(Y → −Y)·둘 다 대칭 점을 같은 f·roll로 보는 시작값"""
    from analysis.field_ptz import axes
    from analysis.fieldkp61_cam import C
    zc = np.array(axes(e[0], e[1], e[2])[2])
    if zc[2] >= -1e-6:
        return []
    G = C + (-C[2] / zc[2]) * zc
    out = []
    for name, (gx, gy) in (('mirror_x', (2 * L - G[0], G[1])), ('mirror_y', (G[0], -G[1])), ('mirror_xy', (2 * L - G[0], -G[1]))):
        p, t = look_at(C, (gx, gy, 0.0))
        out.append((name, np.array([p, t, e[2], e[3]])))
    return out


def candidates_cmd():
    import glob
    import cv2
    import torch
    import analysis.fieldline61 as Lm
    from analysis.fieldkp61_train import gpu_lock, load_net
    from analysis.fieldkp61_cam import cam_of
    from analysis.field_export import ground, replay
    from analysis.board_export import load_chunks
    from realign import field_points
    bnd = load(OUT / f'bounds-{TAG}.json')['bins']
    fit = load(FIELD / 'fit-v54b.json')
    half = fit['half_len']
    limit, _ = B.white_limit()
    P6 = field_points(fit, step=0.6)
    gpu_lock()
    dev_ = torch.device('cuda')
    net = load_net(torch.load(ROOT / 'analysis/work/issue61/run6/best.pt', map_location=dev_), dev_)
    allrec = []
    for q in (1, 2, 3, 4):
        mp = load(FIELD / B.MAPS[q])
        anc = {int(k): v['cam'] for k, v in mp['anchors'].items()}
        xs = ok_cams(q)
        oks = sorted(xs)
        boxes = {f['index']: [c['bbox_px'] for c in f['modes']['full']['candidates'] if c['raw_class'] == 'person' and c['score'] >= .3]
                 for f in load_chunks(ROOT / f'analysis/work/full/q{q}/persons')}
        tracks = {f'{seg}:{tid}': d for (seg, tid), d in replay(q)[0].items()}
        cap = cv2.VideoCapture(glob.glob(str(ROOT / 'video' / f'*{q}Q*.mp4'))[0])
        for p in B.pieces(q):
            k = p['k']
            rec = {'q': q, 'secs': [p['secs'][0], p['secs'][-1]], 'k': k, 'anchor_old': p['anchor_old'], 'accepted': False}
            a = max((s for s in oks if s < p['secs'][0]), default=None)
            b = min((s for s in oks if s > p['secs'][-1]), default=None)
            if a is None or b is None:
                rec['why'] = 'no_ok_neighbor_both_sides'
                allrec.append(rec)
                continue
            L = b - a
            bi = bin_of(L)
            bound = bnd[bi]['bound'] if bi is not None else None
            rec.update(ok_before=a, ok_after=b, L=L, bound=bound)
            if bound is None:
                rec['why'] = 'no_bound_for_L'
                allrec.append(rec)
                continue
            e = interp(xs[a], xs[b], (k / FPS - a) / L)
            cap.set(cv2.CAP_PROP_POS_FRAMES, k)
            _, img = cap.read()
            x = torch.from_numpy(cv2.resize(img, (640, 360), interpolation=cv2.INTER_AREA)[..., ::-1].transpose(2, 0, 1).astype(np.float32)[None] / 255.).to(dev_)
            with torch.no_grad():
                prob = np.round(torch.sigmoid(net(x)).float().cpu().numpy()[0, 0] * 255).astype(np.uint8)
            dt = Lm.dt_of(prob)
            if dt is None:
                rec['why'] = 'no_lines'
                allrec.append(rec)
                continue
            cands = []
            for name, x0 in [('expected', e)] + sym_starts(e, half):
                xa, res, n = Lm.align(x0, dt, nfev=B.NFEV)
                dn = float(np.max(dev(xa, e) / np.maximum(bound, 1e-9)))
                cands.append({'start': name, 'x': xa.tolist(), 'res': round(res, 3), 'n': n, 'dn': round(dn, 3), 'fit': bool(n >= Lm.MIN_PTS and res <= B.R61)})
            rec['cands'] = [{k_: v for k_, v in c.items() if k_ != 'x'} for c in cands]
            fits = sorted([c for c in cands if c['fit']], key=lambda c: c['dn'])
            if not fits or fits[0]['dn'] > 1:
                rec['why'] = 'no_fit_within_continuity' if fits else 'no_fit'
                allrec.append(rec)
                continue
            best = fits[0]
            xb = np.array(best['x'])
            other = [c for c in fits[1:] if c['dn'] <= 1 and float(np.max(dev(np.array(c['x']), xb) / np.maximum(bound, 1e-9))) > 1]
            if other:
                rec['why'] = 'ambiguous'
                allrec.append(rec)
                continue
            cam = cam_of(xb)
            wpx = B.white_px(img, boxes.get(k, []), cam, np.eye(3).tolist(), P6)
            Tk = np.array(mp['frames'][str(k)]['T'])
            frames = {s * FPS + j for s in p['secs'] for j in range(FPS) if mp['frames'].get(str(s * FPS + j), {}).get('a') == p['anchor_old']}
            Tn = {f: (np.linalg.inv(Tk) @ np.array(mp['frames'][str(f)]['T'])).tolist() for f in frames}
            nb, bb = B.speed_rate(frames, lambda f: (anc[p['anchor_old']], mp['frames'][str(f)]['T']), tracks, ground)
            na, ba = B.speed_rate(frames, lambda f: (cam, Tn[f]), tracks, ground)
            ok = wpx is not None and wpx <= limit and na > 0 and ba / na <= bb / max(nb, 1)
            rec.update(chosen=best['start'], res=best['res'], dn=best['dn'], white_px=wpx, speed_before=[nb, bb], speed_after=[na, ba], frames=len(frames), accepted=bool(ok),
                       cam=cam, **({} if ok else {'why': 'white_or_speed'}))
            allrec.append(rec)
    (OUT / f'cand-{TAG}.json').write_text(json.dumps(allrec, indent=1), encoding='utf-8')
    draw_all([r for r in allrec if r['accepted']])
    from collections import Counter
    print('pieces', len(allrec), 'accepted', sum(r['accepted'] for r in allrec), Counter(r.get('why') for r in allrec if not r['accepted']))


def draw_all(acc):
    """받아들인 후보 전부: k 프레임 위에 새 카메라 선(초록)·원래 대응 선(빨강)·흰 격자. git 밖. 판독은 reviewer."""
    import glob
    import cv2
    from analysis.fieldline61 import frame_px, SEGS
    d = OUT / f'verify-{TAG}'
    d.mkdir(parents=True, exist_ok=True)
    items = []
    for n, r in enumerate(sorted(acc, key=lambda r: (r['q'], r['k']))):
        q, k = r['q'], r['k']
        mp = load(FIELD / B.MAPS[q])
        cap = cv2.VideoCapture(glob.glob(str(ROOT / 'video' / f'*{q}Q*.mp4'))[0])
        cap.set(cv2.CAP_PROP_POS_FRAMES, k)
        _, img = cap.read()
        old = mp['frames'][str(k)]
        for cam, T, col in ((mp['anchors'][str(old['a'])]['cam'], old['T'], (0, 0, 255)), (r['cam'], np.eye(3).tolist(), (0, 255, 0))):
            for seg in SEGS:
                uv, ok = frame_px(cam, T, seg)
                pts = [tuple(int(round(v)) for v in pt) for pt, g in zip(uv, ok) if g and abs(pt[0]) < 5000 and abs(pt[1]) < 5000]
                for a, b in zip(pts, pts[1:]):
                    cv2.line(img, a, b, col, 2)
        for x in range(0, 1280, 160):
            cv2.line(img, (x, 0), (x, 719), (255, 255, 255), 1)
        for y in range(0, 720, 90):
            cv2.line(img, (0, y), (1279, y), (255, 255, 255), 1)
        name = f'{n + 1:02d}-q{q}-f{k}.jpg'
        ok, buf = cv2.imencode('.jpg', img)   # 한글 경로라 imwrite가 조용히 실패한다
        assert ok
        buf.tofile(str(d / name))
        items.append({'file': name, 'q': q, 'frame': k, 'secs': r['secs'], 'res': r['res'], 'white_px': r['white_px'], 'dn': r['dn'], 'chosen': r['chosen']})
    (d / 'index.json').write_text(json.dumps({'note': 'green = new anchor camera, red = original mapping; white grid 160 px × 90 px. Not committed. '
                                                      'reviewer writes judgment.json: {file: "correct" | "partial" | "wrong" | "unknown"}', 'items': items}, ensure_ascii=False, indent=1), encoding='utf-8')
    print('drawn', len(items), d)


def apply_cmd(q):
    """5.4: 판독이 correct·partial인 후보만 넣는다(2판과 같은 대응 바꾸기) → 지표 다시 → 내보내기"""
    judg = load(OUT / f'verify-{TAG}' / 'judgment.json')
    items = {(it['q'], it['frame']): it['file'] for it in load(OUT / f'verify-{TAG}' / 'index.json')['items']}
    mp = load(FIELD / B.MAPS[q])
    new_anchors, new_frames, used = {}, {}, []
    for r in load(OUT / f'cand-{TAG}.json'):
        if r['q'] != q or not r['accepted'] or judg.get(items[(q, r['k'])]) not in ('correct', 'partial'):
            continue
        k = r['k']
        Tk = np.array(mp['frames'][str(k)]['T'])
        new_anchors[str(NEW_ANCHOR + k)] = {'frame': str(k), 'quality': '#54 r54c line-aligned anchor (continuity + picture gate)', 'cam': r['cam']}
        for s in range(r['secs'][0], r['secs'][1] + 1):
            for j in range(FPS):
                f = s * FPS + j
                v = mp['frames'].get(str(f))
                if v and v.get('a') == r['anchor_old']:
                    new_frames[str(f)] = {**v, 'a': NEW_ANCHOR + k, 'T': (np.linalg.inv(Tk) @ np.array(v['T'])).tolist(), 'how': (v.get('how') or '') + '+' + TAG}
        used.append(k)
    out = dict(mp)
    out['anchors'] = {**mp['anchors'], **new_anchors}
    out['frames'] = {**mp['frames'], **new_frames}
    out[TAG] = {'note': '#54 3판 (docs/research/calib-54.md 5절)', 'anchors': used}
    (OUT / f'map-q{q}-{TAG}.json').write_text(json.dumps(out), encoding='utf-8')
    print(q, 'anchors', len(used), 'frames', len(new_frames))
    B.TAG = TAG
    B.series_cmd(q)
    B.export_cmd(q)


def eval_cmd():
    B.TAG = TAG
    B.eval_cmd()


if __name__ == '__main__':
    cmd = sys.argv[1]
    q = int(sys.argv[sys.argv.index('--q') + 1]) if '--q' in sys.argv else None
    {'bounds': bounds_cmd, 'candidates': candidates_cmd, 'apply': lambda: apply_cmd(q), 'eval': eval_cmd}.get(cmd, lambda: sys.exit(__doc__))()
