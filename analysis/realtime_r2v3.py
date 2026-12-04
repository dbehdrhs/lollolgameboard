"""#59 3판: 기준점 4개 출발 + 인과 LK 장시간, 흔들림 감지기. 규칙 docs/research/realtime-r2.md 5절.

Windows 학습 venv로 돈다.
  analysis/train/.venv/Scripts/python.exe -m analysis.realtime_r2v3 --q 1 run 15500 30500 analysis/work/issue59/v3-q1.json
  analysis/train/.venv/Scripts/python.exe -m analysis.realtime_r2v3 --q 1 eval analysis/work/issue59/v3-q1.json
"""
import bisect
import itertools
import json
import math
import sys
import time
from pathlib import Path

import numpy as np
import cv2
from scipy.optimize import least_squares

from analysis.realtime_r2 import (Q, FIT, P, ROOT, boxes_of, video, read_at, offline_map, orb_entry, relocalize, img_points,
                                  score_same_path, direction, from_H, lk_h, MIN_INL, protected, NEW_ANCHOR_DEG, LIB_EVERY, RETRY,
                                  dt_of, proj, ground, load_chunks)
from analysis.field_ptz import DIMS

VIEW = (20, 1260, 210, 700)   # 기준점이 '보인다'로 치는 화면 영역(5.1절)
NOISE_PX = 3.0
EVENT_M, LEAD_S, AFTER_S = 2.0, 30, 10


def landmarks():
    """5.1절 기준점 21개(경기장 좌표). 크기는 realign.field_points와 같게"""
    s, L = FIT['box_scale'], FIT['half_len']
    bw = DIMS['box_w'] * FIT.get('box_w_scale', 1.0) / 2
    gw = DIMS['goal_area_w'] * FIT.get('box_w_scale', 1.0) / 2
    bd, gd, spot, r = DIMS['box_d'] * s, DIMS['goal_area_d'] * s, DIMS['spot'] * s, FIT['circle_r']
    half = [(0, -bw), (bd, -bw), (bd, bw), (0, bw), (0, -gw), (gd, -gw), (gd, gw), (0, gw), (spot, 0)]
    pts = half + [(2 * L - x, -y) for x, y in half] + [(L, 0), (L, -r), (L, r)]
    return np.array([[x, y, 0.0] for x, y in pts])


def to_image(cam, T, pts):
    uv, ok = proj(cam, pts)
    h = np.c_[uv, np.ones(len(uv))] @ np.linalg.inv(np.asarray(T)).T
    return h[:, :2] / h[:, 2:3], ok


def pick_start(start, end):
    """구간 안에서 기준점 4개 이상 보이는 첫 프레임과, 넓이가 가장 큰 4점(오프라인 맵 위치 + 잡음)"""
    m = offline_map(Q)
    oa = {int(k): v['cam'] for k, v in m['anchors'].items() if 'cam' in v}
    LM = landmarks()
    for i in range(start, end):
        fr = m['frames'].get(str(i))
        if not fr or fr.get('a') is None or fr['a'] not in oa:
            continue
        uv, ok = to_image(oa[fr['a']], fr['T'], LM)
        vis = [k for k in range(len(LM)) if ok[k] and VIEW[0] <= uv[k, 0] <= VIEW[1] and VIEW[2] <= uv[k, 1] <= VIEW[3]]
        if len(vis) < 4:
            continue
        best = max(itertools.combinations(vis, 4), key=lambda c: cv2.contourArea(cv2.convexHull(uv[list(c)].astype(np.float32))))
        rng = np.random.default_rng(Q * 100000 + start // 25)
        clicked = uv[list(best)] + rng.uniform(-NOISE_PX, NOISE_PX, (4, 2))
        return i, LM[list(best)], clicked, uv[list(best)]
    return None


def solve_cam(world, clicked):
    """C 고정(설치 정보), pan·tilt·roll·f를 4점 재투영 최소제곱으로"""
    base = FIT['cams']['4475']

    def res(x):
        c = {'C': base['C'], 'pan': x[0], 'tilt': x[1], 'roll': x[2], 'f': x[3], 'k1': base['k1']}
        uv, ok = proj(c, world)
        return np.where(ok[:, None], uv - clicked, 500.0).ravel()
    starts = [(p, t, base['roll'], f) for p in np.arange(-math.pi, math.pi, 0.05) for t in (0.03, 0.06, 0.09, 0.12, 0.16) for f in (850, 1000, 1150, 1350, 1600)]
    starts.sort(key=lambda x: float(np.sum(res(x) ** 2)))
    best = None
    for x0 in starts[:10]:
        r = least_squares(res, x0, max_nfev=200)
        if best is None or r.cost < best.cost:
            best = r
    x = best.x
    cam = {'C': base['C'], 'pan': float(x[0]), 'tilt': float(x[1]), 'roll': float(x[2]), 'f': float(x[3]), 'k1': base['k1']}
    return cam, float(np.sqrt(np.mean(res(x) ** 2)))


def run(start, end, out_path):
    t_init = time.perf_counter()
    f0, world, clicked, true_uv = pick_start(start, end)
    cam0, rms = solve_cam(world, clicked)
    init = {'frame': f0, 'world': world.tolist(), 'clicked': np.round(clicked, 2).tolist(), 'offline_uv': np.round(true_uv, 2).tolist(),
            'reproj_rms_px': round(rms, 2), 'cam': cam0, 'seconds': round(time.perf_counter() - t_init, 1)}
    anchors = {0: {'frame': f0, 'cam': cam0}}
    cap = video(Q)
    img = read_at(cap, f0)
    library = []
    e = orb_entry(Q, f0, cv2.cvtColor(img, cv2.COLOR_BGR2GRAY))
    if e:
        library.append(('anchor0', e[0], e[1], 0, np.eye(3)))
    cap.set(cv2.CAP_PROP_POS_FRAMES, f0)
    rec, cpu = {}, []
    a, T, prev, need, wait, next_id = 0, np.eye(3), None, False, 0, 1
    for idx in range(f0, end):
        ok, img = cap.read()
        if not ok:
            break
        if protected(idx):
            rec[idx] = {'how': 'protected'}
            need = True
            continue
        t0 = time.perf_counter()
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        inl = 0
        if idx == f0:
            rec[idx] = {'a': a, 'T': T.copy(), 'how': 'start'}
        elif not need and prev is not None:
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
        rec[idx]['inl'] = int(inl)
        if not need and a is not None:
            cam_est = from_H(T, anchors[a]['cam'])
            rec[idx]['roll'] = round(math.degrees(cam_est['roll']), 3)
            ang = math.degrees(math.acos(max(-1, min(1, direction(cam_est) @ direction(anchors[a]['cam'])))))
            if ang > NEW_ANCHOR_DEG:   # 5.1절: 흰 선 맞춤 없이 LK 추정 카메라를 새 기준으로
                anchors[next_id] = {'frame': idx, 'cam': cam_est}
                a, T, next_id = next_id, np.eye(3), next_id + 1
                rec[idx].update({'a': a, 'T': T.copy(), 'new_anchor': True})
            if (idx - f0) % 25 == 0:   # D3 선 잔차(1초마다)
                dt, _ = dt_of(img, boxes_of(Q).get(idx, []))
                rec[idx]['wl'] = round(score_same_path(anchors[a]['cam'], T, dt), 2)
            if (idx - f0) % LIB_EVERY == 0:
                e = orb_entry(Q, idx, gray)
                if e:
                    library.append((f"key{idx}", e[0], e[1], a, T.copy()))
        cpu.append((time.perf_counter() - t0) * 1000)
        prev = gray
    doc = {'quarter': Q, 'start': start, 'end': end, 'init': init, 'roll0_deg': round(math.degrees(cam0['roll']), 3),
           'anchors': {str(k): v for k, v in anchors.items()},
           'frames': {str(k): ({**v, 'T': np.round(v['T'], 8).tolist()} if 'T' in v else v) for k, v in sorted(rec.items())},
           'cpu_ms': [round(c, 2) for c in cpu], 'versions': {'opencv': cv2.__version__}}
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    Path(out_path).write_text(json.dumps(doc), encoding='utf-8')
    hows = {}
    for v in rec.values():
        hows[v['how']] = hows.get(v['how'], 0) + 1
    print(json.dumps({'init': {k: init[k] for k in ('frame', 'reproj_rms_px', 'seconds')}, 'hows': hows, 'anchors': len(anchors),
                      'cpu_ms_median': float(np.median(cpu))}))


def med(v):
    return float(np.median(v)) if len(v) else None


def detectors(doc):
    """5.2절 D1–D3, 초마다 경고 여부(인과: 그 초까지 자료만)"""
    fr = {int(k): v for k, v in doc['frames'].items()}
    first = min(fr)
    secs = sorted({i // 25 for i in fr})
    roll0 = doc['roll0_deg']
    inl_all, wl_all, recent_wl = [], [], []
    out = {}
    for s in secs:
        frames = [fr[i] for i in range(s * 25, s * 25 + 25) if i in fr]
        for f in frames:
            if f['how'] in ('track', 'lost', 'reloc'):
                bisect.insort(inl_all, f.get('inl', 0))
        last5 = [fr[i].get('inl', 0) for i in range(s * 25 - 100, s * 25 + 25) if i in fr and fr[i]['how'] in ('track', 'lost', 'reloc')]
        d1 = bool(last5) and bool(inl_all) and med(last5) < 0.5 * inl_all[len(inl_all) // 2]
        rolls = [f['roll'] for f in frames if 'roll' in f]
        d2 = bool(rolls) and abs(med(rolls) - roll0) > 1.0
        for f in frames:
            if 'wl' in f:
                recent_wl.append(f['wl'])
                if s - first // 25 < 30:
                    wl_all.append(f['wl'])
        m0 = med(wl_all)
        last10 = recent_wl[-10:]
        d3 = bool(last10) and m0 is not None and med(last10) > 6.0 and med(last10) > 2 * m0
        out[s] = {'D1': d1, 'D2': d2, 'D3': d3}
    return out


def evaluate(path):
    doc = json.loads(Path(path).read_text(encoding='utf-8'))
    f0, end = doc['init']['frame'], doc['end']
    ca = {int(k): v['cam'] for k, v in doc['anchors'].items()}
    cf = {int(k): v for k, v in doc['frames'].items() if 'T' in v}
    m = offline_map(Q)
    oa = {int(k): v['cam'] for k, v in m['anchors'].items() if 'cam' in v}
    of = {int(k): v for k, v in m['frames'].items() if v.get('a') is not None and f0 <= int(k) < end}
    persons = {f['index']: [c['bbox_px'] for c in f['modes']['full']['candidates'] if c['raw_class'] == 'person' and c['score'] >= .5]
               for f in load_chunks(ROOT / f'analysis/work/full/q{Q}/persons') if f0 <= f['index'] < end}
    line_by_min, foot_by_min, foot_by_sec = {}, {}, {}
    for i in range(f0 + (-f0) % 5, end, 5):
        if i not in cf or i not in of or of[i]['a'] not in oa:
            continue
        pc, okc = img_points(ca[cf[i]['a']], cf[i]['T'])
        po, oko = img_points(oa[of[i]['a']], of[i]['T'])
        inside = okc & oko & (po[:, 0] >= 0) & (po[:, 0] < 1280) & (po[:, 1] >= 0) & (po[:, 1] < 720)
        mi = (i - f0) // 1500
        line_by_min.setdefault(mi, []).extend(np.hypot(*(pc[inside] - po[inside]).T).tolist())
        for b in persons.get(i, []):
            p = ((b[0] + b[2]) / 2, b[3])
            gc, go = ground(ca[cf[i]['a']], cf[i]['T'], p), ground(oa[of[i]['a']], of[i]['T'], p)
            if gc is not None and go is not None:
                d = math.dist(gc, go)
                foot_by_min.setdefault(mi, []).append(d)
                foot_by_sec.setdefault(i // 25, []).append(d)
    # 사건: 초마다 발 차이 중앙값 e, 5초 이동 중앙값이 2 m를 넘어가는 초
    es = {s: med(v) for s, v in foot_by_sec.items()}
    events, prev = [], None
    for s in sorted(es):
        win = [es[k] for k in range(s - 4, s + 1) if k in es]
        sm = med(win)
        if prev is None and sm > EVENT_M:
            events.append({'s': s, 'initial': True})
        elif prev is not None and prev <= EVENT_M < sm:
            events.append({'s': s, 'initial': False})
        prev = sm
    det = detectors(doc)
    names = ('D1', 'D2', 'D3', 'any')

    def alarm(s, n):
        d = det.get(s)
        return bool(d) and (any(d.values()) if n == 'any' else d[n])
    det_res = {}
    secs = sorted(det)
    for n in names:
        warned, leads = 0, []
        countable = [e for e in events if not e['initial']]
        for e in countable:
            hits = [s for s in range(e['s'] - LEAD_S, e['s'] + 1) if alarm(s, n)]
            if hits:
                warned += 1
                leads.append(e['s'] - hits[0])
        episodes, on = [], False
        for s in secs:
            a_ = alarm(s, n)
            if a_ and not on:
                episodes.append(s)
            on = a_
        false = [s for s in episodes if not any(e['s'] - LEAD_S <= s <= e['s'] + AFTER_S for e in events)]
        det_res[n] = {'warned': warned, 'events': len(countable), 'recall': round(warned / len(countable), 3) if countable else None,
                      'lead_s_median': med(leads), 'alarm_episodes': len(episodes), 'false_alarms': len(false),
                      'false_per_10min': round(len(false) / ((end - f0) / 25 / 600), 2), 'alarm_seconds': sum(1 for s in secs if alarm(s, n))}
    all_foot = [d for v in foot_by_min.values() for d in v]
    all_line = [d for v in line_by_min.values() for d in v]
    hows = {}
    for v in doc['frames'].values():
        hows[v['how']] = hows.get(v['how'], 0) + 1
    cpu = doc['cpu_ms']
    per_min = [{'min': k, 'line_px': round(med(line_by_min[k]), 1) if line_by_min.get(k) else None,
                'foot_m': round(med(foot_by_min[k]), 2) if foot_by_min.get(k) else None,
                'reloc': sum(1 for i in range(f0 + k * 1500, f0 + k * 1500 + 1500) if doc['frames'].get(str(i), {}).get('how') == 'reloc'),
                'lost': sum(1 for i in range(f0 + k * 1500, f0 + k * 1500 + 1500) if doc['frames'].get(str(i), {}).get('how') == 'lost')}
               for k in sorted(set(line_by_min) | set(foot_by_min))]
    over = next((r['min'] for r in per_min if r['foot_m'] is not None and r['foot_m'] > 1.5), None)
    res = {'quarter': Q, 'start_s': doc['start'] / 25, 'end_s': end / 25, 'start_frame': f0, 'start_delay_s': round((f0 - doc['start']) / 25, 2),
           'init_reproj_rms_px': doc['init']['reproj_rms_px'], 'init_seconds': doc['init']['seconds'],
           'G1_foot_m_median': round(med(all_foot), 3) if all_foot else None, 'foot_m_p90': round(float(np.percentile(all_foot, 90)), 3) if all_foot else None,
           'line_px_median': round(med(all_line), 2) if all_line else None, 'feet': len(all_foot),
           'first_minute_over_1_5m': over, 'per_minute': per_min,
           'events': events, 'detectors': det_res, 'hows': hows, 'anchors': len(doc['anchors']),
           'cpu_ms_median': round(med(cpu), 2), 'cpu_1s_mean_max': round(max(sum(cpu[k:k + 25]) / len(cpu[k:k + 25]) for k in range(0, len(cpu), 25)), 2),
           'calibrated': round(len(cf) / (end - f0), 3)}
    out = Path(path).with_name(Path(path).stem + '-eval.json')
    out.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps({k: v for k, v in res.items() if k not in ('per_minute', 'events')}, ensure_ascii=False))
    return res


if __name__ == '__main__':
    cmd = sys.argv[1]
    if cmd == 'run':
        run(int(sys.argv[2]), int(sys.argv[3]), sys.argv[4])
    elif cmd == 'eval':
        evaluate(sys.argv[2])
