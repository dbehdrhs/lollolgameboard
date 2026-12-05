"""#54 2판(docs/research/calib-54.md 3절): 폭 관문 구간 안에 새 기준 화면(카메라 = #61 선 분할 정렬)을 넣고, 근처 프레임은 기존 T 사슬의 상대값으로 잇는다.
원 자료(app/auto-v5, analysis/work/field/*)는 읽기만 하고 새 파일을 analysis/work/issue54/에 쓴다.

  python.exe -u -m analysis.calib54b anchors --q 2     # 영상 읽기 + GPU → map-q2-r54b.json, anchors-q2-r54b.json
  python.exe -u -m analysis.calib54b series --q 2      # 바뀐 초 1초 흰 선 지표 → series-q2-r54b.json
  python3 -m analysis.calib54b export --q 2            # 앱 자료와 같은 인자 → auto-r54b/
  python3 -m analysis.calib54b eval                    # C1–C5(쿼터별) → eval-r54b.json
  python.exe -u -m analysis.calib54b reseries --q 2    # 3.6: 지금 맵으로 1초 흰 선 지표를 다시 재기만(반영 안 함) → reseries-q2.json
  python.exe -u -m analysis.calib54b verify            # 3.5: 받아들인 새 기준 화면 무작위 20개 겹침 그림(git 밖)
"""
import json
import math
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'analysis/work/field'))
from analysis.calib54 import OUT, FIELD, AUTO, FPS, load, status_by_second, x_of  # noqa: E402

TAG = 'r54b'
MAPS = {1: 'map-q1-r3drk.json', 2: 'map-q2-r3drk.json', 3: 'map-q3-r4frk.json', 4: 'map-q4-r4frk.json'}
SERIES = {1: 'series-q1-r3d.json', 2: 'series-q2-r3d.json', 3: 'series-q3-r4f.json', 4: 'series-q4-r4f.json'}
GOALSUS = {1: 'goalsus-q1-r3d.json', 2: 'goalsus-q2-r3d.json', 3: 'goalsus-q3-r4f.json', 4: 'goalsus-q4-r4f.json'}
GOALRES = {3: 'goalres-q3-r4f.json', 4: 'goalres-q4-r4f.json'}
PIECE_S = 20                  # 폭 관문 연속 구간을 20초 이하 조각으로 나눠 조각마다 새 기준 화면 하나
R61 = 6.526                   # 받아들임 1: 정렬 잔차(#61 10.4)
WHITE_PCT = 95                # 받아들임 2: 흰 선 지표 ≤ 정상 초 분포의 95% 값
NFEV = 300
NEW_ANCHOR = 2_000_000        # 새 기준 화면 키 = 이 값 + 프레임


def excluded(q):
    from analysis.quality_report import excluded_frames
    return excluded_frames(q, True)


def gap_reason(q):
    """빈 초(t 프레임 안 내보냄)의 직접 이유: 폭 관문만 골라낸다(맵 없음·잔차 > 40·확인 안 된 기준 화면·골 뒤 관문 초 제외)."""
    ser = {s['sec']: s.get('median_px') for s in load(FIELD / SERIES[q])['series']}
    mp = load(FIELD / MAPS[q])
    bad_anchor = {int(k) for k, v in mp['anchors'].items() if k != '0' and 'v53_refit' in v and (v['v53_refit'].get('after_px', 99) >= 10 or v['v53_refit'].get('n', 0) < 150)}
    hard_bad = {int(k) for k, v in mp['anchors'].items() if v.get('r4_unverified')}
    goal_sec = set(load(AUTO / 'index.json')['ranges'][str(q)].get('goal_excluded_sec', []))
    st = status_by_second(q)
    last = max(int(k) for k in mp['frames'])
    out = {}
    for s in range(last // FPS + 1):
        t = s * FPS
        if st.get(s) is not None or any(a <= t < b for a, b in ((7500, 7750), (15000, 15250))):
            continue
        r = mp['frames'].get(str(t))
        m = ser.get(s)
        if not r or r.get('a') is None:
            out[s] = 'no_map'
        elif m is not None and m > 40:
            out[s] = 'residual_over40'
        elif (r['a'] in bad_anchor and 'kf' not in (r.get('how') or '')) or r['a'] in hard_bad:
            out[s] = 'unverified_anchor'
        elif s in goal_sec:
            out[s] = 'goal_depth'
        else:
            out[s] = 'width_gate'
    return out


def pieces(q):
    """폭 관문 초(제외 구간 밖) → 같은 원래 기준 화면의 연속 초 묶음 → 20초 이하 조각"""
    mp = load(FIELD / MAPS[q])
    skip = excluded(q)
    secs = sorted(s for s, r in gap_reason(q).items() if r == 'width_gate' and not any(skip(f) for f in range(s * FPS, s * FPS + FPS)))
    runs, cur = [], []
    for s in secs:
        a = mp['frames'][str(s * FPS)]['a']
        if cur and s == cur[-1][0] + 1 and a == cur[-1][1]:
            cur.append((s, a))
        else:
            if cur:
                runs.append(cur)
            cur = [(s, a)]
    if cur:
        runs.append(cur)
    out = []
    for r in runs:
        for k in range(0, len(r), PIECE_S):
            p = [s for s, _ in r[k:k + PIECE_S]]
            out.append({'secs': p, 'anchor_old': r[0][1], 'k': p[len(p) // 2] * FPS})
    return out


def white_px(img, boxes, cam, T, P):
    """series_map.py와 같은 1초 흰 선 지표(HSV 흰 선 마스크 거리 중앙값 px, 40점 미만이면 None)"""
    import cv2
    import numpy as np
    from analysis.field_ptz import project
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    m = ((hsv[..., 1] < 60) & (hsv[..., 2] > 165))
    m[:200] = False
    for b in boxes:
        x0, y0, x1, y1 = [int(round(v)) for v in b]
        m[max(0, y0 - 4):y1 + 6, max(0, x0 - 6):x1 + 6] = False
    m[630:, :300] = False
    m[630:, 1060:] = False
    dt = cv2.distanceTransform((~m).astype(np.uint8), cv2.DIST_L2, 3)
    Ti = np.linalg.inv(np.array(T))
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
    return round(float(np.median(ds)), 1) if len(ds) >= 40 else None


def white_limit():
    """받아들임 2의 문턱: 1–4Q 정상 초(제외 구간 밖)의 저장된 1초 흰 선 지표 95% 값"""
    import numpy as np
    vals = []
    for q in (1, 2, 3, 4):
        skip = excluded(q)
        st = status_by_second(q)
        for s in load(FIELD / SERIES[q])['series']:
            if st.get(s['sec']) == 'ok' and s['median_px'] is not None and not skip(s['sec'] * FPS):
                vals.append(s['median_px'])
    return float(np.percentile(vals, WHITE_PCT)), len(vals)


def speed_rate(frames, mapping, tracks, ground):
    """조각 프레임에서 같은 추적의 5프레임 간격 점 쌍 속도 > 12 m/s 비율. mapping(f) → (cam, T)"""
    pos = {}
    for key, dets in tracks.items():
        for fi, b, _ in dets:
            if fi in frames and fi % 5 == 0:
                cam, T = mapping(fi)
                g = ground(cam, T, ((b[0] + b[2]) / 2, b[3]))
                if g:
                    pos[(key, fi)] = g
    n = bad = 0
    for (key, fi), g in pos.items():
        h = pos.get((key, fi + 5))
        if h:
            n += 1
            bad += math.dist(g, h) / 0.2 > 12
    return n, bad


def anchors_cmd(q):
    import glob
    import cv2
    import numpy as np
    import torch
    import analysis.fieldline61 as L
    from analysis.fieldkp61_train import gpu_lock, load_net
    from analysis.fieldkp61_cam import cam_of
    from analysis.field_export import ground, replay
    from analysis.board_export import load_chunks
    from realign import field_points
    mp = load(FIELD / MAPS[q])
    anc = {int(k): v['cam'] for k, v in mp['anchors'].items()}
    ps = pieces(q)
    limit, n_ok = white_limit()
    skip = excluded(q)
    st = status_by_second(q)
    oks = sorted(s for s, v in st.items() if v == 'ok' and not skip(s * FPS))
    boxes = {f['index']: [c['bbox_px'] for c in f['modes']['full']['candidates'] if c['raw_class'] == 'person' and c['score'] >= .3]
             for f in load_chunks(ROOT / f'analysis/work/full/q{q}/persons')}
    tracks = {f'{seg}:{tid}': d for (seg, tid), d in replay(q)[0].items()}
    P6 = field_points(load(FIELD / 'fit-v54b.json'), step=0.6)
    gpu_lock()
    dev = torch.device('cuda')
    net = load_net(torch.load(ROOT / 'analysis/work/issue61/run6/best.pt', map_location=dev), dev)
    cap = cv2.VideoCapture(glob.glob(str(ROOT / 'video' / f'*{q}Q*.mp4'))[0])
    new_anchors, new_frames, log = {}, {}, []
    for p in ps:
        k = p['k']
        cap.set(cv2.CAP_PROP_POS_FRAMES, k)
        ok, img = cap.read()
        rk = mp['frames'][str(k)]
        rec = {'q': q, 'secs': [p['secs'][0], p['secs'][-1]], 'k': k, 'anchor_old': p['anchor_old']}
        x = torch.from_numpy(cv2.resize(img, (640, 360), interpolation=cv2.INTER_AREA)[..., ::-1].transpose(2, 0, 1).astype(np.float32)[None] / 255.).to(dev)
        with torch.no_grad():
            prob = np.round(torch.sigmoid(net(x)).float().cpu().numpy()[0, 0] * 255).astype(np.uint8)
        dt = L.dt_of(prob)
        starts = []
        near = min(oks, key=lambda s: abs(s - k // FPS)) if oks else None
        if near is not None:
            rn = mp['frames'][str(near * FPS)]
            starts.append(('near_ok', x_of(anc[rn['a']], rn['T'])))
        starts.append(('chain', x_of(anc[rk['a']], rk['T'])))
        best = None
        for name, x0 in starts:
            if x0 is None or dt is None:
                continue
            xa, res, n = L.align(x0, dt, nfev=NFEV)
            if n >= L.MIN_PTS and (best is None or res < best[2]):
                best = (name, xa, res, n)
        if best is None:
            rec.update(accepted=False, why='no_alignment')
            log.append(rec)
            continue
        name, xa, res, n = best
        cam = cam_of(xa)
        wpx = white_px(img, boxes.get(k, []), cam, np.eye(3).tolist(), P6)
        Tk = np.array(rk['T'])
        frames = {s * FPS + j for s in p['secs'] for j in range(FPS) if str(s * FPS + j) in mp['frames'] and mp['frames'][str(s * FPS + j)].get('a') == p['anchor_old']}
        Tn = {f: (np.linalg.inv(Tk) @ np.array(mp['frames'][str(f)]['T'])).tolist() for f in frames}
        nb, bb = speed_rate(frames, lambda f: (anc[p['anchor_old']], mp['frames'][str(f)]['T']), tracks, ground)
        na, ba = speed_rate(frames, lambda f: (cam, Tn[f]), tracks, ground)
        rb, ra = bb / max(nb, 1), ba / max(na, 1)
        acc = res <= R61 and wpx is not None and wpx <= limit and na > 0 and ra <= rb
        rec.update(start=name, res=round(res, 3), n=n, white_px=wpx, white_limit=round(limit, 2), speed_before=[nb, bb], speed_after=[na, ba], frames=len(frames), accepted=bool(acc))
        log.append(rec)
        if acc:
            new_anchors[str(NEW_ANCHOR + k)] = {'frame': str(k), 'quality': '#54 r54b line-aligned anchor', 'cam': cam}
            for f in frames:
                new_frames[str(f)] = {**mp['frames'][str(f)], 'a': NEW_ANCHOR + k, 'T': Tn[f], 'how': (mp['frames'][str(f)].get('how') or '') + '+r54b'}
    out = dict(mp)
    out['anchors'] = {**mp['anchors'], **new_anchors}
    out['frames'] = {**mp['frames'], **new_frames}
    out[TAG] = {'note': '#54 2판 new anchors in width-gate runs (docs/research/calib-54.md 3절)', 'white_limit': limit, 'white_limit_from_ok_seconds': n_ok, 'pieces': log}
    (OUT / f'map-q{q}-{TAG}.json').write_text(json.dumps(out), encoding='utf-8')
    (OUT / f'anchors-q{q}-{TAG}.json').write_text(json.dumps(log, indent=1), encoding='utf-8')
    print(q, 'pieces', len(ps), 'accepted', sum(r['accepted'] for r in log), 'frames', len(new_frames))


def series_cmd(q):
    """초 첫 프레임 대응이 바뀐 초만 다시 잰다(1판과 같은 방법). 나머지는 저장된 값."""
    import glob
    import cv2
    from analysis.board_export import load_chunks
    from realign import field_points
    P6 = field_points(load(FIELD / 'fit-v54b.json'), step=0.6)
    old = load(FIELD / SERIES[q])['series']
    mp = load(OUT / f'map-q{q}-{TAG}.json')
    changed = sorted({int(k) // FPS for k, v in mp['frames'].items() if TAG in (v.get('how') or '') and int(k) % FPS == 0})
    boxes = {f['index']: [c['bbox_px'] for c in f['modes']['full']['candidates'] if c['raw_class'] == 'person' and c['score'] >= .3]
             for f in load_chunks(ROOT / f'analysis/work/full/q{q}/persons')}
    cap = cv2.VideoCapture(glob.glob(str(ROOT / 'video' / f'*{q}Q*.mp4'))[0])
    newv = {}
    for sec in changed:
        t = sec * FPS
        r = mp['frames'][str(t)]
        cap.set(cv2.CAP_PROP_POS_FRAMES, t)
        _, img = cap.read()
        newv[sec] = {'sec': sec, 'median_px': white_px(img, boxes.get(t, []), mp['anchors'][str(r['a'])]['cam'], r['T'], P6), 'anchor': r['a'], TAG: True}
    (OUT / f'series-q{q}-{TAG}.json').write_text(json.dumps({'series': [newv.get(s['sec'], s) for s in old]}, indent=1), encoding='utf-8')
    print(q, 'changed seconds', len(changed))


def export_cmd(q):
    import subprocess
    ix = load(AUTO / 'index.json')['ranges'][str(q)]
    import glob
    dv = load(sorted(glob.glob(str(AUTO / f'field-q{q}-*.json')))[0])['data_version']
    args = [sys.executable, str(ROOT / 'analysis/field_export.py'), '--fit', str(FIELD / 'fit-v54b.json'), '--map', str(OUT / f'map-q{q}-{TAG}.json'),
            '--series', str(OUT / f'series-q{q}-{TAG}.json'), '--quarter', str(q), '--goal-suspect', str(FIELD / GOALSUS[q]), '--width', '56', '--touch-obs', '25.2',
            '--dims-label', '사용자 제공 치수(대략 95×56m)', '--data-version', dv, '--note', ix['note'] + ' + #54 r54b new anchors (experiment)', '--out', str(OUT / f'auto-{TAG}')]
    if q in GOALRES:
        args += ['--goal-depth-gate', '--goal-res', str(FIELD / GOALRES[q])]
    subprocess.run(args, check=True)


def eval_cmd():
    """3.4: 쿼터별 전후. 판정은 #51 기본(제외 없음), 참고로 홀드아웃 제외 값도 낸다."""
    import statistics
    import analysis.quality_report as Q
    from analysis.calib54 import speed_violation
    res = {}
    for q in (1, 2, 3, 4):
        nf = load(AUTO / 'index.json')['ranges'][str(q)]['end_frame'] + 1
        r = {}
        for mode, skip in (('all', lambda i: False), ('excl_holdout', excluded(q))):
            for name, d, ser in (('before', AUTO, FIELD / SERIES[q]), ('after', OUT / f'auto-{TAG}', OUT / f'series-q{q}-{TAG}.json')):
                Q.AUTO = d
                f = Q.field_metrics(q, nf, skip)[0]
                n, bad = speed_violation(d, q, skip)
                st = status_by_second(q, d)
                sv = {s['sec']: s['median_px'] for s in load(ser)['series']}
                vals = [sv[s] for s, v in st.items() if v == 'ok' and sv.get(s) is not None and not skip(s * FPS)]
                r.setdefault(mode, {})[name] = {'calibrated': f['calibrated'], 'longest_gap_s': f['longest_gap_s'], 'sus_of_calibrated': f['sus_of_calibrated'],
                                                'speed_pairs': n, 'speed_over12': bad, 'speed_rate': round(bad / max(n, 1), 5),
                                                'ok_seconds': len(vals), 'ok_line_px_median': round(statistics.median(vals), 3) if vals else None}
        Q.AUTO = AUTO
        changed = sum(1 for v in load(OUT / f'map-q{q}-{TAG}.json')['frames'].values() if TAG in (v.get('how') or ''))
        b, a = r['all']['before'], r['all']['after']
        r['changed_frames'] = changed
        r['C'] = {'C1': a['calibrated'] > b['calibrated'], 'C2': a['longest_gap_s'] < b['longest_gap_s'],
                  'C3': a['ok_line_px_median'] <= b['ok_line_px_median'] + 0.5, 'C4': a['sus_of_calibrated'] < b['sus_of_calibrated'],
                  'C5': a['speed_rate'] <= b['speed_rate'], 'not_worse': a['calibrated'] >= b['calibrated'] and a['longest_gap_s'] <= b['longest_gap_s'] and a['sus_of_calibrated'] <= b['sus_of_calibrated']}
        res[q] = r
    (OUT / f'eval-{TAG}.json').write_text(json.dumps(res, indent=1), encoding='utf-8')
    for q, r in res.items():
        print(q, 'changed frames', r['changed_frames'], r['C'], {k: (r['all']['before'][k], r['all']['after'][k]) for k in ('calibrated', 'longest_gap_s', 'sus_of_calibrated', 'speed_rate', 'ok_line_px_median')})


def reseries_cmd(q):
    """3.6: 지금 맵(앱 자료를 만든 맵)으로 모든 초의 1초 흰 선 지표를 다시 재고, 저장된 값과 sus·빼기 판정이 얼마나 바뀌는지만 센다(반영 안 함)."""
    import glob
    import cv2
    from collections import Counter
    from analysis.board_export import load_chunks
    from realign import field_points
    P6 = field_points(load(FIELD / 'fit-v54b.json'), step=0.6)
    mp = load(FIELD / MAPS[q])
    anc = {int(k): v['cam'] for k, v in mp['anchors'].items()}
    boxes = {f['index']: [c['bbox_px'] for c in f['modes']['full']['candidates'] if c['raw_class'] == 'person' and c['score'] >= .3]
             for f in load_chunks(ROOT / f'analysis/work/full/q{q}/persons')}
    old = {s['sec']: s.get('median_px') for s in load(FIELD / SERIES[q])['series']}
    cap = cv2.VideoCapture(glob.glob(str(ROOT / 'video' / f'*{q}Q*.mp4'))[0])
    n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    new = {}
    for f in range(n):
        if not cap.grab():
            break
        if f % FPS or f // FPS not in old:
            continue
        r = mp['frames'].get(str(f))
        if not r or r.get('a') is None or 'cam' not in mp['anchors'][str(r['a'])]:
            new[f // FPS] = None
            continue
        _, img = cap.retrieve()
        new[f // FPS] = white_px(img, boxes.get(f, []), anc[r['a']], r['T'], P6)
    lab = lambda v: 'unmeasurable' if v is None else 'drop' if v > 40 else 'sus' if v > 12 else 'ok'
    flips = Counter(f'{lab(old[s])}->{lab(new.get(s))}' for s in old)
    diffs = [abs(new[s] - old[s]) for s in old if new.get(s) is not None and old[s] is not None]
    import numpy as np
    out = {'seconds': len(old), 'flips': dict(flips), 'abs_diff_px_median': round(float(np.median(diffs)), 2) if diffs else None,
           'abs_diff_px_p90': round(float(np.percentile(diffs, 90)), 2) if diffs else None, 'series': {str(k): v for k, v in sorted(new.items())}}
    (OUT / f'reseries-q{q}.json').write_text(json.dumps(out), encoding='utf-8')
    print(q, {k: v for k, v in out.items() if k != 'series'})


def verify_cmd():
    """3.5: 받아들인 새 기준 화면 가운데 무작위 20개(씨앗 54). 영상 프레임 위에 새 카메라 선(초록)과 원래 대응 선(빨강)을 그린 그림. git 밖, 판독은 reviewer."""
    import glob
    import cv2
    import numpy as np
    from analysis.fieldline61 import frame_px, SEGS
    acc = []
    for q in (1, 2, 3, 4):
        p = OUT / f'map-q{q}-{TAG}.json'
        if p.exists():
            mp = load(p)
            acc += [(q, r, mp) for r in mp[TAG]['pieces'] if r['accepted']]
    random.seed(54)
    pick = random.sample(acc, min(20, len(acc)))
    d = OUT / 'verify-r54b'
    d.mkdir(parents=True, exist_ok=True)
    index = []
    for n, (q, r, mp) in enumerate(sorted(pick, key=lambda t: (t[0], t[1]['k']))):
        k = r['k']
        cap = cv2.VideoCapture(glob.glob(str(ROOT / 'video' / f'*{q}Q*.mp4'))[0])
        cap.set(cv2.CAP_PROP_POS_FRAMES, k)
        _, img = cap.read()
        old = load(FIELD / MAPS[q])['frames'][str(k)]
        for cam, T, col in ((load(FIELD / MAPS[q])['anchors'][str(old['a'])]['cam'], old['T'], (0, 0, 255)), (mp['anchors'][str(NEW_ANCHOR + k)]['cam'], np.eye(3).tolist(), (0, 255, 0))):
            for seg in SEGS:
                uv, ok = frame_px(cam, T, seg)
                pts = [tuple(int(round(v)) for v in p) for p, g in zip(uv, ok) if g and abs(p[0]) < 5000 and abs(p[1]) < 5000]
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
        index.append({'file': name, 'q': q, 'frame': k, 'sec': k // FPS, 'secs': r['secs'], 'anchor_old': r['anchor_old'], 'res': r['res'], 'white_px': r['white_px']})
    (d / 'index.json').write_text(json.dumps({'note': 'green = new anchor camera, red = original mapping; white grid 160 px × 90 px. Not committed.', 'items': index}, ensure_ascii=False, indent=1), encoding='utf-8')
    print('verify', len(index), d)


if __name__ == '__main__':
    cmd = sys.argv[1]
    q = int(sys.argv[sys.argv.index('--q') + 1]) if '--q' in sys.argv else None
    {'anchors': lambda: anchors_cmd(q), 'series': lambda: series_cmd(q), 'export': lambda: export_cmd(q), 'eval': eval_cmd,
     'reseries': lambda: reseries_cmd(q), 'verify': verify_cmd}.get(cmd, lambda: sys.exit(__doc__))()
