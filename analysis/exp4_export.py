"""실험 4 내보내기: 같은 검출 입력에서 기준 경로(full+sq420ball, B2)와 변형(B2t)을 별도 predictions로 낸다."""
from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from analysis import predictions as P  # noqa: E402
from analysis import detect_export as X  # noqa: E402
from analysis import ball_temporal as BT  # noqa: E402
from analysis.track import load_motions  # noqa: E402


def frame_objects(f, variant, sel):
    objs = [X.to_object(c, False) for c in f['modes']['full']['candidates'] if c['raw_class'] == 'person']
    balls = f['modes']['sq420']['candidates']
    base_sel = f['modes']['sq420']['ball_selected']
    for i, c in enumerate(balls):
        if c['raw_class'] != 'sports_ball':
            continue
        if variant == 'B2':
            o = X.to_object(c, i == base_sel)
            o['selection_source'] = 'B2_score' if i == base_sel else None
        else:
            chosen = sel['candidate_index'] == i
            o = X.to_object(c, chosen)
            o['selection_source'] = sel['source'] if chosen else None     # B2_score | track_lowscore_candidate
            o['selection_status'] = 'auto-unverified' if chosen else None
            o['original_score'] = c['score']                                # confidence와 같은 원래 모델 점수(재보정 없음)
        objs.append(o)
    if variant == 'B2t' and sel['source'] == 'track_interpolated':
        objs.append({'class': 'ball', 'observed': False, 'confidence': None, 'bbox_px': None, 'footpoint_px': None, 'center_px': None,
                     'support_state': None, 'field_xy': None, 'field_unit': None, 'calibration_id': None, 'estimate_field_xy': None,
                     'local_track_id': None, 'team': None, 'estimate_center_px': sel['estimate_center_px'],
                     'selection_source': 'track_interpolated', 'ball_selected': True, 'selection_status': 'estimate-not-observed',
                     'candidate_stage': 'B2t-estimate'})
    return objs


def clip(det_folder, motion_path):
    d = json.loads((Path(det_folder) / 'detections.json').read_text(encoding='utf-8'))
    load = json.loads((Path(det_folder) / 'run-meta.json').read_text(encoding='utf-8'))['load']
    frames = sorted(d['frames'], key=lambda f: f['index'])
    motions = load_motions(motion_path)
    sel = BT.select([{'index': f['index'], 'candidates': f['modes']['sq420']['candidates'], 'ball_selected': f['modes']['sq420']['ball_selected']} for f in frames], motions)
    return d, load, frames, sel


def selection_trace(frames, sels):
    """프레임별 B2t 선택 기록(중단 사유 재현용)."""
    rows = []
    for f in frames:
        s = sels[f['index']]
        ci = s.get('candidate_index')
        cand = f['modes']['sq420']['candidates'][ci] if ci is not None else None
        rows.append({'frame_index': f['index'], 'pts_ticks': f['ptsTicks'],
                     'b2_base_selected_index': f['modes']['sq420']['ball_selected'], 'source': s['source'],
                     'observed': None if s['source'] == 'unobserved' else s['source'] != 'track_interpolated',
                     'candidate_index': ci, 'original_score': cand['score'] if cand else None,
                     'candidate_bbox_px': cand['bbox_px'] if cand else None, 'estimate_center_px': s.get('estimate_center_px'),
                     'search_stop_before': s.get('search_stop_before'), 'search_stop_after': s.get('search_stop_after'),
                     'search_range': s.get('search_range'), 'pred': s.get('pred'), 'gap': s.get('gap'), 'gate_px': s.get('gate_px'),
                     'anchor_conflict': s.get('anchor_conflict'), 'anchor_distance_px': s.get('anchor_distance_px'), 'anchor_allow_px': s.get('anchor_allow_px')})
    return rows


def doc_for(video_path, quarter, frames, sels, variant, runtime, source):
    pf = [{'decoded_pts_ticks': f['ptsTicks'], 'frame_index': f['ptsTicks'] // 512, 'objects': frame_objects(f, variant, sels[f['index']])} for f in frames]
    doc = X.run_doc(video_path, quarter, f'full+sq420ball+{variant}', pf, False, source, runtime)
    if variant == 'B2t':
        doc['ball_selection_rule'] = BT.RULE
    return doc


def main(out_folder, exp2_folder, q1clip_motion, windows):
    out = Path(out_folder); out.mkdir(parents=True, exist_ok=True)
    report = {'files': {}, 'source_counts': {}, 'tuning_pts': {}}
    clips = {'q1_40_50': clip(exp2_folder, q1clip_motion)}
    for q, (folder, motion) in windows.items():
        clips[f'q{q}_29_39'] = clip(folder, motion)
    report['selection_traces'] = {}
    for name, (d, load, frames, sel) in clips.items():
        report['source_counts'][name] = dict(Counter(s['source'] for s in sel.values()))
        tn = f'selection-trace_{name}.json'
        (out / tn).write_text(json.dumps({'clip': name, 'video': d['cfg']['video'], 'rule': BT.RULE, 'rows': selection_trace(frames, sel)}, ensure_ascii=False), encoding='utf-8')
        report['selection_traces'][name] = tn
        report.setdefault('stop_reasons', {})[name] = dict(Counter(f"{s.get('search_stop_before')}|{s.get('search_stop_after')}" for s in sel.values() if s['source'] != 'B2_score'))
    runtime = X.runtime_from_load(clips['q1_40_50'][1], 'Chrome headless (Windows), analysis_probe detect')
    # 영상 클립(1Q 40–50초)
    d, load, frames, sel = clips['q1_40_50']
    for v in ('B2', 'B2t'):
        doc = doc_for('video/' + d['cfg']['video'], 1, frames, sel, v, runtime, 'video decode (Chrome, rVFC PTS)')
        n = f'predictions_video_q1_full+sq420ball+{v}.json'
        (out / n).write_text(json.dumps(doc, ensure_ascii=False), encoding='utf-8'); report['files'][n] = P.validate(doc) or 'OK'
    # tuning PTS(쿼터별): 30,32,34,36,38초는 29–39초 창에서, 1Q 40–49초는 1Q 클립에서 같은 PTS 프레임
    man = json.loads(Path('qa/vision-accuracy/manifest.json').read_text(encoding='utf-8-sig'))
    tuning = [s for s in man['samples'] + man.get('phase0b_samples_extension', []) if s.get('split') == 'tuning']
    for q in (1, 2, 3, 4):
        picked, sels = [], {}
        for smp in sorted([s for s in tuning if s['quarter'] == q], key=lambda s: s['decoded_pts_s']):
            pts = round(smp['decoded_pts_s'] * 12800)
            for cname in (f'q{q}_29_39', 'q1_40_50' if q == 1 else None):
                if not cname or cname not in clips:
                    continue
                d2, _, fr2, sel2 = clips[cname]
                f = next((x for x in fr2 if x['ptsTicks'] == pts), None)
                if f:
                    picked.append(f); sels[f['index']] = sel2[f['index']]
                    report['tuning_pts'][smp['image_path'].split('/')[-1]] = {'clip': cname, 'frame': f['index'], 'B2t_source': sel2[f['index']]['source']}
                    break
        vp = clips[f'q{q}_29_39'][0]['cfg']['video']
        for v in ('B2', 'B2t'):
            doc = doc_for('video/' + vp, q, picked, sels, v, runtime, 'video decode at reviewer tuning PTS (same PTS as qa tuning PNG)')
            n = f'predictions_tuningpts_q{q}_full+sq420ball+{v}.json'
            (out / n).write_text(json.dumps(doc, ensure_ascii=False), encoding='utf-8'); report['files'][n] = P.validate(doc) or 'OK'
    report['predictions_files'] = len(report['files'])
    report['rule'] = BT.RULE
    report['runtime'] = runtime
    (out / 'exp4-summary.json').write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    cfg = json.loads(Path(sys.argv[1]).read_text(encoding='utf-8'))
    main(cfg['out'], cfg['exp2'], cfg['q1clip_motion'], {int(k): v for k, v in cfg['windows'].items()})
