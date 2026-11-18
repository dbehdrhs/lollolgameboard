"""사람 판정 항목 목록 생성 (A: 공 선택 정오, B: 추적 재연결, C: 공 기준점 표시 표본).

출력 두 종류:
- items-public-<묶음>.json: 판정 도구가 받는 것. 출처·점수·플래그·규칙 이름을 넣지 않는다(판정 편향 방지).
- items-meta-<묶음>.json: 같은 항목 ID의 출처 메타데이터. 서버는 이 파일을 제공하지 않는다.
항목 순서는 묶음 안에서 고정 시드로 섞는다. 정답 파일(qa/vision-accuracy/annotations)은 읽지 않는다.
"""
from __future__ import annotations

import hashlib
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from analysis.track import Tracker, load_motions  # noqa: E402
from analysis.exp5_tracks import CONFIGS  # noqa: E402

SEED = 20261116
FPS_TICKS = 512
BUNDLES = {
    'A': {'name': 'A-ball-selection', 'choices': ['ball', 'not_ball', 'cannot_tell'], 'ball_state': ['ground', 'air', 'unknown']},
    'B': {'name': 'B-reassociation', 'choices': ['same_person', 'different_person', 'cannot_tell']},
    'C': {'name': 'C-ball-check', 'choices': ['ball', 'not_ball', 'cannot_tell'], 'ball_state': ['ground', 'air', 'unknown']},
}
A_SAMPLES = ['q1-tuning-30', 'q1-tuning-32', 'q1-tuning-40', 'q1-tuning-42', 'q1-tuning-43', 'q1-tuning-44', 'q1-tuning-45',
             'q2-tuning-30', 'q2-tuning-32', 'q2-tuning-34', 'q2-tuning-36', 'q2-tuning-38', 'q3-tuning-30', 'q3-tuning-36',
             'q4-tuning-30', 'q4-tuning-32', 'q4-tuning-34', 'q4-tuning-38']
EXP4 = ROOT / 'analysis/work/exp4/20261115T194728/predictions'
EXP5 = ROOT / 'analysis/work/exp5/20261115T201055'
C_PER_FLAG = 10
CONTEXT = 6   # 재연결 앞뒤로 보여 줄 트랙 박스 프레임 수


def video_of(q):
    inv = json.loads((ROOT / 'docs/video-inventory.json').read_text(encoding='utf-8-sig'))
    return next('video/' + v['name'] for v in inv if f' {q}Q ' in v['name'])


def stable_id(prefix, *parts):
    h = hashlib.sha256(json.dumps(parts, sort_keys=True).encode()).hexdigest()[:10]
    return f'{prefix}-{h}'


def center(b):
    return [round((b[0] + b[2]) / 2, 2), round((b[1] + b[3]) / 2, 2)]


def build_a():
    summary = json.loads((EXP4 / 'exp4-summary.json').read_text(encoding='utf-8'))
    pub, meta, counts = [], {}, {'B2': 0, 'B2t': 0, 'merged_same_candidate': 0, 'samples_without_selection': []}
    for sid in A_SAMPLES:
        q = int(sid[1]); t = summary['tuning_pts'][sid + '.png']; pts = t['frame'] * FPS_TICKS
        sel = {}
        for v in ('B2', 'B2t'):
            d = json.loads((EXP4 / f'predictions_tuningpts_q{q}_full+sq420ball+{v}.json').read_text(encoding='utf-8'))
            f = next(x for x in d['frames'] if x['decoded_pts_ticks'] == pts)
            sel[v] = [o for o in f['objects'] if o['class'] == 'ball' and o.get('ball_selected') and o['bbox_px']]
            counts[v] += len(sel[v])
        merged = {}
        for v in ('B2', 'B2t'):
            for o in sel[v]:
                key = tuple(o['bbox_px'])
                if key in merged:
                    merged[key]['rules'].append(v); counts['merged_same_candidate'] += 1
                else:
                    merged[key] = {'obj': o, 'rules': [v]}
        if not merged:
            counts['samples_without_selection'].append(sid)
        for key, m in merged.items():
            o = m['obj']
            iid = stable_id('A', sid, key)
            pub.append({'id': iid, 'bundle': 'A', 'video_path': video_of(q), 'quarter': q, 'frame_index': t['frame'], 'pts_ticks': pts,
                        'sample_id': sid, 'sample_image': f'qa/vision-accuracy/frames/{sid}.png',
                        'target': {'kind': 'box', 'bbox_px': o['bbox_px'], 'center_px': center(o['bbox_px'])}})
            meta[iid] = {'rules': m['rules'], 'selection_source': o.get('selection_source'), 'score': o['confidence'],
                         'source_files': [f'predictions_tuningpts_q{q}_full+sq420ball+{v}.json' for v in m['rules']], 'clip': t['clip']}
    return pub, meta, counts


def track_history(clip_cfg, track_id):
    d = json.loads((ROOT / clip_cfg[0] / 'detections.json').read_text(encoding='utf-8'))
    motions = load_motions(ROOT / clip_cfg[1])
    tr = Tracker('person', **CONFIGS['iou+dist'])
    for f in sorted(d['frames'], key=lambda f: f['index']):
        tr.step(f['index'], [dict(c) for c in f['modes']['full']['candidates'] if c['raw_class'] == 'person'], motions.get(f['index']))
    t = next(t for t in tr.close() if t['id'] == track_id)
    return dict(zip(t['frames'], (x['bbox_px'] for x in t['dets'])))


def build_b():
    cfg = json.loads((EXP5 / 'exp5-config.json').read_text(encoding='utf-8'))['clips']
    events = [e for e in json.loads((EXP5 / 'tracks/reassociations.json').read_text(encoding='utf-8')) if (e['torso_rgb_distance'] or 0) >= 60]
    pub, meta = [], {}
    cache = {}
    for e in events:
        key = (e['clip'], e['track'])
        if key not in cache:
            cache[key] = track_history(cfg[e['clip']], e['track'])
        hist = cache[key]
        before = {f: b for f, b in hist.items() if e['last_frame'] - CONTEXT <= f <= e['last_frame']}
        after = {f: b for f, b in hist.items() if e['frame'] <= f <= e['frame'] + CONTEXT}
        iid = stable_id('B', e['clip'], e['track'], e['last_frame'], e['frame'])
        pub.append({'id': iid, 'bundle': 'B', 'video_path': video_of(e['quarter']), 'quarter': e['quarter'],
                    'frame_index': e['frame'], 'pts_ticks': e['frame'] * FPS_TICKS,
                    'before': {'frame_index': e['last_frame'], 'pts_ticks': e['last_frame'] * FPS_TICKS, 'bbox_px': e['last_bbox']},
                    'after': {'frame_index': e['frame'], 'pts_ticks': e['frame'] * FPS_TICKS, 'bbox_px': e['new_bbox']},
                    'context_boxes': {'before': {str(k): v for k, v in sorted(before.items())}, 'after': {str(k): v for k, v in sorted(after.items())}}})
        meta[iid] = {k: e[k] for k in ('review_id', 'clip', 'track', 'lost_frames', 'iou', 'dist_over_height', 'height_ratio',
                                         'torso_rgb_before', 'torso_rgb_after', 'torso_rgb_distance')}
    return pub, meta


def build_c():
    flags_cfg = json.loads((EXP5 / 'ball/ball-flags-config.json').read_text(encoding='utf-8'))['clips']
    pool = {k: [] for k in ('near_person_feet', 'world_static_long', 'off_turf')}
    for clip, c in flags_cfg.items():
        flags = {(r['frame'], r['candidate_index']): r for r in json.loads((EXP5 / f'ball/flags_{clip}.json').read_text(encoding='utf-8'))}
        trace = json.loads((EXP4 / f'selection-trace_{clip}.json').read_text(encoding='utf-8'))['rows']
        dets = {f['index']: f for f in json.loads((ROOT / c['detections'] / 'detections.json').read_text(encoding='utf-8'))['frames']}
        q = int(clip[1])
        for r in trace:
            i = r['b2_base_selected_index']
            if i is None:
                continue
            fl = flags[(r['frame_index'], i)]
            cand = dets[r['frame_index']]['modes']['sq420']['candidates'][i]
            for k in pool:
                if fl[k]:
                    pool[k].append({'clip': clip, 'quarter': q, 'frame': r['frame_index'], 'pts': r['pts_ticks'], 'bbox': cand['bbox_px'],
                                    'score': cand['score'], 'flags': {x: fl[x] for x in pool}})
    rng = random.Random(SEED)
    picked, sample_log = {}, {}
    for k in sorted(pool):
        cands = sorted(pool[k], key=lambda x: (x['clip'], x['frame']))
        chosen = rng.sample(cands, min(C_PER_FLAG, len(cands)))
        sample_log[k] = {'pool_size': len(cands), 'sampled': len(chosen), 'seed': SEED}
        for x in chosen:
            picked.setdefault((x['clip'], x['frame'], tuple(x['bbox'])), {**x, 'sampled_for': []})['sampled_for'].append(k)
    pub, meta = [], {}
    for (clip, frame, bbox), x in sorted(picked.items()):
        iid = stable_id('C', clip, frame, bbox)
        pub.append({'id': iid, 'bundle': 'C', 'video_path': video_of(x['quarter']), 'quarter': x['quarter'], 'frame_index': frame,
                    'pts_ticks': x['pts'], 'target': {'kind': 'box', 'bbox_px': list(bbox), 'center_px': center(bbox)}})
        meta[iid] = {'clip': clip, 'score': x['score'], 'flags': x['flags'], 'sampled_for': x['sampled_for'], 'rule': 'B2 base selection'}
    return pub, meta, sample_log


def shuffle(items, bundle):
    rng = random.Random(f'{SEED}-{bundle}')
    items = sorted(items, key=lambda x: x['id'])
    rng.shuffle(items)
    return items


def main(out_dir):
    out = Path(out_dir); out.mkdir(parents=True, exist_ok=True)
    a, am, acounts = build_a()
    b, bm = build_b()
    c, cm, clog = build_c()
    report = {'seed': SEED, 'A': {'items': len(a), **acounts}, 'B': {'items': len(b)}, 'C': {'items': len(c), 'sampling': clog}}
    for key, items, meta in (('A', a, am), ('B', b, bm), ('C', c, cm)):
        items = shuffle(items, key)
        doc = {'schema': 'lollolfc-judge-items/1', 'bundle': key, 'bundle_name': BUNDLES[key]['name'], 'choices': BUNDLES[key]['choices'],
               'ball_state': BUNDLES[key].get('ball_state'), 'order_seed': f'{SEED}-{key}', 'items': items}
        (out / f'items-public-{key}.json').write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding='utf-8')
        (out / f'items-meta-{key}.json').write_text(json.dumps({'bundle': key, 'meta': meta}, ensure_ascii=False, indent=1), encoding='utf-8')
    (out / 'items-report.json').write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False, indent=1))
    return report


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else ROOT / 'analysis/judge/items')
