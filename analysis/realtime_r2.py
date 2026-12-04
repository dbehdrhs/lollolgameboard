"""#59 실시간 R2: 인과(과거만) 경기장 보정 1판과 오프라인 맵 비교. 규칙은 docs/research/realtime-r2.md 0절.

Windows 학습 venv(OpenCV)로 돈다. 쿼터는 --q(또는 환경 변수 Q). analysis/work/field의 오프라인 맵 도구(q1track·realign) 함수를 그대로 쓴다.
  analysis/train/.venv/Scripts/python.exe -m analysis.realtime_r2 --q 1 run 3750 1500 analysis/work/issue59/q1-150.json
  analysis/train/.venv/Scripts/python.exe -m analysis.realtime_r2 --q 1 eval analysis/work/issue59/q1-150.json
  analysis/train/.venv/Scripts/python.exe -m analysis.realtime_r2 --q 1 hfile analysis/work/issue59/q1-150.json  → 같은 폴더 *-h.json(5프레임마다 지면→영상 h)
- 처음: 오프라인 맵의 기준 화면 가운데 구간 시작보다 앞선 것(다른 쿼터 것 포함)만 안다. 그 프레임 이미지로 ORB 재정렬해 출발한다.
- 이어 가기: 25 fps LK + RANSAC 누적. 내점 부족이면 기준 화면·과거 키프레임과 ORB 재정렬, 실패하면 0.2초 뒤 다시.
- 새 기준: 본 방향이 75° 넘게 벗어나면 그 프레임 흰 선으로 맞춘다(q1map.new_anchor와 같은 방법).
"""
import json
import math
import os
import sys
import time
from pathlib import Path

import numpy as np
import cv2

ROOT = Path(__file__).resolve().parents[1]
FIELD = ROOT / 'analysis/work/field'
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(FIELD))
if '--q' in sys.argv:   # WSL에서 Windows Python으로 환경 변수가 넘어가지 않아 인자로도 받는다(q1track이 불러올 때 읽음)
    _i = sys.argv.index('--q')
    os.environ['Q'] = sys.argv[_i + 1]
    del sys.argv[_i:_i + 2]
Q = int(os.environ.get('Q', '1'))
from q1track import from_H, lk_h, orb, bf, MIN_INL, protected  # noqa: E402  (Q 환경 변수로 그 쿼터 사람 상자·영상)
from realign import field_points, dt_of, realign, score, proj  # noqa: E402
from analysis.board_export import load_chunks  # noqa: E402
from analysis.ball_data import MAPS  # noqa: E402
from analysis.field_export import ground  # noqa: E402

NEW_ANCHOR_DEG, LIB_EVERY, RETRY = 75.0, 50, 5   # RETRY 5프레임 = 0.2초(0.2절)
FIT = json.loads((FIELD / 'fit-v54b.json').read_text(encoding='utf-8'))
P = field_points(FIT)
_boxes = {}


def boxes_of(q):
    if q not in _boxes:
        _boxes[q] = {f['index']: [c['bbox_px'] for c in f['modes']['full']['candidates'] if c['raw_class'] == 'person' and c['score'] >= .3]
                     for f in load_chunks(ROOT / f'analysis/work/full/q{q}/persons')}
    return _boxes[q]


def mask(q, idx):
    """q1track.mask_for와 같은 가림(사람 상자, 아래 구석 표시)"""
    m = np.full((720, 1280), 255, np.uint8)
    for b in boxes_of(q).get(idx, []):
        x0, y0, x1, y1 = [int(round(t)) for t in b]
        w, h = x1 - x0, y1 - y0
        m[max(0, y0 - h // 4):y1 + 8, max(0, x0 - w // 2):x1 + w // 2] = 0
    m[640:, :300] = 0
    m[630:, 1060:] = 0
    return m


def video(q):
    import glob
    return cv2.VideoCapture(glob.glob(str(ROOT / 'video' / f'*{q}Q*.mp4'))[0])


def read_at(cap, i):
    cap.set(cv2.CAP_PROP_POS_FRAMES, i)
    ok, img = cap.read()
    return img if ok else None


def direction(cam):
    return np.array([math.cos(cam['tilt']) * math.cos(cam['pan']), math.cos(cam['tilt']) * math.sin(cam['pan']), -math.sin(cam['tilt'])])


def offline_map(q):
    return json.loads((FIELD / MAPS[q]).read_text(encoding='utf-8'))


def past_anchors(start):
    """구간 시작보다 앞선 기준 화면: 이전 쿼터 것은 모두, 이 쿼터 것은 프레임 < start"""
    m = offline_map(Q)
    out = {}
    for k, v in m['anchors'].items():
        aq = v.get('quarter') or Q
        if 'cam' in v and (aq < Q or (aq == Q and v['frame'] < start)):
            out[int(k)] = {'frame': v['frame'], 'cam': v['cam'], 'quarter': aq}
    return out


def orb_entry(q, idx, gray):
    kp, des = orb.detectAndCompute(gray, mask(q, idx))
    return (np.float32([k.pt for k in kp]), des) if des is not None and len(kp) > 100 else None


def relocalize(q, idx, gray, library):
    e = orb_entry(q, idx, gray)
    if e is None:
        return None
    pts, des = e
    best = None
    for key, lp, ld, a, Tk in library:
        ms = bf.knnMatch(des, ld, k=2)
        good = [m for m, n in (x for x in ms if len(x) == 2) if m.distance < 0.75 * n.distance]
        if len(good) < 40:
            continue
        H, inl = cv2.findHomography(pts[[m.queryIdx for m in good]], lp[[m.trainIdx for m in good]], cv2.RANSAC, 3.0, maxIters=3000)
        if H is not None and (best is None or inl.sum() > best[0]):
            best = (int(inl.sum()), a, Tk @ H, key)
    return best if best and best[0] >= MIN_INL else None


def score_same_path(cam, T, dt):
    """2판 3.2절: 변환(기준 카메라 + T)으로 투영한 선 점의 흰 선 거리 변환 중앙값(realign.score와 같은 영역·상한)"""
    q, ok = img_points(cam, T)
    ins = ok & (q[:, 0] > 5) & (q[:, 0] < 1275) & (q[:, 1] > 205) & (q[:, 1] < 715)
    if ins.sum() < 40:
        return 25.0
    xi, yi = np.clip(q[ins, 0].round().astype(int), 0, 1279), np.clip(q[ins, 1].round().astype(int), 0, 719)
    return float(np.median(dt[yi, xi]))


BASE_B = {k: FIT['cams']['4475'][k] for k in ('C', 'roll', 'k1')}   # (b) 설치 정보: 카메라 위치·roll만


def initial_b(cap):
    """(b) 쿼터 0–5초(0.2초마다 26장) 흰 선 전역 탐색 → 잔차가 가장 작은 (프레임, 카메라)"""
    best = None
    for f in range(0, 130, 5):
        img = read_at(cap, f)
        if img is None:
            continue
        dt, _ = dt_of(img, boxes_of(Q).get(f, []))
        cam, qual = realign({**BASE_B, 'pan': -1.5, 'tilt': 0.1, 'f': 1200.0}, P, dt, init=None)
        if cam is not None and qual['median_px'] is not None and (best is None or qual['median_px'] < best[2]):
            best = (f, cam, qual['median_px'])
    return best


def run(start, n, out_path, mode='a', refine=False):
    caps = {}
    library = []
    if mode == 'b':
        cap0 = video(Q)
        t_init = time.perf_counter()
        f0, cam0, med0 = initial_b(cap0)
        init_info = {'frame': f0, 'median_px': med0, 'seconds': round(time.perf_counter() - t_init, 1)}
        anchors = {0: {'frame': f0, 'cam': cam0, 'quarter': Q, 'initial_b': True}}
        img = read_at(cap0, f0)
        e = orb_entry(Q, f0, cv2.cvtColor(img, cv2.COLOR_BGR2GRAY))
        if e:
            library.append(('anchor0', e[0], e[1], 0, np.eye(3)))
        first_frame = f0
    else:
        anchors = past_anchors(start)
        init_info = None
        first_frame = start
    for aid, a in (anchors.items() if mode == 'a' else []):
        cap = caps.setdefault(a['quarter'], video(a['quarter']))
        img = read_at(cap, a['frame'])
        e = orb_entry(a['quarter'], a['frame'], cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)) if img is not None else None
        if e:
            library.append((f"anchor{aid}", e[0], e[1], aid, np.eye(3)))
    cap = video(Q)
    cap.set(cv2.CAP_PROP_POS_FRAMES, first_frame)
    rec, cpu, refines = {}, [], []
    a, T, prev, need, wait = None, None, None, True, 0
    if mode == 'b':
        a, T, need = 0, np.eye(3), False
    next_id = max(anchors) + 1 if anchors else 0
    since_refine, just_reloc = 0, False
    for idx in range(first_frame, start + n):
        ok, img = cap.read()
        if not ok:
            break
        if protected(idx):
            rec[idx] = {'how': 'protected'}
            need = True
            continue
        t0 = time.perf_counter()
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        if not need and prev is not None:
            H, inl = lk_h(prev, gray, idx - 1)
            if H is not None and inl >= MIN_INL:
                T = T @ H
                T /= T[2, 2]
                rec[idx] = {'a': a, 'T': T.copy(), 'how': 'track'}
            else:
                need = True
        if need:
            if wait > 0:
                wait -= 1
                rec[idx] = {'how': 'lost'}
            else:
                r = relocalize(Q, idx, gray, library)
                if r is None:
                    rec[idx] = {'how': 'lost'}
                    wait = RETRY - 1
                else:
                    _, a, T, key = r
                    rec[idx] = {'a': a, 'T': T.copy(), 'how': 'reloc', 'key': key}
                    need = False
                    just_reloc = True
        if not need and a is not None:
            cam_est = from_H(T, anchors[a]['cam'])
            ang = math.degrees(math.acos(max(-1, min(1, direction(cam_est) @ direction(anchors[a]['cam'])))))
            if ang > NEW_ANCHOR_DEG:
                dt, _ = dt_of(img, boxes_of(Q).get(idx, []))
                cam, qual = realign({**cam_est}, P, dt, init=cam_est)
                med0, _, _ = score(cam_est, P, dt)
                if cam is None or qual['median_px'] is None or qual['median_px'] > med0:
                    cam = cam_est
                a = next_id
                next_id += 1
                anchors[a] = {'frame': idx, 'cam': cam, 'quarter': Q, 'online': True}
                T = np.eye(3)
                rec[idx] = {**rec[idx], 'a': a, 'T': T.copy(), 'new_anchor': True}
            # 2판 3.1절: 1초마다·재정렬 직후 흰 선 지역 맞춤, 같은 경로 잔차가 줄면 그 프레임을 새 기준으로
            since_refine += 1
            if refine and (since_refine >= 25 or just_reloc):
                tr0 = time.perf_counter()
                dt, _ = dt_of(img, boxes_of(Q).get(idx, []))
                cur = score_same_path(anchors[a]['cam'], T, dt)
                est = from_H(T, anchors[a]['cam'])
                cam_r, qual = realign({**est}, P, dt, init=est)
                new = score_same_path(cam_r, np.eye(3), dt) if cam_r is not None else 99.0
                if new < cur:
                    a = next_id
                    next_id += 1
                    anchors[a] = {'frame': idx, 'cam': cam_r, 'quarter': Q, 'online': True, 'refine': True}
                    T = np.eye(3)
                    rec[idx] = {**rec[idx], 'a': a, 'T': T.copy(), 'refined': True}
                refines.append({'i': idx, 'before': round(cur, 2), 'after': round(new, 2), 'used': new < cur, 'ms': round((time.perf_counter() - tr0) * 1000, 1)})
                since_refine, just_reloc = 0, False
            if (idx - first_frame) % LIB_EVERY == 0:
                e = orb_entry(Q, idx, gray)
                if e:
                    library.append((f"key{idx}", e[0], e[1], a, T.copy()))
        cpu.append((time.perf_counter() - t0) * 1000)
        prev = gray
    first = next((i for i in sorted(rec) if 'T' in rec[i] and i >= start), None)
    win = {k: v for k, v in rec.items() if k >= start}   # (b)는 쿼터 0초부터 돌지만 기록은 구간만
    used = {v['a'] for v in win.values() if 'a' in v and v['a'] is not None}
    doc = {'quarter': Q, 'start': start, 'n': n, 'mode': mode, 'refine': refine, 'initial_b': init_info, 'first_ok': first,
           'anchors_known': sorted(k for k in anchors if not anchors[k].get('online')),
           'anchors': {str(k): v for k, v in anchors.items() if k in used or not v.get('online')},
           'frames': {str(k): ({**v, 'T': np.round(v['T'], 8).tolist()} if 'T' in v else v) for k, v in sorted(win.items())},
           'cpu_ms': [round(c, 2) for c in cpu[-len(win):]] if win else [], 'refines': [r for r in refines if r['i'] >= start],
           'refines_before_window': sum(1 for r in refines if r['i'] < start), 'versions': {'opencv': cv2.__version__}}
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    Path(out_path).write_text(json.dumps(doc), encoding='utf-8')
    hows = {}
    for v in rec.values():
        hows[v['how']] = hows.get(v['how'], 0) + 1
    print(json.dumps({'mode': mode, 'refine': refine, 'initial_b': init_info, 'first_ok': first, 'hows': hows, 'anchors_known': len(doc['anchors_known']), 'cpu_ms_median': float(np.median(doc['cpu_ms'])) if doc['cpu_ms'] else None}))


def img_points(cam, T):
    """경기장 선 점 → 지금 프레임 px(기준 카메라로 투영 → T의 역). 카메라 앞 점만"""
    uv, ok = proj(cam, P)
    Ti = np.linalg.inv(np.asarray(T))
    h = np.c_[uv, np.ones(len(uv))] @ Ti.T
    return h[:, :2] / h[:, 2:3], ok


def evaluate(path):
    doc = json.loads(Path(path).read_text(encoding='utf-8'))
    start, n = doc['start'], min(doc['n'], 1500)   # P1–P4·W는 60초(2판 3.3절)
    doc['cpu_ms'] = doc['cpu_ms'][:n]
    ca = {int(k): v['cam'] for k, v in doc['anchors'].items()}
    cf = {int(k): v for k, v in doc['frames'].items() if 'T' in v and int(k) < start + n}
    m = offline_map(Q)
    oa = {int(k): v['cam'] for k, v in m['anchors'].items() if 'cam' in v}
    of = {int(k): v for k, v in m['frames'].items() if v.get('a') is not None and int(k) in range(start, start + n)}
    persons = {f['index']: [c['bbox_px'] for c in f['modes']['full']['candidates'] if c['raw_class'] == 'person' and c['score'] >= .5]
               for f in load_chunks(ROOT / f'analysis/work/full/q{Q}/persons') if start <= f['index'] < start + n}
    line_d, foot_d = [], []
    for i in range(start - start % 5 + 5 if start % 5 else start, start + n, 5):
        if i not in cf or i not in of or of[i]['a'] not in oa:
            continue
        pc, okc = img_points(ca[cf[i]['a']], cf[i]['T'])
        po, oko = img_points(oa[of[i]['a']], of[i]['T'])
        inside = okc & oko & (po[:, 0] >= 0) & (po[:, 0] < 1280) & (po[:, 1] >= 0) & (po[:, 1] < 720)
        line_d += list(np.hypot(*(pc[inside] - po[inside]).T))
        for b in persons.get(i, []):
            p = ((b[0] + b[2]) / 2, b[3])
            gc, go = ground(ca[cf[i]['a']], cf[i]['T'], p), ground(oa[of[i]['a']], of[i]['T'], p)
            if gc is not None and go is not None:
                foot_d.append(math.dist(gc, go))
    # W(2판 3.2절): 1초마다 같은 경로(변환으로 투영한 선 점)의 흰 선 잔차. 1판 진단(from_H 카메라)은 다른 경로라 뺐다
    cap = video(Q)
    wl_c, wl_o = [], []
    for i in range(start, start + n, 25):
        if i not in cf or i not in of or of[i]['a'] not in oa:
            continue
        img = read_at(cap, i)
        dt, _ = dt_of(img, boxes_of(Q).get(i, []))
        wl_c.append(score_same_path(ca[cf[i]['a']], cf[i]['T'], dt))
        wl_o.append(score_same_path(oa[of[i]['a']], of[i]['T'], dt))
    import glob
    app = set()
    for f in sorted(glob.glob(str(ROOT / f'app/auto-v5/field-q{Q}-*.json'))):
        d = json.loads(Path(f).read_text(encoding='utf-8'))
        if d['end_frame'] >= start and d['start_frame'] < start + n:
            app |= {fr['i'] for fr in d['frames'] if start <= fr['i'] < start + n}
    cpu = sorted(doc['cpu_ms'])
    q = lambda v, p: round(float(np.percentile(v, p)), 3) if len(v) else None
    res = {'quarter': Q, 'start_s': start / 25, 'P1_line_px_median': q(line_d, 50), 'line_px_p90': q(line_d, 90), 'line_points': len(line_d),
           'P2_foot_m_median': q(foot_d, 50), 'foot_m_p90': q(foot_d, 90), 'feet': len(foot_d),
           'P3_calibrated': round(len(cf) / n, 3), 'offline_app_calibrated': round(len(app) / n, 3), 'offline_map_calibrated': round(len(of) / n, 3),
           'calibrating_s': round(((doc['first_ok'] or (start + n)) - start) / 25, 2),
           'P4_cpu_ms_median': q(cpu, 50), 'cpu_ms_p90': q(cpu, 90),
           'hows': {h: sum(1 for v in doc['frames'].values() if v['how'] == h) for h in ('track', 'reloc', 'lost', 'protected')},
           'W_whiteline_px_causal_median': q(wl_c, 50), 'W_whiteline_px_offline_median': q(wl_o, 50), 'W_seconds': len(wl_c),
           'P4_cpu_1s_mean_max': round(max(sum(doc['cpu_ms'][k:k + 25]) / len(doc['cpu_ms'][k:k + 25]) for k in range(0, len(doc['cpu_ms']), 25)), 2) if doc['cpu_ms'] else None,
           'refine_ms_max': max((r['ms'] for r in doc.get('refines', [])), default=None), 'refines': len(doc.get('refines', [])),
           'refines_used': sum(1 for r in doc.get('refines', []) if r['used']), 'mode': doc.get('mode', 'a'), 'refine_on': doc.get('refine', False),
           'initial_b': doc.get('initial_b'),
           'new_anchors': sum(1 for v in doc['anchors'].values() if v.get('online')), 'anchors_known': len(doc['anchors_known'])}
    out = Path(path).with_name(Path(path).stem + '-eval.json')
    out.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps(res, ensure_ascii=False))
    return res


def hfile(path):
    """P5: 인과 변환으로 5프레임마다 지면→영상 h(player_id.fit_h와 같은 격자 맞춤)"""
    from analysis.player_id import fit_h
    doc = json.loads(Path(path).read_text(encoding='utf-8'))
    ca = {int(k): v['cam'] for k, v in doc['anchors'].items()}
    cf = {int(k): v for k, v in doc['frames'].items() if 'T' in v}

    def gmap(i, p):
        r = cf.get(i)
        return None if not r else ground(ca[r['a']], r['T'], p)
    hs = {}
    for i in sorted(cf):
        if i % 5 == 0:
            r = fit_h(i, gmap)
            if r:
                hs[str(i)] = r[0]
    out = Path(path).with_name(Path(path).stem + '-h.json')
    out.write_text(json.dumps({'quarter': Q, 'h': hs}), encoding='utf-8')
    print(len(hs), 'h')


if __name__ == '__main__':
    cmd = sys.argv[1]
    if cmd == 'run':
        run(int(sys.argv[2]), int(sys.argv[3]), sys.argv[4])
    elif cmd == 'run2':   # 2판: 갱신 켬, 출발 a|b
        run(int(sys.argv[2]), int(sys.argv[3]), sys.argv[4], mode=sys.argv[5], refine=True)
    elif cmd == 'eval':
        evaluate(sys.argv[2])
    elif cmd == 'hfile':
        hfile(sys.argv[2])
