"""평가 보호 구간 독립 평가용 predictions 내보내기(작업 qitem-20261116134804-45842e032a443b23).

같은 검출 결과(사람 full + 공 sq420, 25fps 전 프레임, 프레임별 카메라 움직임)에서
기본 경로와 선택 옵션을 각각 별도 predictions 파일로 낸다. 규칙·매개변수는 작전판 내보내기(board_export)와
실험 4·5에서 이미 정한 값을 그대로 쓴다. 이 구간을 보고 조정하지 않는다(정답은 reviewer만 가진다).

- default   : 사람 = 모든 person 후보 + 기본 추적(IoU, max_lost 10) local_track_id, 공 = B2
- b2t       : default와 같고 공만 B2t(ball_temporal.select, 판정 전 선택 옵션)
- ext_track : default와 같고 local_track_id만 확장 연결(iou+dist, max_lost 25, 판정 전 선택 옵션)
- smoothed  : default + 사람 박스 하단 중앙(근사)의 표시 평활 값(같은 기본 트랙 연속 관측의 대칭 3/5프레임 중앙값,
              카메라 보정 좌표에서 계산 후 그 프레임 화면 px로 되돌림). 원 값은 그대로 둔다.
사용: python3 analysis/eval_export.py <detect 폴더> <출력 폴더>
"""
from __future__ import annotations

import hashlib
import json
import sys
import time
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from analysis import predictions as P  # noqa: E402
from analysis import detect_export as X  # noqa: E402
from analysis import ball_temporal as BT  # noqa: E402
from analysis import board_export as BE  # noqa: E402
from analysis.track import Tracker, FRAME_CENTER  # noqa: E402

BASE_TRACKER = dict(high=0.5, low=0.1, new=0.5, match_iou=0.3, low_iou=0.5, max_lost=10, assoc='iou')
TRACKER_VERSION = {
    'default': 'baseline IoU tracker (high 0.5, low 0.1, new 0.5, match_iou 0.3, low_iou 0.5, max_lost 10), camera-motion compensated, reset at cuts',
    'ext_track': 'extended iou+dist tracker (experiment 5, max_lost 25) - optional, before human judgment, not default; reset at cuts',
}
SMOOTH_NOTE = ('display smoothing of the bbox bottom-center approximation (not a footpoint): centered median over 3 or 5 contiguous frames '
               'of the same baseline track, computed in camera-compensated coordinates and mapped back to this frame; raw value kept in '
               'bbox_bottom_center_px_approx')


def to_px(cam_state, p):
    """기준 좌표 → 그 프레임 화면 px. p_t = c + S*(p_ref - c) + T."""
    S, T = cam_state
    cx, cy = FRAME_CENTER
    return [cx + S * (p[0] - cx) + T[0], cy + S * (p[1] - cy) + T[1]]


def track_and_smooth(frames, motions):
    """구간(컷·끊김)마다 기본·확장 추적과 평활을 계산한다. 반환: {(frame, cand_idx): {'id','id2','smooth_px'}}."""
    info = {}
    for seg_frames, _ in BE.segments(frames, motions):
        cam = BE.CameraFrame(); tr = Tracker('person', **BASE_TRACKER); tr2 = Tracker('person', **BE.EXT_TRACKER)
        rows = []
        for k, f in enumerate(seg_frames):
            if k:
                cam.advance(motions[f['index']])
            idx = [i for i, c in enumerate(f['modes']['full']['candidates']) if c['raw_class'] == 'person']
            p1 = [dict(f['modes']['full']['candidates'][i]) for i in idx]
            p2 = [dict(c) for c in p1]
            m = motions.get(f['index']) if k else None
            tr.step(f['index'], p1, m); tr2.step(f['index'], p2, m)
            objs = []
            for i, c1, c2 in zip(idx, p1, p2):
                b = c1['bbox_px']
                o = {'k': 'p', 'src': 'det', 'id': c1.get('track_id'), 'id2': c2.get('track_id'), 'cand': i,
                     'ref': cam.to_ref(((b[0] + b[2]) / 2, b[3]))}
                objs.append(o)
            rows.append({'f': f, 'objs': objs, 'cam': (cam.S, cam.T)})
        BE.smooth_tracks(rows)
        for r in rows:
            for o in r['objs']:
                info[(r['f']['index'], o['cand'])] = {'id': o['id'], 'id2': o['id2'],
                                                      'smooth_px': to_px(r['cam'], o['sref']) if 'sref' in o else None}
    return info


def frame_objects(f, variant, info, sel):
    objs = []
    for i, c in enumerate(f['modes']['full']['candidates']):
        if c['raw_class'] != 'person':
            continue
        o = X.to_object(c, False, bottom_center_approx=True)
        t = info[(f['index'], i)]
        tid = t['id2'] if variant == 'ext_track' else t['id']
        o['local_track_id'] = f'p{tid}' if tid is not None else None
        if variant == 'smoothed':
            o['bbox_bottom_center_px_approx_smoothed'] = t['smooth_px']
            o['smoothing_note'] = SMOOTH_NOTE if t['smooth_px'] is not None else 'not smoothed (track endpoint, gap or untracked)'
        objs.append(o)
    base_sel = f['modes']['sq420']['ball_selected']
    s = sel[f['index']]
    for i, c in enumerate(f['modes']['sq420']['candidates']):
        if c['raw_class'] != 'sports_ball':
            continue
        if variant == 'b2t':
            chosen = s['candidate_index'] == i
            o = X.to_object(c, chosen)
            o['selection_source'] = s['source'] if chosen else None
            o['selection_status'] = 'auto-unverified' if chosen else None
        else:
            o = X.to_object(c, i == base_sel)
            o['selection_source'] = 'B2_score' if i == base_sel else None
        o['original_score'] = c['score']
        objs.append(o)
    if variant == 'b2t' and s['source'] == 'track_interpolated':
        objs.append({'class': 'ball', 'observed': False, 'confidence': None, 'bbox_px': None, 'footpoint_px': None, 'center_px': None,
                     'support_state': None, 'field_xy': None, 'field_unit': None, 'calibration_id': None, 'estimate_field_xy': None,
                     'local_track_id': None, 'team': None, 'estimate_center_px': s['estimate_center_px'],
                     'selection_source': 'track_interpolated', 'ball_selected': True, 'selection_status': 'estimate-not-observed',
                     'candidate_stage': 'B2t-estimate'})
    return objs


def main(det_folder, out_folder, task='qitem-20261116134804-45842e032a443b23'):
    det_folder, out = Path(det_folder), Path(out_folder)
    out.mkdir(parents=True, exist_ok=True)
    d = json.loads((det_folder / 'detections.json').read_text(encoding='utf-8'))
    load = json.loads((det_folder / 'run-meta.json').read_text(encoding='utf-8'))['load']
    frames = sorted(d['frames'], key=lambda f: f['index'])
    motions = {f['index']: {**f['motion'], 'histL1': f['motion'].get('histL1', 0)} for f in frames if f.get('motion')}
    sel = BT.select([{'index': f['index'], 'candidates': f['modes']['sq420']['candidates'], 'ball_selected': f['modes']['sq420']['ball_selected']}
                     for f in frames], motions)
    info = track_and_smooth(frames, motions)
    runtime = X.runtime_from_load(load, 'Chrome headless (Windows), analysis_probe detect --allow-validation 1')
    stamp = time.strftime('%Y-%m-%dT%H:%M:%S%z')
    src_sha = hashlib.sha256((det_folder / 'detections.json').read_bytes()).hexdigest()
    report = {'task': task, 'created': stamp, 'video': d['cfg']['video'], 'quarter': d['cfg']['quarter'],
              'frames': [frames[0]['index'], frames[-1]['index']], 'frame_count': len(frames), 'detections_sha256': src_sha,
              'runtime': runtime, 'data_version': BE.DATA_VERSION, 'tuning_on_this_interval': 'none (rules and parameters fixed before this run)',
              'segments': [(s[0]['index'], s[-1]['index'], why) for s, why in BE.segments(frames, motions)],
              'b2t_sources': dict(Counter(v['source'] for v in sel.values())), 'files': {}}
    for variant in ('default', 'b2t', 'ext_track', 'smoothed'):
        pf = [{'decoded_pts_ticks': f['ptsTicks'], 'frame_index': f['ptsTicks'] // 512, 'objects': frame_objects(f, variant, info, sel)} for f in frames]
        doc = X.run_doc('video/' + d['cfg']['video'], d['cfg']['quarter'], 'full+sq420ball', pf, False, 'video decode (Chrome, rVFC PTS), every frame', runtime)
        doc['tracker_version'] = TRACKER_VERSION['ext_track' if variant == 'ext_track' else 'default']
        doc['ball_selection_rule'] = BT.RULE if variant == 'b2t' else 'B2: highest-score sports_ball candidate with score >= 0.3 on sq420 input'
        doc['variant'] = variant
        doc['variant_status'] = 'default path' if variant == 'default' else 'optional, before human judgment, not default'
        doc['data_version'] = BE.DATA_VERSION
        doc['created'] = stamp
        doc['source_detections_sha256'] = src_sha
        doc['person_point_note'] = X.BOTTOM_CENTER_NOTE
        name = f"predictions_q{d['cfg']['quarter']}_300_310_{variant}.json"
        (out / name).write_text(json.dumps(doc, ensure_ascii=False), encoding='utf-8')
        errs = P.validate(doc)
        report['files'][name] = {'validate': errs or 'OK', 'sha256': hashlib.sha256((out / name).read_bytes()).hexdigest(),
                                 'objects': sum(len(fr['objects']) for fr in pf),
                                 'selected_balls': sum(1 for fr in pf for o in fr['objects'] if o['class'] == 'ball' and o.get('ball_selected')),
                                 'track_ids': len({o['local_track_id'] for fr in pf for o in fr['objects'] if o['class'] == 'person' and o['local_track_id']})}
    (out / 'eval-export-summary.json').write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps({k: v for k, v in report.items() if k != 'segments'}, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main(*sys.argv[1:4])
