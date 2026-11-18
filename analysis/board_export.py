"""앱 작전판 자동 레이어용 정적 데이터 내보내기 (미리 계산한 검출 결과 → app/auto/).

좌표: 경기장 보정이 없다. 구간(컷 없는 연속 구간)의 첫 화면을 기준으로 카메라 움직임(이동+배율)을 누적 역보정한
'카메라 보정 화면 좌표'를 쓴다. 실제 경기장 위치가 아니며 미터 의미가 없다. 구간마다 가로세로 비율을 유지해
작전판 영역에 맞춘다(작전판 그림은 표시용일 뿐).
사람 점 = 박스 하단 중앙(근사, 발 접점 아님). 역할·팀 미지정. 공 = B2 선택(점수≥0.3)만.
출처: det(이 프레임 검출, 관측) / est(추적이 놓친 동안 예측한 위치, 관측 아님). 기본 표시는 관측만.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from analysis.track import Tracker, load_motions, is_reset, FRAME_CENTER, restart_proxy  # noqa: E402

GAP_MAX = 11          # 짧은 공백 보간 상한: 빠진 프레임 ≤10(기본 추적기 유지 한도 0.4초)과 같게(PM 결정 2026-11-16)
DATA_VERSION = 'auto-board-v4'
REFIT_FRAMES = 750    # 긴 좌표 구간은 30초마다 작전판 축척만 다시 맞춘다(추적·보간·카메라 체인은 이어짐). 12분 구간에서 시야가 판의 16–20%로 작아지던 문제(2026-11-17)
SMOOTH_WIN = 5        # 표시 평활: 같은 트랙 연속 관측의 가운데 정렬 5프레임 중앙값(원 관측은 그대로 둔다)
SMOOTH_H_RATIO = 1.25  # 평활 끊기(박스 높이 급변): 창 안 박스 높이 최대/최소 > 1.25면 창을 줄인다. 연속 프레임 높이비 p99 1.15·p99.9 1.39(1Q 전체) — 정상 움직임은 거의 안 걸리고 가림·잘림은 걸림. None=끔
SMOOTH_DEV_FRAC = 0.15 # 평활 끊기(원 값과 편차): |평활-원| > 0.15 × 그 프레임 박스 높이면 창을 줄이고, 3프레임도 넘으면 원 값(편차/높이 p99 0.07의 약 2배)
SMOOTH_DEV_MAX_PX = 12.0  # 평활 끊기(원 값과 편차 절대 상한, 그 프레임 화면 px): 정상 평활 편차 p99.9 약 9px 위, 카메라 가까운 큰 박스의 49px 이탈은 막음. None=끔
EXT_TRACKER = dict(high=0.5, low=0.1, new=0.5, match_iou=0.3, low_iou=0.5, max_lost=25, assoc='iou+dist')  # 실험 5 확장 연결(판정 전, 선택 옵션)
BALL_ALLOW_PX_PER_FRAME = 15.0   # 공 기준점 일치 확인(ball_temporal과 같은 기준)
PENDING_SHOW = 25     # 연결 보류 새 트랙 표시 프레임 수

PERSON_MIN = 0.3
DOC_COMMON = {
    'schema': 'lollolfc-auto-board/2',
    'coordinate': 'camera-compensated screen coordinates of each segment reference frame, fitted to the board with the camera views (aspect kept); NOT pitch coordinates; no metric meaning',
    'person_point': 'bbox bottom-center (approximation, not footpoint)',
    'sources': {'det': 'detected in this frame (observed)', 'interp': 'offline linear interpolation of a short gap (<=1s) between observations of the same track / consistent B2 ball anchors (not observed; uses future frames)',
                'est': 'tracker prediction while lost, track never reappeared within 1s (not observed)'},
    'view': 'screen view (not a pitch trapezoid): current camera view rectangle from measured translation+scale only (no rotation/perspective); v=[x0,y0,x1,y1], vp=polygon; null when unknown',
    'vis': 'for interp/est points: in = inside the screen view (occlusion estimate), out = outside (off-screen estimate)',
    'refit': 'long coordinate segments are split every 30s for board scale only; tracking, interpolation and camera chain continue across refit',
    'interp_limit': 'same track id / consistent B2 ball anchors, at most 10 missing frames (0.4s, baseline tracker max_lost)',
    'pending_links': 'possible re-identification (new track near a lost one) NOT linked automatically; awaiting human judgment',
    'person_min_score': 0.3, 'tracker': 'baseline IoU, max_lost=10', 'data_version': DATA_VERSION,
    'options': {'id2': 'extended tracker id (iou+dist, max_lost 25) - optional, before human judgment, not default',
                'alt=b2t': 'B2t ball selection (includes low-score candidates) - optional, before human judgment, not default; only where 25fps ball candidates exist',
                'sx/sy': 'display smoothing: centered 5-frame median of the same baseline track, contiguous observations only; raw x/y kept'}}
W, H = 1280, 720
BOARD_ASPECT = 105 / 68     # 작전판 그림 비율(표시용, 미터 아님)
MARGIN = 0.06


class CameraFrame:
    """기준 프레임 → 현재 프레임 누적 변환 p_t = c + S*(p_ref - c) + T 를 유지하고 역변환한다."""

    def __init__(self):
        self.S, self.T = 1.0, (0.0, 0.0)

    def advance(self, m):
        # 새 프레임 움직임 p' = c + s*(p - c) + t 를 합성: S' = s*S, T' = s*T + t
        s, tx, ty = m['scale'], m['tx_px'], m['ty_px']
        self.S, self.T = s * self.S, (s * self.T[0] + tx, s * self.T[1] + ty)

    def to_ref(self, p):
        cx, cy = FRAME_CENTER
        return (cx + (p[0] - cx - self.T[0]) / self.S, cy + (p[1] - cy - self.T[1]) / self.S)


def segments(frames, motions):
    """컷·큰 팬·움직임 값 없음·프레임 누락에서 구간을 나눈다."""
    segs, cur = [], []
    for f in frames:
        i = f['index']
        if cur:
            m = motions.get(i)
            why = 'frame_gap' if i != cur[-1]['index'] + 1 else 'motion_missing' if m is None else 'reset' if is_reset(m) else None
            if why:
                segs.append((cur, why))
                cur = []
        cur.append(f)
    if cur:
        segs.append((cur, 'end'))
    return segs


def fit(points):
    """기준 화면 좌표 점들을 비율 유지로 작전판 [0,1]x[0,1]에 맞추는 변환."""
    if not points:
        return {'x0': 0, 'y0': 0, 'scale': 1 / W, 'ox': 0, 'oy': 0}
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    w, h = max(1.0, x1 - x0), max(1.0, y1 - y0)
    # scale = 기준 px 1개가 작전판 가로의 몇 비율인지. 같은 길이는 세로로 scale*BOARD_ASPECT 비율(작전판이 가로로 긴 그림이므로).
    usable = 1 - 2 * MARGIN
    scale = min(usable / w, usable / (h * BOARD_ASPECT))
    ox = (1 - w * scale) / 2
    oy = (1 - h * scale * BOARD_ASPECT) / 2
    return {'x0': x0, 'y0': y0, 'scale': scale, 'ox': ox, 'oy': oy}


def to_board(p, F):
    return (round(F['ox'] + (p[0] - F['x0']) * F['scale'], 4), round(F['oy'] + (p[1] - F['y0']) * F['scale'] * BOARD_ASPECT, 4))


def export_clip(det_folder, motion_path, quarter, clip_name):
    d = json.loads((Path(det_folder) / 'detections.json').read_text(encoding='utf-8'))
    motions = load_motions(motion_path)
    frames = sorted(d['frames'], key=lambda f: f['index'])
    def ball_lookup(i, by={f['index']: f for f in frames}):
        m = by[i]['modes'].get('sq420')
        return m['candidates'][m['ball_selected']] if m and m['ball_selected'] is not None else None
    # B2t(확장, 판정 전): 25fps 공 후보가 있는 창에서만. ball_temporal 규칙(컷·모션 누락 경계 중단) 그대로.
    from analysis import ball_temporal as BT
    sel = BT.select([{'index': f['index'], 'candidates': f['modes']['sq420']['candidates'], 'ball_selected': f['modes']['sq420']['ball_selected']}
                     for f in frames if 'sq420' in f['modes']], motions) if all('sq420' in f['modes'] for f in frames) else {}
    by = {f['index']: f for f in frames}
    def b2t_lookup(i):
        sv = sel.get(i)
        if not sv or sv['candidate_index'] is None:
            return None
        return by[i]['modes']['sq420']['candidates'][sv['candidate_index']], sv['source']
    out_segments, metrics = [], []
    for seg_frames, ended_by in segments(frames, motions):
        rows, pending = build_segment(seg_frames, motions, ball_lookup, b2t_lookup if sel else None)
        metrics.append({'step_raw': jitter(rows, 'ref'), 'step_smoothed': jitter(rows, 'sref'), 'accel_raw': jitter2(rows, 'ref'), 'accel_smoothed': jitter2(rows, 'sref')})
        F, out_frames = finish_segment(rows)
        out_segments.append({'start_frame': seg_frames[0]['index'], 'end_frame': seg_frames[-1]['index'], 'reference_frame': seg_frames[0]['index'],
                             'started_by': 'start' if not out_segments else out_segments[-1]['ended_by'], 'ended_by': ended_by, 'fit': F,
                             'pending_links': pending, 'ref_v': out_frames[0]['v'], 'jitter_px_median': metrics[-1], 'frames': out_frames})
    return {**DOC_COMMON, 'quarter': quarter, 'clip': clip_name, 'video': d['cfg']['video'], 'ball_step': 1, 'b2t_available': bool(sel),
            'data_label': f'{DATA_VERSION} · 10초 창 검출({Path(det_folder).name}) · {time.strftime("%Y-%m-%d")}', 'segments': out_segments}


def view_rect_ref(cam):
    """현재 프레임 화면(0,0)-(W,H)을 구간 기준 좌표로 되돌린 사각형(이동·배율 모델이라 축 정렬 사각형)."""
    a, b = cam.to_ref((0.0, 0.0)), cam.to_ref((float(W), float(H)))
    return (min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1]))


def smooth_tracks(rows):
    """같은 기본 추적 ID의 연속(빈 프레임 없음) 관측에 가운데 정렬 중앙값(대칭 3 또는 5프레임)을 붙인다(o['sref'])."""
    seq = {}
    for r in rows:
        for o in r['objs']:
            if o['k'] == 'p' and o['src'] == 'det' and o['id'] is not None:
                seq.setdefault(o['id'], []).append((r['f']['index'], o))
    half = SMOOTH_WIN // 2
    for items in seq.values():
        frames = {f: o for f, o in items}
        for f, o in items:
            # 대칭 창(홀수 길이)만: 양쪽으로 공백 없이 이어진 만큼, 최대 half. 끝점(h=0)은 원 관측 그대로.
            h = 0
            while h < half and (f - h - 1) in frames and (f + h + 1) in frames:
                h += 1
            while h:
                win = [frames[g] for g in range(f - h, f + h + 1)]
                hs = [w.get('bh') for w in win]
                if SMOOTH_H_RATIO and None not in hs and max(hs) > SMOOTH_H_RATIO * min(hs):
                    h -= 1; continue          # 가림·잘림·화면 끝으로 박스 높이가 급변한 프레임을 섞지 않는다
                xs, ys = sorted(w['ref'][0] for w in win), sorted(w['ref'][1] for w in win)
                sp = (xs[h], ys[h])
                lim = [SMOOTH_DEV_FRAC * o['bh']] if SMOOTH_DEV_FRAC and o.get('bh') else []
                lim += [SMOOTH_DEV_MAX_PX / o['sc']] if SMOOTH_DEV_MAX_PX and o.get('sc') else []   # 화면 px → 기준 좌표
                if lim and ((sp[0] - o['ref'][0]) ** 2 + (sp[1] - o['ref'][1]) ** 2) ** .5 > min(lim):
                    h -= 1; continue          # 평활 값이 원 관측에서 박스 높이 대비 크게 벗어나면 더 작은 창 → 원 값
                o['sref'] = sp
                break


def jitter(rows, key):
    """같은 트랙 연속 관측의 프레임 간 이동 거리(기준 px) 중앙값. key='ref'(원) 또는 'sref'(평활)."""
    last, d = {}, []
    for r in rows:
        seen = set()
        for o in r['objs']:
            if o['k'] == 'p' and o['src'] == 'det' and o['id'] is not None and key in o:
                p = o[key]; prev = last.get(o['id'])
                if prev and prev[0] == r['f']['index'] - 1:
                    d.append(((p[0] - prev[1][0]) ** 2 + (p[1] - prev[1][1]) ** 2) ** .5)
                last[o['id']] = (r['f']['index'], p); seen.add(o['id'])
    d.sort()
    return round(d[len(d) // 2], 3) if d else None


def jitter2(rows, key):
    """같은 트랙 연속 3프레임 2차 차분 |p(t+1) - 2p(t) + p(t-1)|(기준 px) 중앙값. 등속 움직임은 0이라 떨림 지표로 더 적합."""
    hist, d = {}, []
    for r in rows:
        for o in r['objs']:
            if o['k'] == 'p' and o['src'] == 'det' and o['id'] is not None and key in o:
                h = hist.setdefault(o['id'], [])
                if h and h[-1][0] != r['f']['index'] - 1:
                    h.clear()
                h.append((r['f']['index'], o[key]))
                if len(h) >= 3:
                    (a, pa), (b, pb), (c, pc) = h[-3:]
                    d.append(((pc[0] - 2 * pb[0] + pa[0]) ** 2 + (pc[1] - 2 * pb[1] + pa[1]) ** 2) ** .5)
    d.sort()
    return round(d[len(d) // 2], 3) if d else None


def build_segment(seg_frames, motions, ball_lookup, b2t_lookup=None):
    """한 연속 구간: 관측(det) 사람·공, 추적 예측(est), 짧은 공백 보간(interp), 연결 보류 표시, 카메라 시야.
    ball_lookup(frame) → B2 선택 후보 dict 또는 None(그 프레임 공 미처리/없음은 구분하지 않음)."""
    cam = CameraFrame(); tr = Tracker('person'); tr2 = Tracker('person', **EXT_TRACKER); rows = []
    for k, f in enumerate(seg_frames):
        if k:
            cam.advance(motions[f['index']])
        persons = [dict(c) for c in f['modes']['full']['candidates'] if c['raw_class'] == 'person']
        persons2 = [dict(c) for c in persons]
        tr.step(f['index'], persons, motions.get(f['index']) if k else None)
        tr2.step(f['index'], persons2, motions.get(f['index']) if k else None)
        objs = []
        for c, c2 in zip(persons, persons2):
            if c['score'] >= PERSON_MIN:
                b = c['bbox_px']
                objs.append({'k': 'p', 'id': c.get('track_id'), 'id2': c2.get('track_id'), 'src': 'det', 's': round(c['score'], 3), 'ref': cam.to_ref(((b[0] + b[2]) / 2, b[3])),
                             'bh': (b[3] - b[1]) / cam.S, 'sc': cam.S})   # bh: 기준 좌표 박스 높이(평활 끊기용, 내보내지 않음)
        for t in tr.tracks:
            if t['lost'] > 0:
                b = t['pred']
                objs.append({'k': 'p', 'id': t['id'], 'src': 'est', 's': None, 'ref': cam.to_ref(((b[0] + b[2]) / 2, b[3]))})
        if b2t_lookup is not None:
            alt = b2t_lookup(f['index'])
            if alt is not None:
                cand, source = alt
                b = cand['bbox_px']
                objs.append({'k': 'b', 'id': None, 'src': 'det', 'alt': 'b2t', 'b2t_src': source, 's': round(cand['score'], 3),
                             'ref': cam.to_ref(((b[0] + b[2]) / 2, (b[1] + b[3]) / 2))})
        bc = ball_lookup(f['index'])
        if bc is not None:
            b = bc['bbox_px']
            objs.append({'k': 'b', 'id': None, 'src': 'det', 's': round(bc['score'], 3), 'ref': cam.to_ref(((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)),
                         'size': max(b[2] - b[0], b[3] - b[1])})
        rows.append({'f': f, 'objs': objs, 'view': view_rect_ref(cam)})
    tracks = tr.close()
    by_index = {r['f']['index']: r for r in rows}
    # 사람: 같은 추적 ID가 다시 나타난 짧은 공백만 보간(카메라 보정 좌표에서 선형). 그 공백의 추적 예측(est)은 보간으로 대체.
    det_pos = {}
    for r in rows:
        for o in r['objs']:
            if o['k'] == 'p' and o['src'] == 'det' and o['id'] is not None:
                det_pos.setdefault(o['id'], []).append((r['f']['index'], o['ref']))
    for tid, seq in det_pos.items():
        for (fa, pa), (fb, pb) in zip(seq, seq[1:]):
            if 1 < fb - fa <= GAP_MAX:
                for fi in range(fa + 1, fb):
                    r = by_index.get(fi)
                    if r is None:
                        continue
                    w = (fi - fa) / (fb - fa)
                    r['objs'] = [o for o in r['objs'] if not (o['k'] == 'p' and o['src'] == 'est' and o['id'] == tid)]
                    r['objs'].append({'k': 'p', 'id': tid, 'src': 'interp', 's': None, 'gap': fb - fa,
                                      'ref': (pa[0] + (pb[0] - pa[0]) * w, pa[1] + (pb[1] - pa[1]) * w)})
    # 공: B2 기준점 사이 짧은 공백. 두 기준점이 같은 공으로 보일 때만(카메라 보정 후 거리 확인).
    anchors = [(r['f']['index'], o) for r in rows for o in r['objs'] if o['k'] == 'b' and o['src'] == 'det' and not o.get('alt')]
    for (fa, oa), (fb, ob) in zip(anchors, anchors[1:]):
        gap = fb - fa
        if gap <= 1 or gap > GAP_MAX:
            continue
        allow = max(12.0, 3 * max(oa['size'], ob['size'])) + BALL_ALLOW_PX_PER_FRAME * gap
        if ((oa['ref'][0] - ob['ref'][0]) ** 2 + (oa['ref'][1] - ob['ref'][1]) ** 2) ** .5 > allow:
            continue
        for fi in range(fa + 1, fb):
            r = by_index.get(fi)
            if r is None:
                continue
            w = (fi - fa) / gap
            r['objs'].append({'k': 'b', 'id': None, 'src': 'interp', 's': None, 'gap': gap,
                              'ref': (oa['ref'][0] + (ob['ref'][0] - oa['ref'][0]) * w, oa['ref'][1] + (ob['ref'][1] - oa['ref'][1]) * w)})
    # ID가 바뀐 재연결 후보(끊김 후 근처 새 트랙): 잇지 않고 새 트랙 첫 1초에 '연결 보류' 표시
    seg_motions = {r['f']['index']: motions.get(r['f']['index']) for r in rows[1:]}
    details = []
    restart_proxy(tracks, seg_motions, details=details)
    pending = []
    for d in details:
        lb, nb = d['lost_last_bbox'], d['new_first_bbox']
        pending.append({'lost_track': d['lost_track'], 'lost_last_frame': d['lost_last_frame'], 'new_track': d['new_track'], 'new_first_frame': d['new_first_frame'],
                        'gap_frames': d['gap_frames'], 'camera_compensated_distance_px': d['camera_compensated_distance_px'],
                        'height_ratio': round((nb[3] - nb[1]) / max(1.0, lb[3] - lb[1]), 3), 'lost_last_bbox': lb, 'new_first_bbox': nb,
                        'torso_rgb_distance': None})   # 상체색 거리는 브라우저 측정 후 채운다(analysis/board_export.py --pending-colors)
        for fi in range(d['new_first_frame'], d['new_first_frame'] + PENDING_SHOW):
            r = by_index.get(fi)
            if r:
                for o in r['objs']:
                    if o['k'] == 'p' and o['id'] == d['new_track']:
                        o['pend'] = d['lost_track']
    smooth_tracks(rows)
    for r in rows:
        for o in r['objs']:
            o.pop('size', None)
    return rows, pending


def in_view(ref, view):
    return view is not None and view[0] <= ref[0] <= view[2] and view[1] <= ref[1] <= view[3]


def finish_segment(rows):
    """맞춤(관측 점 + 화면 시야 꼭짓점 포함) 후 작전판 좌표 프레임 목록.
    v / vp: 화면 시야 사각형과 그 다각형(경기장 사다리꼴 아님). 시야를 모르면 null.
    보간·추정 점에는 vis='in'(시야 안 = 가림 추정) / 'out'(시야 밖 = 화면 밖 추정)을 붙인다."""
    pts = [o['ref'] for r in rows for o in r['objs'] if o['src'] == 'det']
    pts += [p for r in rows if r['view'] for p in ((r['view'][0], r['view'][1]), (r['view'][2], r['view'][3]))]
    F = fit(pts)
    frames = []
    for r in rows:
        v = None; vp = None
        if r['view']:
            v0, v1 = to_board((r['view'][0], r['view'][1]), F), to_board((r['view'][2], r['view'][3]), F)
            v = [v0[0], v0[1], v1[0], v1[1]]
            vp = [[v0[0], v0[1]], [v1[0], v0[1]], [v1[0], v1[1]], [v0[0], v1[1]]]
        objs = []
        for o in r['objs']:
            x, y = to_board(o['ref'], F)
            extra = {} if o['src'] == 'det' else {'vis': 'in' if in_view(o['ref'], r['view']) else 'out'}
            if 'sref' in o:
                extra['sx'], extra['sy'] = to_board(o['sref'], F)
            objs.append({**{k: val for k, val in o.items() if k not in ('ref', 'sref', 'bh', 'sc')}, **extra, 'x': x, 'y': y})
        frames.append({'i': r['f']['index'], 'pts': r['f']['ptsTicks'], 'v': v, 'vp': vp, 'o': objs})
    return F, frames


def load_chunks(folder):
    """일괄 처리 청크(DONE 표시된 것만)를 프레임 순서로 합친다."""
    frames = []
    for d in sorted(Path(folder).glob('chunk_*')):
        if (d / 'DONE').exists():
            frames += json.loads((d / 'detections.json').read_text(encoding='utf-8'))['frames']
    return sorted(frames, key=lambda f: f['index'])


def export_full(quarter, persons_dir, ball_dir, out, file_frames=1500, protected=((7500, 7750), (15000, 15250))):
    """쿼터 전체(청크 결과) → 1분 단위 파일들. 좌표 구간은 컷·연속 측정 끊김에서 나뉘고, 파일에 걸치면 같은 기준을 공유한다."""
    frames = load_chunks(persons_dir)
    motions = {f['index']: {**f['motion'], 'histL1': f['motion'].get('histL1', 0)} for f in frames if f.get('motion')}
    balls = {}
    ball_step = None
    if ball_dir and Path(ball_dir).exists():
        for f in load_chunks(ball_dir):
            ball_step = 5
            sel = f['modes']['sq420']['ball_selected']
            balls[f['index']] = f['modes']['sq420']['candidates'][sel] if sel is not None else None
    segs_out = []
    for seg_no, (seg_frames, ended_by) in enumerate(segments(frames, motions)):
        rows, pending = build_segment(seg_frames, motions, balls.get)
        jit = {'step_raw': jitter(rows, 'ref'), 'step_smoothed': jitter(rows, 'sref'), 'accel_raw': jitter2(rows, 'ref'), 'accel_smoothed': jitter2(rows, 'sref')}
        parts = [rows[k:k + REFIT_FRAMES] for k in range(0, len(rows), REFIT_FRAMES)]
        for pno, part_rows in enumerate(parts):
            F, out_frames = finish_segment(part_rows)
            for fr in out_frames:
                if fr['i'] in balls:
                    fr['bs'] = 1
            a, b = out_frames[0]['i'], out_frames[-1]['i']
            segs_out.append({'seg_id': len(segs_out), 'coord_seg': seg_no, 'start_frame': a, 'end_frame': b,
                             'reference_frame': seg_frames[0]['index'], 'coord_start_frame': seg_frames[0]['index'],
                             'started_by': ('start' if not segs_out else segs_out[-1]['ended_by']) if pno == 0 else 'refit',
                             'ended_by': ended_by if pno == len(parts) - 1 else 'refit', 'fit': F,
                             'pending_links': [p for p in pending if a <= p['new_first_frame'] <= b], 'ref_v': out_frames[0]['v'],
                             'jitter_px_median': jit, 'frames': out_frames})
    out = Path(out); out.mkdir(parents=True, exist_ok=True)
    files = []
    if not frames:
        return files, segs_out
    lo, hi = frames[0]['index'], frames[-1]['index']
    for fs in range(lo - lo % file_frames, hi + 1, file_frames):
        fe = fs + file_frames - 1
        part = []
        for sg in segs_out:
            sl = [fr for fr in sg['frames'] if fs <= fr['i'] <= fe]
            if sl:
                part.append({**{k: v for k, v in sg.items() if k != 'frames'}, 'slice_start': sl[0]['i'], 'slice_end': sl[-1]['i'], 'frames': sl})
        if not part:
            continue
        name = f'auto-q{quarter}-full-{fs:06d}.json'
        doc = {**DOC_COMMON, 'quarter': quarter, 'clip': f'q{quarter}_full', 'ball_step': ball_step, 'b2t_available': False,
               'data_label': f'{DATA_VERSION} · {quarter}Q 전체 일괄 처리 · {time.strftime("%Y-%m-%d")}',
               'ball': f'B2 selection (score>=0.3) on sampled frames every {ball_step} frames' if ball_step else 'not processed', 'segments': part}
        (out / name).write_text(json.dumps(doc, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
        files.append({'quarter': quarter, 'file': name, 'start_frame': part[0]['slice_start'], 'end_frame': part[-1]['slice_end'],
                      'segments': len(part), 'bytes': (out / name).stat().st_size, 'kind': 'full'})
    return files, segs_out


def main_full(cfg_path, out_dir):
    """전체 처리한 쿼터는 1분 파일로, 나머지 쿼터는 기존 10초 창 데이터를 유지해 index를 만든다."""
    cfg = json.loads(Path(cfg_path).read_text(encoding='utf-8'))
    out = Path(out_dir); out.mkdir(parents=True, exist_ok=True)
    full_q = {f['quarter'] for f in cfg.get('full', [])}
    clips, resets, protected = [], {}, {}
    for f in cfg.get('full', []):
        files, segs = export_full(f['quarter'], ROOT / f['persons'], ROOT / f['ball'] if f.get('ball') else None, out)
        clips += files
        resets[str(f['quarter'])] = [{'frame': s['start_frame'], 'started_by': s['started_by']} for s in segs if s['started_by'] not in ('start', 'refit')]
        print(f"q{f['quarter']} board refits (30s): {sum(1 for s in segs if s['started_by'] == 'refit')}")
        protected[str(f['quarter'])] = [[7500, 7749], [15000, 15249]]
        print(f"q{f['quarter']} full: files {len(files)}, segments {len(segs)}, bytes {sum(x['bytes'] for x in files)}")
    for c in cfg.get('windows', []):
        if c['quarter'] in full_q:
            continue
        doc = export_clip(ROOT / c['detections'], ROOT / c['motion'], c['quarter'], c['name'])
        name = f"auto-{c['name']}.json"
        (out / name).write_text(json.dumps(doc, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
        clips.append({'quarter': c['quarter'], 'file': name, 'start_frame': doc['segments'][0]['start_frame'], 'end_frame': doc['segments'][-1]['end_frame'],
                      'segments': len(doc['segments']), 'bytes': (out / name).stat().st_size, 'kind': 'window'})
    keep = {c['file'] for c in clips} | {'index.json'}
    for old in out.glob('auto-*.json'):
        if old.name not in keep:
            old.unlink()      # app/auto 안의 이전 내보내기 결과만 정리(이 스크립트가 만든 이름 규칙)
    (out / 'index.json').write_text(json.dumps({'schema': 'lollolfc-auto-board-index/2', 'clips': clips, 'resets': resets,
                                                'protected': protected, 'protected_note': '평가 보호 구간(validation/holdout): 처리하지 않음'},
                                               ensure_ascii=False, indent=1), encoding='utf-8')


def main(cfg_path, out_dir):
    cfg = json.loads(Path(cfg_path).read_text(encoding='utf-8'))
    out = Path(out_dir); out.mkdir(parents=True, exist_ok=True)
    index = []
    for c in cfg['clips']:
        doc = export_clip(ROOT / c['detections'], ROOT / c['motion'], c['quarter'], c['name'])
        name = f"auto-{c['name']}.json"
        (out / name).write_text(json.dumps(doc, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
        segs = doc['segments']
        index.append({'quarter': c['quarter'], 'file': name, 'start_frame': segs[0]['start_frame'], 'end_frame': segs[-1]['end_frame'],
                      'segments': len(segs)})
        print(name, 'segments', len(segs), 'frames', sum(len(s['frames']) for s in segs), 'bytes', (out / name).stat().st_size)
    (out / 'index.json').write_text(json.dumps({'schema': 'lollolfc-auto-board-index/1', 'clips': index}, ensure_ascii=False, indent=1), encoding='utf-8')


if __name__ == '__main__':
    if len(sys.argv) > 3 and sys.argv[3] == '--full':
        main_full(sys.argv[1], sys.argv[2])
    else:
        main(sys.argv[1], sys.argv[2])
