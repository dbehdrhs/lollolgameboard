"""검출 실험 결과(detections.json) → predictions 형식 파일 + 정답 없이 낼 수 있는 요약 통계.

역할(R1)은 지정하지 않는다: 사람 후보는 class='person', role='unknown'. footpoint_px는 null(bbox 하단 대체 금지).
공은 center_px = 공 bbox 중심, support_state='uncertain', field_xy 없음. 공 선택(B2)은 auto-unverified 표시.
"""
from __future__ import annotations

import json
import statistics as st
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from analysis import predictions as P  # noqa: E402

MODEL = 'onnx-community/rfdetr_base-ONNX@7b18fa82ba7b1d6bc9446518cf2cc1d991097a3f model.onnx fp32'
WASM_BUILD = {'default': 'asyncify build files (bundle default)', 'jsep': 'jsep build files (explicit wasmPaths)'}


def runtime_from_load(load, user_agent=None):
    """실행 기록(run-meta.json의 load)에서 runtime 문자열을 만든다. 상수로 고정하지 않는다."""
    if not load or not load.get('ok'):
        raise ValueError('로드 실패 기록에서는 runtime을 만들 수 없다')
    ver = (load.get('ortVersion') or {}).get('web', '?')
    provider = load.get('provider', '?')
    build = WASM_BUILD.get(load.get('wasmFiles'), f"wasm files={load.get('wasmFiles')}")
    parts = [f'onnxruntime-web {ver}', f'executionProvider={provider}', build,
             f"crossOriginIsolated={load.get('crossOriginIsolated')}", f"wasmThreads={load.get('numThreads')}"]
    if user_agent:
        parts.append(user_agent)
    return ', '.join(parts)


BOTTOM_CENTER_NOTE = 'approximation, not footpoint: bbox bottom-center; footpoint_px stays null (no foot keypoint model approved)'


def to_object(c, selected, bottom_center_approx=False):
    base = {'observed': True, 'confidence': c['score'], 'bbox_px': c['bbox_px'], 'footpoint_px': None, 'field_xy': None,
            'field_unit': None, 'calibration_id': None, 'estimate_field_xy': None, 'local_track_id': None, 'team': None,
            'raw_class': c['raw_class'], 'input_region': c['region'], 'in_ignore_region': c['in_ignore_region'],
            'candidate_stage': 'D1-model-candidate'}
    if c['raw_class'] == 'person':
        o = {**base, 'class': 'person', 'center_px': None, 'support_state': None, 'role': 'unknown', 'role_source': 'none'}
        if bottom_center_approx:
            b = c['bbox_px']
            o['bbox_bottom_center_px_approx'] = [(b[0] + b[2]) / 2, b[3]]
            o['bbox_bottom_center_note'] = BOTTOM_CENTER_NOTE
        return o
    b = c['bbox_px']
    return {**base, 'class': 'ball', 'center_px': [(b[0] + b[2]) / 2, (b[1] + b[3]) / 2], 'support_state': 'uncertain',
            'ball_selected': selected, 'selection_status': 'auto-unverified' if selected else None}


def run_doc(video_path, quarter, mode, frames, normalize, source, runtime):
    return {'schema_version': P.SCHEMA_VERSION, 'video_path': video_path, 'quarter': quarter, 'width': 1280, 'height': 720,
            'time_base': '1/12800', 'frame_ticks': 512, 'model_version': MODEL, 'runtime': runtime,
            'preprocess_version': f'resize 560x560 stretch (canvas bilinear), rescale 1/255, imagenet_normalize={normalize}, input={mode}, nms 0.5 classwise, score floor 0.05',
            'calibration_version': 'none', 'tracker_version': 'none', 'frame_source': source, 'frames': frames}


BALL_MODES = ('sq560', 'sq420')


def combine(fmodes):
    """사람은 full, 공은 고해상도 타일 모드에서 가져온 조합 결과를 추가한다(검출값은 그대로 복사)."""
    out = dict(fmodes)
    if 'full' not in fmodes:
        return out
    for bm in BALL_MODES:
        if bm not in fmodes:
            continue
        persons = [c for c in fmodes['full']['candidates'] if c['raw_class'] == 'person']
        balls = [c for c in fmodes[bm]['candidates'] if c['raw_class'] == 'sports_ball']
        sel = fmodes[bm]['ball_selected']
        sel_obj = fmodes[bm]['candidates'][sel] if sel is not None else None
        cands = persons + balls
        t = {k: fmodes['full']['t'][k] + fmodes[bm]['t'][k] for k in fmodes['full']['t']}
        out[f'full+{bm}ball'] = {'candidates': cands, 'ball_selected': cands.index(sel_obj) if sel_obj is not None else None, 't': t}
    return out


def frame_doc(pts, mres, bottom_center_approx=False):
    return {'decoded_pts_ticks': pts, 'frame_index': pts // 512 if pts % 512 == 0 else None,
            'objects': [to_object(c, i == mres['ball_selected'], bottom_center_approx) for i, c in enumerate(mres['candidates'])]}


def q(values, p):
    s = sorted(values)
    return s[max(0, -(-int(p * len(s) * 1000) // 1000) - 1)] if s else None


def summarize(frames_modes):
    out = {}
    for mode, items in frames_modes.items():
        persons = [c for r in items for c in r['candidates'] if c['raw_class'] == 'person']
        balls = [c for r in items for c in r['candidates'] if c['raw_class'] == 'sports_ball']
        n = len(items)
        def per_frame(pred):
            return [sum(1 for c in r['candidates'] if pred(c)) for r in items]
        buckets = {}
        for c in persons:
            if c['score'] >= .5:
                h = c['bbox_px'][3] - c['bbox_px'][1]
                k = '<40' if h < 40 else '40-120' if h <= 120 else '>120'
                buckets[k] = buckets.get(k, 0) + 1
        pf5 = per_frame(lambda c: c['raw_class'] == 'person' and c['score'] >= .5)
        out[mode] = {
            'frames': n,
            'person_candidates_per_frame_score>=0.5': {'median': st.median(pf5) if pf5 else None, 'min': min(pf5, default=None), 'max': max(pf5, default=None)},
            'person_candidates_per_frame_score>=0.3_median': st.median(per_frame(lambda c: c['raw_class'] == 'person' and c['score'] >= .3)) if n else None,
            'person_score>=0.5_by_bbox_height_px': buckets,
            'person_score_quantiles(all>=0.05)': {k: q([c['score'] for c in persons], v) for k, v in (('p50', .5), ('p90', .9), ('max', 1.0))},
            'ball_candidates_total': {'>=0.05': len(balls), '>=0.1': sum(c['score'] >= .1 for c in balls), '>=0.3': sum(c['score'] >= .3 for c in balls), '>=0.5': sum(c['score'] >= .5 for c in balls)},
            'frames_with_ball_candidate>=0.3': sum(1 for r in items if any(c['raw_class'] == 'sports_ball' and c['score'] >= .3 for c in r['candidates'])),
            'frames_with_ball_selected': sum(1 for r in items if r['ball_selected'] is not None),
            'ball_max_score': max((c['score'] for c in balls), default=None),
            'candidates_in_ignore_regions': sum(1 for r in items for c in r['candidates'] if c['in_ignore_region']),
            'timing_ms_median': {k: st.median([r['t'][k] for r in items]) for k in ('pre', 'infer', 'post')} if n else None,
            'timing_ms_p95_infer': q([r['t']['infer'] for r in items], .95),
        }
    return out


def main(folder, bottom_center_approx=False):
    folder = Path(folder)
    d = json.loads((folder / 'detections.json').read_text(encoding='utf-8'))
    normalize = d.get('normalizeUsed')
    meta_path = folder / 'run-meta.json'
    load = json.loads(meta_path.read_text(encoding='utf-8'))['load'] if meta_path.exists() else d['load']
    runtime = runtime_from_load(load, 'Chrome headless (Windows), analysis_probe detect')
    for f in d['frames'] + d.get('reviewerFrames', []):
        f['modes'] = combine(f['modes'])
    modes = list(d['frames'][0]['modes']) if d['frames'] else ['full', 'tile2x2']
    video_path = 'video/' + d['cfg']['video']
    report = {'validation': {}, 'video': {}, 'reviewer_tuning': {}}
    report['runtime'] = None
    first = d.get('firstFrame') or {}
    excluded = []
    for f in d['frames']:
        if f['ptsTicks'] is None:
            # 워밍업에서 같은 index로 이미 이동·PTS 검증한 프레임은 재 seek 시 콜백이 오지 않는다(화면 내용 동일).
            if f['index'] == first.get('requestedIndex') and first.get('aligned'):
                f['ptsTicks'], f['pts_source'] = first['ptsTicks'], 'warmup verification of same frame (re-seek gave no callback)'
            else:
                excluded.append(f['index'])
    report['video_frames_excluded_no_pts'] = excluded
    d['frames'] = [f for f in d['frames'] if f['ptsTicks'] is not None]
    for mode in modes:
        frames = [frame_doc(f['ptsTicks'], f['modes'][mode], bottom_center_approx) for f in d['frames']]
        doc = run_doc(video_path, d['cfg']['quarter'], mode, frames, normalize, 'video decode (Chrome, rVFC PTS)', runtime)
        errs = P.validate(doc)
        name = f'predictions_video_q{d["cfg"]["quarter"]}_{mode}.json'
        (folder / name).write_text(json.dumps(doc, ensure_ascii=False), encoding='utf-8')
        report['validation'][name] = errs or 'OK'
    report['video'] = summarize({m: [f['modes'][m] for f in d['frames']] for m in modes})
    report['video_decode_ms_median'] = st.median([f['decodeMs'] for f in d['frames']]) if d['frames'] else None
    report['video_pts_aligned'] = f"{sum(f['aligned'] for f in d['frames'])}/{len(d['frames'])}"
    rf = d.get('reviewerFrames', [])
    if rf:
        report['reviewer_sha256_ok'] = f"{sum(r['sha256_ok'] for r in rf)}/{len(rf)}"
        for qn in sorted({r['quarter'] for r in rf}):
            items = [r for r in rf if r['quarter'] == qn]
            for mode in modes:
                frames = [frame_doc(r['pts_ticks'], r['modes'][mode], bottom_center_approx) for r in sorted(items, key=lambda r: r['pts_ticks'])]
                doc = run_doc(items[0]['video_path'], qn, mode, frames, normalize, 'qa/vision-accuracy/frames tuning PNG (reviewer extraction)', runtime)
                name = f'predictions_reviewer_tuning_q{qn}_{mode}.json'
                (folder / name).write_text(json.dumps(doc, ensure_ascii=False), encoding='utf-8')
                report['validation'][name] = P.validate(doc) or 'OK'
        report['reviewer_tuning'] = summarize({m: [r['modes'][m] for r in rf] for m in modes})
    report['runtime'] = runtime
    report['predictions_files'] = len(report['validation'])
    (folder / 'summary.json').write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    # --bottom-center-approx: 사람 객체에 bbox 하단 중앙 근사 필드 추가(기본 끔). 발 접점이 아니다.
    main(sys.argv[1], '--bottom-center-approx' in sys.argv[2:])
