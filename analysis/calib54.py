"""#54 경기장 보정 빈 구간·의심 원인 분류(docs/research/calib-54.md). 원 자료(app/auto-v5, analysis/work/field/map-*)는 읽기만 한다.

  python.exe -u -m analysis.calib54 signals --q 1     # 영상 읽기 + GPU(#61 run6 선 분할) → analysis/work/issue54/signals-q1.json
  python3 -m analysis.calib54 classify                # 1·2Q 초별 상태·원인 → analysis/work/issue54/classify.json
  python.exe -u -m analysis.calib54 refine --q 1      # 1.4 선 정렬 다듬기(영상 읽기 + GPU) → map-q1-r54.json
  python.exe -u -m analysis.calib54 series --q 1      # 바뀐 초만 1초 흰 선 지표 다시(series_map과 같은 식) → series-q1-r54.json
  python3 -m analysis.calib54 export --q 1            # field_export(앱 자료 인자 그대로) → auto-r54/
  python3 -m analysis.calib54 eval                    # 1.5 C1–C5 → eval.json
"""
import json
import math
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
OUT = ROOT / 'analysis/work/issue54'
FIELD = ROOT / 'analysis/work/field'
AUTO = ROOT / 'app/auto-v5'
FPS = 25
MOTION_DF = 5                  # 움직임: 초 첫 프레임 ±5프레임(0.4초 간격)
SERIES = {1: 'series-q1-r3d.json', 2: 'series-q2-r3d.json'}
GOALSUS = {1: 'goalsus-q1-r3d.json', 2: 'goalsus-q2-r3d.json'}
MAPS = {1: 'map-q1-r3drk.json', 2: 'map-q2-r3drk.json'}
PROTECTED = ((7500, 7750), (15000, 15250))
LINE_PCT, MOTION_PCT = 5, 95   # 문턱: 정상 초(홀드아웃 ±10초 밖) 분포의 5% / 95% 값
CATS = ('line_not_visible', 'fast_motion_zoom', 'anchor_misfit', 'other')


def load(p):
    return json.loads(Path(p).read_text(encoding='utf-8'))


def protected(f):
    return any(a <= f < b for a, b in PROTECTED)


def signals_cmd(q):
    """초마다(첫 프레임 t = 초·25): 선 분할 중심선 점 수(#61 run6, 640×360), t−5 → t+5 유사 변환(이동 px@1280, 확대 비). 영상 프레임은 저장하지 않는다."""
    import glob
    import cv2
    import numpy as np
    import torch
    from analysis.fieldkp61_train import gpu_lock, load_net
    from analysis.fieldline61 import ridge
    from analysis.board_export import load_chunks
    cap = cv2.VideoCapture(glob.glob(str(ROOT / 'video' / f'*{q}Q*.mp4'))[0])
    n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    boxes = {f['index']: [c['bbox_px'] for c in f['modes']['full']['candidates'] if c['raw_class'] == 'person' and c['score'] >= .3]
             for f in load_chunks(ROOT / f'analysis/work/full/q{q}/persons')}
    want = {}
    for s in range(n // FPS + 1):
        t = s * FPS
        fs = (t - MOTION_DF, t, t + MOTION_DF)
        if any(protected(f) for f in fs) or fs[0] < 0 or fs[2] >= n:
            continue
        for f in fs:
            want.setdefault(f, []).append(s)
    gpu_lock()
    dev = torch.device('cuda')
    net = load_net(torch.load(ROOT / 'analysis/work/issue61/run6/best.pt', map_location=dev), dev)
    orb = cv2.ORB_create(1500)
    gray, line_in, res = {}, [], {}

    def mask_of(f):
        m = np.full((360, 640), 255, np.uint8)
        for b in boxes.get(f, []):
            x0, y0, x1, y1 = [int(round(v / 2)) for v in b]
            m[max(0, y0 - 2):y1 + 3, max(0, x0 - 3):x1 + 3] = 0
        m[315:, :150] = 0
        m[315:, 530:] = 0
        return m

    def flush():
        if not line_in:
            return
        x = torch.from_numpy(np.stack([im[..., ::-1].transpose(2, 0, 1) for _, im in line_in]).astype(np.float32) / 255.).to(dev)
        with torch.no_grad():
            p = torch.sigmoid(net(x)).float().cpu().numpy()[:, 0]
        for (s, _), pr in zip(line_in, p):
            res.setdefault(s, {})['ridge'] = int(ridge(np.round(pr * 255).astype(np.uint8)).sum())
        line_in.clear()

    last = max(want)
    for f in range(last + 1):
        ok = cap.grab()
        if not ok:
            break
        if f not in want:
            continue
        _, img = cap.retrieve()
        im = cv2.resize(img, (640, 360), interpolation=cv2.INTER_AREA)
        g = cv2.cvtColor(im, cv2.COLOR_BGR2GRAY)
        for s in want[f]:
            t = s * FPS
            if f == t:
                line_in.append((s, im))
                if len(line_in) == 16:
                    flush()
            if f == t - MOTION_DF:
                gray[s] = (g, mask_of(f))
            if f == t + MOTION_DF and s in gray:
                g0, m0 = gray.pop(s)
                k0, d0 = orb.detectAndCompute(g0, m0)
                k1, d1 = orb.detectAndCompute(g, mask_of(f))
                mv = {'motion_ok': False}
                if d0 is not None and d1 is not None and len(k0) >= 50 and len(k1) >= 50:
                    mt = cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=True).match(d0, d1)
                    if len(mt) >= 30:
                        A, inl = cv2.estimateAffinePartial2D(np.float32([k0[m.queryIdx].pt for m in mt]), np.float32([k1[m.trainIdx].pt for m in mt]),
                                                             method=cv2.RANSAC, ransacReprojThreshold=2.0)
                        if A is not None and inl is not None and int(inl.sum()) >= 20:
                            c = A @ np.array([320.0, 180.0, 1.0]) - np.array([320.0, 180.0])
                            mv = {'motion_ok': True, 'shift_px': round(float(np.hypot(*c)) * 2, 2), 'zoom': round(float(math.log(math.hypot(A[0, 0], A[1, 0]))), 4), 'inl': int(inl.sum())}
                res.setdefault(s, {}).update(mv)
    flush()
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f'signals-q{q}.json').write_text(json.dumps({str(k): v for k, v in sorted(res.items())}), encoding='utf-8')
    print(q, len(res))


def status_by_second(q, d=AUTO):
    """앱 자료(d)의 초 첫 프레임: ok(내보냄, sus 0) / sus / gap(안 내보냄)"""
    import glob
    fr = {}
    for p in sorted(glob.glob(str(d / f'field-q{q}-*.json'))):
        for f in load(p)['frames']:
            if f['i'] % FPS == 0:
                fr[f['i'] // FPS] = 'sus' if f['sus'] else 'ok'
    return fr


def raw_reasons(q, sec, st):
    """field_export 규칙으로 본 직접 이유(앱 자료를 만든 인자, 10.1절 재현 확인)"""
    series = {s['sec']: s for s in load(FIELD / SERIES[q])['series']}
    goal = {int(k) for k, v in load(FIELD / GOALSUS[q]).items() if v}
    mp = load(FIELD / MAPS[q])
    bad_anchor = {int(k) for k, v in mp['anchors'].items() if k != '0' and 'v53_refit' in v and (v['v53_refit'].get('after_px', 99) >= 10 or v['v53_refit'].get('n', 0) < 150)}
    hard_bad = {int(k) for k, v in mp['anchors'].items() if v.get('r4_unverified')}
    out = {}
    for s in sec:
        t = s * FPS
        m = series.get(s, {}).get('median_px')
        r = mp['frames'].get(str(t))
        if st[s] == 'gap':
            if not r or r.get('a') is None:
                out[s] = 'no_map'
            elif m is not None and m > 40:
                out[s] = 'residual_over40'
            elif (r['a'] in bad_anchor and 'kf' not in (r.get('how') or '')) or r['a'] in hard_bad:
                out[s] = 'unverified_anchor'
            else:
                out[s] = 'width_gate'
        else:
            out[s] = 'unmeasurable' if m is None else 'residual_over12' if m > 12 else 'goal_in_view' if s in goal else 'manual_range'
    return out


def classify_cmd():
    import numpy as np
    from analysis.quality_report import excluded_frames
    rows, ok_line, ok_shift, ok_zoom = [], [], [], []
    for q in (1, 2):
        sig = {int(k): v for k, v in load(OUT / f'signals-q{q}.json').items()}
        app = status_by_second(q)
        hold = excluded_frames(q, True)
        secs = sorted(sig)
        st = {s: app.get(s, 'gap') for s in secs}
        raw = raw_reasons(q, [s for s in secs if st[s] != 'ok'], st)
        for s in secs:
            v = sig[s]
            h = hold(s * FPS)
            rows.append({'q': q, 'sec': s, 'status': st[s], 'raw': raw.get(s), 'holdout': h, **v})
            if st[s] == 'ok' and not h:
                if 'ridge' in v:
                    ok_line.append(v['ridge'])
                if v.get('motion_ok'):
                    ok_shift.append(v['shift_px'])
                    ok_zoom.append(abs(v['zoom']))
    thr = {'ridge_min': float(np.percentile(ok_line, LINE_PCT)), 'shift_max_px': float(np.percentile(ok_shift, MOTION_PCT)),
           'zoom_max': float(np.percentile(ok_zoom, MOTION_PCT)), 'ok_seconds_used': len(ok_line)}
    for r in rows:
        if r['status'] == 'ok':
            r['cat'] = None
        elif r.get('ridge', 0) < thr['ridge_min']:
            r['cat'] = 'line_not_visible'
        elif not r.get('motion_ok') or r['shift_px'] > thr['shift_max_px'] or abs(r['zoom']) > thr['zoom_max']:
            r['cat'] = 'fast_motion_zoom'
        elif r['raw'] in ('residual_over40', 'residual_over12', 'unverified_anchor', 'width_gate'):
            r['cat'] = 'anchor_misfit'
        else:
            r['cat'] = 'other'
    tab = {}
    for q in (1, 2, 'all'):
        sel = [r for r in rows if q == 'all' or r['q'] == q]
        tab[str(q)] = {'seconds': len(sel), 'status': dict(Counter(r['status'] for r in sel)),
                       'cat': {st_: dict(Counter(r['cat'] for r in sel if r['status'] == st_)) for st_ in ('gap', 'sus')},
                       'raw': {st_: dict(Counter(r['raw'] for r in sel if r['status'] == st_)) for st_ in ('gap', 'sus')},
                       'cat_x_raw': dict(Counter(f"{r['cat']}|{r['raw']}" for r in sel if r['status'] != 'ok'))}
    bad = Counter(r['cat'] for r in rows if r['status'] != 'ok')
    res = {'thresholds': thr, 'table': tab, 'biggest': bad.most_common(1)[0][0] if bad else None, 'rows': rows}
    (OUT / 'classify.json').write_text(json.dumps(res, ensure_ascii=False), encoding='utf-8')
    print(json.dumps({k: v for k, v in res.items() if k != 'rows'}, ensure_ascii=False))


REFINE_NEAR_S = 3
REFINE_NFEV = 300
R61 = 6.526                    # #61 10.4 문턱(px)
NEW_ANCHOR = 1_000_000         # 새 기준 화면 키 = 이 값 + 프레임


def x_of(cam, T):
    """오프라인 대응(기준 화면 cam + T) → 4판 카메라(C 고정 pan·tilt·roll·f) 최소제곱 근사(선 모형 점의 화면 위치)"""
    import numpy as np
    from scipy.optimize import least_squares
    from analysis.fieldline61 import frame_px, inside, P
    from analysis.fieldkp61_cam import proj
    uv, ok = frame_px(cam, T, P)
    ins = inside(uv, ok)
    if ins.sum() < 40:
        return None
    r = least_squares(lambda x: (proj(x, P[ins])[0] - uv[ins]).ravel(), [cam['pan'], cam['tilt'], cam['roll'], cam['f']], loss='soft_l1', f_scale=3.0, max_nfev=200)
    return r.x


def refine_cmd(q):
    """1.4: 원인이 기준점 오인이고 3초 안에 정상 초가 있는 초(홀드아웃 ±10초 밖)의 모든 프레임을 선 분할 중심선에 다시 맞춘다."""
    import glob
    import cv2
    import numpy as np
    import torch
    import analysis.fieldline61 as L
    from analysis.fieldkp61_train import gpu_lock, load_net
    from analysis.fieldkp61_cam import cam_of
    from analysis.quality_report import excluded_frames
    cls = [r for r in load(OUT / 'classify.json')['rows'] if r['q'] == q]
    hold = excluded_frames(q, True)
    okset = {r['sec'] for r in cls if r['status'] == 'ok' and not r['holdout']}
    targets = {}
    for r in cls:
        if r['cat'] != 'anchor_misfit' or r['holdout'] or any(hold(f) for f in range(r['sec'] * FPS, r['sec'] * FPS + FPS)):
            continue
        near = sorted((abs(o - r['sec']), o) for o in okset if abs(o - r['sec']) <= REFINE_NEAR_S)
        if near:
            targets[r['sec']] = near[0][1]
    mp = load(FIELD / MAPS[q])
    anc = {int(k): v['cam'] for k, v in mp['anchors'].items()}
    gpu_lock()
    dev = torch.device('cuda')
    net = load_net(torch.load(ROOT / 'analysis/work/issue61/run6/best.pt', map_location=dev), dev)
    cap = cv2.VideoCapture(glob.glob(str(ROOT / 'video' / f'*{q}Q*.mp4'))[0])
    need = {s * FPS + k for s in targets for k in range(FPS)}
    probs = {}
    batch = []

    def flush():
        if batch:
            x = torch.from_numpy(np.stack([im[..., ::-1].transpose(2, 0, 1) for _, im in batch]).astype(np.float32) / 255.).to(dev)
            with torch.no_grad():
                p = torch.sigmoid(net(x)).float().cpu().numpy()[:, 0]
            for (f, _), pr in zip(batch, p):
                probs[f] = np.round(pr * 255).astype(np.uint8)
            batch.clear()
    for f in range(max(need) + 1 if need else 0):
        if not cap.grab():
            break
        if f in need:
            _, img = cap.retrieve()
            batch.append((f, cv2.resize(img, (640, 360), interpolation=cv2.INTER_AREA)))
            if len(batch) == 16:
                flush()
    flush()
    new_frames, new_anchors, log = {}, {}, []
    for s, o in sorted(targets.items()):
        ref = mp['frames'].get(str(o * FPS))
        x_ref = x_of(anc[ref['a']], ref['T']) if ref and ref.get('a') is not None else None
        order = range(s * FPS, s * FPS + FPS) if o < s else range(s * FPS + FPS - 1, s * FPS - 1, -1)
        prev, acc = x_ref, 0
        for f in order:
            dt = L.dt_of(probs[f]) if f in probs else None
            if prev is None or dt is None:
                continue
            x, res, n = L.align(prev, dt, nfev=REFINE_NFEV)
            if n >= L.MIN_PTS and res <= R61:
                new_anchors[str(NEW_ANCHOR + f)] = {'frame': str(f), 'quality': 'r54-line-refine', 'cam': cam_of(x)}
                new_frames[str(f)] = {'a': NEW_ANCHOR + f, 'T': np.eye(3).tolist(), 'how': 'r54', 'res': round(res, 2), 'n': n}
                prev, acc = x, acc + 1
            else:
                prev = x_ref if prev is not x_ref else prev
        log.append({'sec': s, 'from': o, 'accepted': acc})
    out = dict(mp)
    out['anchors'] = {**mp['anchors'], **new_anchors}
    out['frames'] = {**mp['frames'], **new_frames}
    out['r54'] = {'note': '#54 1.4 line refine (docs/research/calib-54.md)', 'target_seconds': len(targets), 'frames_replaced': len(new_frames), 'per_second': log}
    (OUT / f'map-q{q}-r54.json').write_text(json.dumps(out), encoding='utf-8')
    print(q, 'targets', len(targets), 'frames replaced', len(new_frames), 'seconds with any', sum(1 for l in log if l['accepted']))


def series_cmd(q):
    """바뀐 초(초 첫 프레임 대응이 바뀜)만 series_map.py와 같은 식으로 다시 잰다. 나머지 초는 원래 값."""
    import glob
    import cv2
    import numpy as np
    sys.path.insert(0, str(FIELD))
    from analysis.field_ptz import project
    from analysis.board_export import load_chunks
    from realign import field_points
    fit = load(FIELD / 'fit-v54b.json')
    P = field_points(fit, step=0.6)
    old = load(FIELD / SERIES[q])['series']
    mp = load(OUT / f'map-q{q}-r54.json')
    changed = sorted({int(k) // FPS for k, v in mp['frames'].items() if v.get('how') == 'r54' and int(k) % FPS == 0})
    boxes = {f['index']: [c['bbox_px'] for c in f['modes']['full']['candidates'] if c['raw_class'] == 'person' and c['score'] >= .3]
             for f in load_chunks(ROOT / f'analysis/work/full/q{q}/persons')}
    cap = cv2.VideoCapture(glob.glob(str(ROOT / 'video' / f'*{q}Q*.mp4'))[0])
    newv = {}
    for sec in changed:
        t = sec * FPS
        r = mp['frames'][str(t)]
        cam = mp['anchors'][str(r['a'])]['cam']
        cap.set(cv2.CAP_PROP_POS_FRAMES, t)
        ok, img = cap.read()
        hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
        m = ((hsv[..., 1] < 60) & (hsv[..., 2] > 165))
        m[:200] = False
        for b in boxes.get(t, []):
            x0, y0, x1, y1 = [int(round(v)) for v in b]
            m[max(0, y0 - 4):y1 + 6, max(0, x0 - 6):x1 + 6] = False
        m[630:, :300] = False
        m[630:, 1060:] = False
        dt = cv2.distanceTransform((~m).astype(np.uint8), cv2.DIST_L2, 3)
        Ti = np.linalg.inv(np.array(r['T']))
        ds = []
        for p in P:
            pq = project(cam, tuple(p))
            if pq is None:
                continue
            v = Ti @ np.array([pq[0], pq[1], 1.0])
            if v[2] <= 0:
                continue
            x, y = v[0] / v[2], v[1] / v[2]
            if 5 <= x < 1275 and 205 <= y < 715:
                ds.append(float(dt[int(y), int(x)]))
        newv[sec] = {'sec': sec, 'n': len(ds), 'median_px': round(float(np.median(ds)), 1) if len(ds) >= 40 else None, 'anchor': r['a'], 'r54': True}
    series = [newv.get(s['sec'], s) for s in old]
    (OUT / f'series-q{q}-r54.json').write_text(json.dumps({'series': series}, indent=1), encoding='utf-8')
    print(q, 'changed seconds', len(changed), 'over12 before/after', sum(1 for s in old if s['sec'] in newv and (s['median_px'] is None or s['median_px'] > 12)),
          sum(1 for v in newv.values() if v['median_px'] is None or v['median_px'] > 12))


def export_cmd(q):
    import subprocess
    note = load(AUTO / 'index.json')['ranges'][str(q)]['note']
    subprocess.run([sys.executable, str(ROOT / 'analysis/field_export.py'), '--fit', str(FIELD / 'fit-v54b.json'), '--map', str(OUT / f'map-q{q}-r54.json'),
                    '--series', str(OUT / f'series-q{q}-r54.json'), '--quarter', str(q), '--goal-suspect', str(FIELD / GOALSUS[q]), '--width', '56', '--touch-obs', '25.2',
                    '--dims-label', '사용자 제공 치수(대략 95×56m)', '--data-version', 'auto-board-v5.5-field', '--note', note + ' + #54 r54 line refine (experiment)',
                    '--out', str(OUT / 'auto-r54')], check=True)


def speed_violation(d, q, skip):
    """C5: 같은 추적 key의 5프레임 간격 점 쌍 가운데 속도 > 12 m/s 비율(두 프레임 다 내보냈고 제외 아님)"""
    import glob
    fr = {}
    for p in sorted(glob.glob(str(d / f'field-q{q}-*.json'))):
        for f in load(p)['frames']:
            if f['i'] % 5 == 0 and not skip(f['i']):
                fr[f['i']] = {o['key']: (o['X'], o['Y']) for o in f['o'] if o['k'] == 'p'}
    n = bad = 0
    for i, a in fr.items():
        b = fr.get(i + 5)
        if not b:
            continue
        for k, pa in a.items():
            pb = b.get(k)
            if pb:
                n += 1
                bad += math.dist(pa, pb) / 0.2 > 12
    return n, bad


def eval_cmd():
    import statistics
    import analysis.quality_report as Q
    res = {}
    for q in (1, 2):
        skip = Q.excluded_frames(q, True)
        nf = load(AUTO / 'index.json')['ranges'][str(q)]['end_frame'] + 1
        r = {}
        for name, d in (('before', AUTO), ('after', OUT / 'auto-r54')):
            Q.AUTO = d
            f = Q.field_metrics(q, nf, skip)[0]
            n, bad = speed_violation(d, q, skip)
            r[name] = {'calibrated': f['calibrated'], 'longest_gap_s': f['longest_gap_s'], 'sus_of_calibrated': f['sus_of_calibrated'], 'speed_pairs': n, 'speed_over12': bad}
        Q.AUTO = AUTO
        # C3: 정상 초(홀드아웃 밖, 내보냄·sus 0)의 1초 흰 선 지표 중앙값
        for name, d, ser in (('before', AUTO, FIELD / SERIES[q]), ('after', OUT / 'auto-r54', OUT / f'series-q{q}-r54.json')):
            st = status_by_second(q, d)
            sv = {s['sec']: s['median_px'] for s in load(ser)['series']}
            vals = [sv[s] for s, v in st.items() if v == 'ok' and sv.get(s) is not None and not skip(s * FPS)]
            r[name]['ok_seconds'] = len(vals)
            r[name]['ok_line_px_median'] = round(statistics.median(vals), 3) if vals else None
        Q.AUTO = AUTO
        res[q] = r
    tot = {k: sum(res[q][k]['speed_over12'] for q in (1, 2)) / max(1, sum(res[q][k]['speed_pairs'] for q in (1, 2))) for k in ('before', 'after')}
    res['C'] = {'C1': all(res[q]['after']['calibrated'] > res[q]['before']['calibrated'] for q in (1, 2)),
                'C2': all(res[q]['after']['longest_gap_s'] < res[q]['before']['longest_gap_s'] for q in (1, 2)),
                'C3': all(res[q]['after']['ok_line_px_median'] <= res[q]['before']['ok_line_px_median'] + 0.5 for q in (1, 2)),
                'C4': all(res[q]['after']['sus_of_calibrated'] < res[q]['before']['sus_of_calibrated'] for q in (1, 2)),
                'C5': tot['after'] < tot['before'], 'speed_over12_rate': {k: round(v, 5) for k, v in tot.items()}}
    (OUT / 'eval.json').write_text(json.dumps(res, indent=1), encoding='utf-8')
    print(json.dumps(res, indent=1))


if __name__ == '__main__':
    cmd = sys.argv[1]
    if cmd == 'signals':
        signals_cmd(int(sys.argv[sys.argv.index('--q') + 1]))
    elif cmd == 'classify':
        classify_cmd()
    elif cmd in ('refine', 'series', 'export'):
        {'refine': refine_cmd, 'series': series_cmd, 'export': export_cmd}[cmd](int(sys.argv[sys.argv.index('--q') + 1]))
    elif cmd == 'eval':
        eval_cmd()
    else:
        raise SystemExit(__doc__)
