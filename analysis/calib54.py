"""#54 경기장 보정 빈 구간·의심 원인 분류(docs/research/calib-54.md). 원 자료(app/auto-v5, analysis/work/field/map-*)는 읽기만 한다.

  python.exe -u -m analysis.calib54 signals --q 1     # 영상 읽기 + GPU(#61 run6 선 분할) → analysis/work/issue54/signals-q1.json
  python3 -m analysis.calib54 classify                # 1·2Q 초별 상태·원인 → analysis/work/issue54/classify.json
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


def status_by_second(q):
    """앱 자료의 초 첫 프레임: ok(내보냄, sus 0) / sus / gap(안 내보냄)"""
    import glob
    fr = {}
    for p in sorted(glob.glob(str(AUTO / f'field-q{q}-*.json'))):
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


if __name__ == '__main__':
    cmd = sys.argv[1]
    if cmd == 'signals':
        signals_cmd(int(sys.argv[sys.argv.index('--q') + 1]))
    elif cmd == 'classify':
        classify_cmd()
    else:
        raise SystemExit(__doc__)
