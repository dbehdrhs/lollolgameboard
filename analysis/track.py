"""실험 3: 승인 자산 안의 간단한 추적과 배경 공 오검출 표시. 표준 라이브러리만 쓴다.

입력: 실험 2 detections.json(사람=full, 공=sq420/sq560), 0단계 도구의 프레임 단위 카메라 움직임
(characterize --step 1), 공 후보 주변 잔디 일치율(turfring).
- 사람 추적: ByteTrack 계열 2단계 연결(높은 점수 → 낮은 점수). 이전 박스를 카메라 움직임으로 옮긴 뒤 IoU로 맞춘다.
- 공 추적: 카메라 보정 후 중심 거리로 연결.
- 컷(히스토그램 급변)·큰 팬에서 모든 트랙을 초기화한다.
- 공 표시(기본 경로 변경 없음): screen_static(카메라는 움직이는데 화면 좌표가 고정), off_turf(주변이 이 프레임 잔디 색과 다름).
정답이 없으므로 ID 변경 수는 계산하지 않는다. '끊김 후 근처 재시작' 수를 대리 지표로 낸다.
"""
from __future__ import annotations

import json
import math
import statistics as st
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from analysis import predictions as P  # noqa: E402
from analysis import detect_export as X  # noqa: E402

FRAME_CENTER = (640.0, 360.0)
CUT_HIST_L1 = 0.3
BIG_PAN_PX = 100.0


def move_point(p, m):
    """frame_probe 정의: 이전 프레임 점 p는 다음 프레임에서 c + s*(p-c) + t 에 보인다."""
    if not m:
        return p
    cx, cy = FRAME_CENTER
    return (cx + m['scale'] * (p[0] - cx) + m['tx_px'], cy + m['scale'] * (p[1] - cy) + m['ty_px'])


def move_box(b, m):
    x0, y0 = move_point((b[0], b[1]), m)
    x1, y1 = move_point((b[2], b[3]), m)
    return [x0, y0, x1, y1]


def iou(a, b):
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    if w <= 0 or h <= 0:
        return 0.0
    inter = w * h
    return inter / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter)


def center(b):
    return ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)


def is_reset(m):
    return bool(m) and (m.get('histL1', 0) >= CUT_HIST_L1 or abs(m['tx_px']) >= BIG_PAN_PX or abs(m['ty_px']) >= BIG_PAN_PX)


class Tracker:
    """kind='person': IoU 연결, kind='ball': 중심 거리 연결."""

    def __init__(self, kind, high=0.5, low=0.1, new=0.5, match_iou=0.3, low_iou=0.5, max_lost=10, gate_px=24.0,
                 assoc='iou', speed_h_per_frame=0.15, base_h=0.5, max_h=2.0, size_ratio=1.5):
        self.kind, self.high, self.low, self.new = kind, high, low, new
        self.match_iou, self.low_iou, self.max_lost, self.gate_px = match_iou, low_iou, max_lost, gate_px
        # assoc='iou+dist'(실험 5): IoU 또는 카메라 보정 중심 거리(박스 높이로 정규화) + 크기 일치로 연결.
        # 허용 거리 = (base_h + speed_h_per_frame x 놓친 프레임 수) x 키, 상한 max_h x 키.
        # 0.15 키/프레임 = 25fps에서 초당 3.75 키 ≈ 키 1.8m 기준 6.75m/s(전력 질주 근처). 크기 비는 1/size_ratio..size_ratio.
        self.assoc, self.speed, self.base_h, self.max_h, self.size_ratio = assoc, speed_h_per_frame, base_h, max_h, size_ratio
        self.next_id, self.tracks, self.finished, self.resets, self.reassoc = 1, [], [], [], []

    def dist_gate(self, tr, det):
        """(정규화 거리, 허용, 크기 비) — 박스 높이 기준."""
        h = max(1.0, tr['pred'][3] - tr['pred'][1])
        dh = max(1.0, det['bbox_px'][3] - det['bbox_px'][1])
        (a, b), (c, d) = center(tr['pred']), center(det['bbox_px'])
        allow = min(self.max_h, self.base_h + self.speed * tr['lost'])
        return math.hypot(a - c, b - d) / h, allow, dh / h

    def _score(self, tr, det, threshold):
        if self.kind == 'person':
            v = iou(tr['pred'], det['bbox_px'])
            if self.assoc == 'iou+dist':
                nd, allow, ratio = self.dist_gate(tr, det)
                size_ok = 1 / self.size_ratio <= ratio <= self.size_ratio
                if v >= threshold or (size_ok and nd <= allow):
                    return v + (1 - nd / allow if nd <= allow and size_ok else 0)
                return None
            return v if v >= threshold else None
        (a, b), (c, d) = center(tr['pred']), center(det['bbox_px'])
        dist = math.hypot(a - c, b - d)
        gate = max(self.gate_px, 3 * max(det['bbox_px'][2] - det['bbox_px'][0], det['bbox_px'][3] - det['bbox_px'][1]))
        return -dist if dist <= gate else None

    def _greedy(self, tracks, dets, threshold):
        pairs = []
        for i, tr in enumerate(tracks):
            for j, det in enumerate(dets):
                s = self._score(tr, det, threshold)
                if s is not None:
                    pairs.append((s, i, j))
        pairs.sort(key=lambda x: -x[0])
        used_t, used_d, out = set(), set(), []
        for s, i, j in pairs:
            if i in used_t or j in used_d:
                continue
            used_t.add(i); used_d.add(j); out.append((i, j))
        return out, [t for k, t in enumerate(tracks) if k not in used_t], [d for k, d in enumerate(dets) if k not in used_d]

    def _finish(self, tr, reason):
        tr['end_reason'] = reason
        self.finished.append(tr)

    def step(self, frame_index, dets, motion):
        if is_reset(motion):
            for tr in self.tracks:
                self._finish(tr, 'reset')
            self.tracks = []
            self.resets.append(frame_index)
        for tr in self.tracks:
            vx, vy = tr['vel']
            b = move_box(tr['box'], motion)
            tr['pred'] = [b[0] + vx, b[1] + vy, b[2] + vx, b[3] + vy]
        hi = [d for d in dets if d['score'] >= self.high]
        lo = [d for d in dets if self.low <= d['score'] < self.high]
        m1, rest_t, rest_hi = self._greedy(self.tracks, hi, self.match_iou)
        active_rest = [t for t in rest_t if t['lost'] == 0]
        m2, _, _ = self._greedy(active_rest, lo, self.low_iou)
        matched = [(self.tracks[i], hi[j]) for i, j in m1] + [(active_rest[i], lo[j]) for i, j in m2]
        matched_ids = set()
        for tr, det in matched:
            if tr['lost'] > 0 and self.kind == 'person':
                nd, allow, ratio = self.dist_gate(tr, det)
                self.reassoc.append({'track': tr['id'], 'frame': frame_index, 'lost_frames': tr['lost'], 'iou': round(iou(tr['pred'], det['bbox_px']), 3),
                                     'dist_over_height': round(nd, 3), 'allow_over_height': round(allow, 3), 'height_ratio': round(ratio, 3),
                                     'last_bbox': tr['dets'][-1]['bbox_px'], 'last_frame': tr['last'], 'new_bbox': det['bbox_px'], 'new_score': det['score'],
                                     'others_within_gate': sum(1 for o in self.tracks if o is not tr and o['lost'] == 0 and
                                                              math.hypot(*(x - y for x, y in zip(center(o['box']), center(det['bbox_px'])))) <= allow * max(1.0, tr['pred'][3] - tr['pred'][1]))})
            pc, nc = center(tr['pred']), center(det['bbox_px'])
            ox, oy = tr['vel']
            tr['vel'] = (0.5 * ox + 0.5 * (nc[0] - (pc[0] - ox)), 0.5 * oy + 0.5 * (nc[1] - (pc[1] - oy)))
            tr.update(box=det['bbox_px'], lost=0, last=frame_index)
            tr['frames'].append(frame_index); tr['dets'].append(det)
            det['track_id'] = tr['id']; matched_ids.add(tr['id'])
        survivors = []
        for tr in self.tracks:
            if tr['id'] in matched_ids:
                survivors.append(tr); continue
            tr['lost'] += 1
            tr['box'] = tr['pred']
            if tr['lost'] > self.max_lost:
                self._finish(tr, 'lost')
            else:
                survivors.append(tr)
        for det in rest_hi:
            if det['score'] >= self.new:
                tr = {'id': self.next_id, 'box': det['bbox_px'], 'pred': det['bbox_px'], 'vel': (0.0, 0.0), 'lost': 0,
                      'start': frame_index, 'last': frame_index, 'frames': [frame_index], 'dets': [det]}
                det['track_id'] = tr['id']; self.next_id += 1; survivors.append(tr)
        self.tracks = survivors

    def close(self):
        for tr in self.tracks:
            self._finish(tr, 'end_of_clip')
        self.tracks = []
        return self.finished


def restart_proxy(tracks, motions, window=15, radius=30.0, details=None):
    """끊긴(lost) 트랙의 마지막 위치 근처(카메라 보정)에서 window 프레임 안에 새 트랙이 시작한 수. ID 변경의 대리 지표.
    details에 리스트를 주면 사례별 정보를 채운다(판정 없음)."""
    starts = sorted(tracks, key=lambda t: t['start'])
    count = 0
    for tr in tracks:
        if tr.get('end_reason') != 'lost':
            continue
        last = tr['last']
        pos = center(tr['dets'][-1]['bbox_px'])
        for nt in starts:
            if nt['id'] == tr['id'] or not (last < nt['start'] <= last + window):
                continue
            p = pos
            for f in range(last + 1, nt['start'] + 1):
                p = move_point(p, motions.get(f))
            q = center(nt['dets'][0]['bbox_px'])
            if math.hypot(p[0] - q[0], p[1] - q[1]) <= radius:
                count += 1
                if details is not None:
                    details.append({'lost_track': tr['id'], 'lost_last_frame': last, 'lost_last_bbox': tr['dets'][-1]['bbox_px'],
                                    'lost_last_score': tr['dets'][-1]['score'], 'new_track': nt['id'], 'new_first_frame': nt['start'],
                                    'new_first_bbox': nt['dets'][0]['bbox_px'], 'new_first_score': nt['dets'][0]['score'],
                                    'gap_frames': nt['start'] - last, 'camera_compensated_distance_px': round(math.hypot(p[0] - q[0], p[1] - q[1]), 1),
                                    'predicted_center_at_new_start': [round(p[0], 1), round(p[1], 1)]})
                break
    return count


def screen_static_flags(tracks, motions, min_len=5, cam_px=15.0, still_px=3.0):
    """카메라 누적 이동은 cam_px 이상인데 화면 좌표 변화가 still_px 이하인 공 트랙의 후보에 표시."""
    flagged = set()
    for tr in tracks:
        fr = tr['frames']
        if len(fr) < min_len:
            continue
        cam = sum(math.hypot(motions[f]['tx_px'], motions[f]['ty_px']) for f in range(fr[0] + 1, fr[-1] + 1) if motions.get(f))
        cs = [center(d['bbox_px']) for d in tr['dets']]
        spread = max(math.hypot(a[0] - cs[0][0], a[1] - cs[0][1]) for a in cs)
        if cam >= cam_px and spread <= still_px:
            for d in tr['dets']:
                flagged.add(id(d))
    return flagged


def world_static_flags(tracks, motions, min_len=8, cam_px=15.0, resid_px=3.0):
    """트랙의 화면 위치 변화가 카메라 움직임만으로 설명되면(세상 기준 정지) 표시한다.
    배경의 고정 물체를 시사하지만, 땅에 멈춰 있는 실제 공도 같은 표시를 받는다(오검출 판정 아님)."""
    flagged, detail = set(), []
    for tr in tracks:
        fr = tr['frames']
        if len(fr) < min_len:
            continue
        cam = sum(math.hypot(motions[f]['tx_px'], motions[f]['ty_px']) for f in range(fr[0] + 1, fr[-1] + 1) if motions.get(f))
        p = center(tr['dets'][0]['bbox_px'])
        by_frame = {f: center(d['bbox_px']) for f, d in zip(fr, tr['dets'])}
        resid = []
        for f in range(fr[0] + 1, fr[-1] + 1):
            p = move_point(p, motions.get(f))
            if f in by_frame:
                q = by_frame[f]
                resid.append(math.hypot(p[0] - q[0], p[1] - q[1]))
        mx = max(resid) if resid else 0
        detail.append({'track': tr['id'], 'frames': [fr[0], fr[-1]], 'len': len(fr), 'camera_px': round(cam, 1), 'max_residual_px': round(mx, 1),
                       'center_first': [round(v, 1) for v in center(tr['dets'][0]['bbox_px'])]})
        if cam >= cam_px and mx <= resid_px:
            for d in tr['dets']:
                flagged.add(id(d))
    return flagged, detail


def length_stats(tracks):
    lens = sorted(len(t['frames']) for t in tracks)
    if not lens:
        return {'tracks': 0}
    return {'tracks': len(lens), 'len_min': lens[0], 'len_median': st.median(lens), 'len_max': lens[-1],
            'len>=25': sum(l >= 25 for l in lens), 'len>=125': sum(l >= 125 for l in lens), 'len<5': sum(l < 5 for l in lens),
            'end_reason': {r: sum(t['end_reason'] == r for t in tracks) for r in ('lost', 'reset', 'end_of_clip')}}


def load_motions(path):
    rows = json.loads(Path(path).read_text(encoding='utf-8'))['rows']
    out = {}
    for r in rows:
        if 'motion' in r:
            out[r['requestedIndex']] = {**r['motion'], 'histL1': r.get('histL1', 0)}
    return out


def build_items(det_path, out_path, modes=('sq420', 'sq560'), floor=0.1):
    d = json.loads(Path(det_path).read_text(encoding='utf-8'))
    items = []
    for f in d['frames']:
        pts = []
        for m in modes:
            for c in f['modes'][m]['candidates']:
                if c['raw_class'] == 'sports_ball' and c['score'] >= floor:
                    b = c['bbox_px']; pts.append([round((b[0] + b[2]) / 2, 2), round((b[1] + b[3]) / 2, 2), round(max(b[2] - b[0], b[3] - b[1]), 2)])
        uniq = sorted({tuple(p) for p in pts})
        if uniq:
            items.append({'index': f['index'], 'points': [list(p) for p in uniq]})
    Path(out_path).write_text(json.dumps(items), encoding='utf-8')
    return sum(len(i['points']) for i in items)


def run(det_folder, motion_path, turf_path, out_folder):
    det_folder, out = Path(det_folder), Path(out_folder)
    out.mkdir(parents=True, exist_ok=True)
    d = json.loads((det_folder / 'detections.json').read_text(encoding='utf-8'))
    load = json.loads((det_folder / 'run-meta.json').read_text(encoding='utf-8'))['load']
    motions = load_motions(motion_path)
    turf = {}
    for row in json.loads(Path(turf_path).read_text(encoding='utf-8'))['rows']:
        if not row['aligned']:
            continue
        idx = row['index']
        turf[idx] = row
    # 공 후보 → 잔디 일치율 (같은 순서로 만든 items와 대응)
    items = json.loads((out / 'turf-items.json').read_text(encoding='utf-8'))
    frac = {}
    for it in items:
        row = turf.get(it['index'])
        if row:
            for p, v in zip(it['points'], row['fractions']):
                frac[(it['index'], p[0], p[1])] = v
    frames = sorted(d['frames'], key=lambda f: f['index'])
    report = {'source_detections': str(det_folder), 'motion': str(motion_path), 'turf': str(turf_path)}
    ptr = Tracker('person', high=0.5, low=0.1, new=0.5, match_iou=0.3, low_iou=0.5, max_lost=10)
    btr = {m: Tracker('ball', high=0.3, low=0.1, new=0.3, max_lost=5, gate_px=24.0) for m in ('sq420', 'sq560')}
    per_frame_active = []
    for f in frames:
        mo = motions.get(f['index'])
        persons = [dict(c) for c in f['modes']['full']['candidates'] if c['raw_class'] == 'person']
        f['_persons'] = persons
        ptr.step(f['index'], persons, mo)
        per_frame_active.append(sum(1 for t in ptr.tracks if t['lost'] == 0))
        for m, tr in btr.items():
            balls = [dict(c) for c in f['modes'][m]['candidates'] if c['raw_class'] == 'sports_ball']
            f['_balls_' + m] = balls
            tr.step(f['index'], balls, mo)
    ptracks = ptr.close()
    btracks = {m: t.close() for m, t in btr.items()}
    report['person_tracks'] = {**length_stats(ptracks), 'active_per_frame_median': st.median(per_frame_active),
                               'restart_near_lost_proxy': restart_proxy(ptracks, motions), 'resets': ptr.resets}
    report['camera'] = {'pairs': len(motions), 'moving_pairs(>2px or >0.5%)': sum(1 for m in motions.values() if abs(m['tx_px']) > 2 or abs(m['ty_px']) > 2 or abs(m['scale'] - 1) > .005),
                        'max_abs_tx_px': max(abs(m['tx_px']) for m in motions.values()), 'max_histL1': max(m['histL1'] for m in motions.values())}
    flags = {}
    for m in ('sq420', 'sq560'):
        static = screen_static_flags(btracks[m], motions)
        wstatic, wdetail = world_static_flags(btracks[m], motions)
        cands = [(f['index'], c) for f in frames for c in f['_balls_' + m] if c['score'] >= 0.3]
        def off(fi, c):
            b = c['bbox_px']
            v = frac.get((fi, round((b[0] + b[2]) / 2, 2), round((b[1] + b[3]) / 2, 2)))
            return None if v is None else v < 0.5
        for fi, c in [(f['index'], c) for f in frames for c in f['_balls_' + m]]:
            c['flag_screen_static'] = id(c) in static
            c['flag_world_static'] = id(c) in wstatic
            c['flag_off_turf'] = off(fi, c)
        n_static = sum(1 for _, c in cands if c['flag_screen_static'])
        n_off = sum(1 for _, c in cands if c['flag_off_turf'])
        n_unknown = sum(1 for _, c in cands if c['flag_off_turf'] is None)
        n_either = sum(1 for _, c in cands if c['flag_screen_static'] or c['flag_off_turf'])
        n_world = sum(1 for _, c in cands if c['flag_world_static'])
        upper = sum(1 for _, c in cands if center(c['bbox_px'])[1] < 250)
        upper_flag = sum(1 for _, c in cands if center(c['bbox_px'])[1] < 250 and (c['flag_screen_static'] or c['flag_off_turf']))
        flags[m] = {'ball>=0.3': len(cands), 'flag_screen_static': n_static, 'flag_off_turf': n_off, 'off_turf_unknown': n_unknown,
                    'either_flag(screen_static|off_turf)': n_either, 'flag_world_static(참고, 정지한 실제 공도 해당)': n_world,
                    'long_ball_tracks(len>=8)': wdetail, 'would_remain_if_excluded(not applied)': len(cands) - n_either,
                    'upper(y<250)': upper, 'upper_with_flag': upper_flag, 'ball_tracks': length_stats(btracks[m])}
    report['ball_flags'] = flags
    # predictions: 사람 full + 공 sq420, 트랙 ID와 표시 포함 (영상 1Q 1개 파일)
    runtime = X.runtime_from_load(load, 'Chrome headless (Windows), analysis_probe detect')
    pframes = []
    for f in frames:
        objs = []
        for c in f['_persons']:
            o = X.to_object(c, False); o['local_track_id'] = f"p{c['track_id']}" if 'track_id' in c else None; objs.append(o)
        sel = f['modes']['sq420']['ball_selected']
        sel_box = f['modes']['sq420']['candidates'][sel]['bbox_px'] if sel is not None else None
        for c in f['_balls_sq420']:
            o = X.to_object(c, c['bbox_px'] == sel_box)
            o['local_track_id'] = f"b{c['track_id']}" if 'track_id' in c else None
            o['flag_screen_static'] = c['flag_screen_static']; o['flag_off_turf'] = c['flag_off_turf']; o['flag_world_static'] = c['flag_world_static']
            objs.append(o)
        pframes.append({'decoded_pts_ticks': f['ptsTicks'], 'frame_index': f['ptsTicks'] // 512, 'objects': objs})
    doc = X.run_doc('video/' + d['cfg']['video'], d['cfg']['quarter'], 'full+sq420ball+track', pframes, d.get('normalizeUsed'),
                    'video decode (Chrome, rVFC PTS)', runtime)
    doc['tracker_version'] = 'exp3 greedy ByteTrack-like: person IoU(0.3 high/0.5 low) max_lost=10; ball center gate max(24px,3*size) max_lost=5; camera-motion compensated; reset on histL1>=0.3 or pan>=100px'
    errs = P.validate(doc)
    name = 'predictions_video_q1_full+sq420ball+track.json'
    (out / name).write_text(json.dumps(doc, ensure_ascii=False), encoding='utf-8')
    report['predictions'] = {name: errs or 'OK'}
    report['predictions_files'] = 1
    report['runtime'] = runtime
    (out / 'track-summary.json').write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    if sys.argv[1] == 'items':
        print(build_items(sys.argv[2], sys.argv[3]), 'points')
    else:
        run(*sys.argv[2:6])
