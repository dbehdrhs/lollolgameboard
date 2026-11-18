"""실험 3 사람 추적의 '끊김 후 근처 재시작' 사례 자료(판정 없음): 사례 표 + 프레임 시트 항목.
같은 입력·같은 매개변수로 추적을 다시 돌려(결정적) 실험 3과 같은 트랙 ID를 얻는다."""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from analysis.track import Tracker, load_motions, restart_proxy, move_box, center  # noqa: E402

W, H = 1280, 720
CROP_W, CROP_H = 240, 180


def edge_distance(b):
    return round(min(b[0], b[1], W - b[2], H - b[3]), 1)


def crop_around(p):
    x = min(max(0, p[0] - CROP_W / 2), W - CROP_W)
    y = min(max(0, p[1] - CROP_H / 2), H - CROP_H)
    return [round(x), round(y), CROP_W, CROP_H]


def main(det_folder, motion_path, out_folder, span=10):
    out = Path(out_folder); out.mkdir(parents=True, exist_ok=True)
    d = json.loads((Path(det_folder) / 'detections.json').read_text(encoding='utf-8'))
    motions = load_motions(motion_path)
    frames = sorted(d['frames'], key=lambda f: f['index'])
    pts = {f['index']: f['ptsTicks'] for f in frames}
    tr = Tracker('person', high=0.5, low=0.1, new=0.5, match_iou=0.3, low_iou=0.5, max_lost=10)
    for f in frames:
        tr.step(f['index'], [dict(c) for c in f['modes']['full']['candidates'] if c['raw_class'] == 'person'], motions.get(f['index']))
    tracks = tr.close()
    details = []
    n = restart_proxy(tracks, motions, details=details)
    by_id = {t['id']: t for t in tracks}
    lo, hi = frames[0]['index'], frames[-1]['index']
    cases = []
    for k, c in enumerate(details, 1):
        old, new = by_id[c['lost_track']], by_id[c['new_track']]
        odet = dict(zip(old['frames'], (x['bbox_px'] for x in old['dets'])))
        ndet = dict(zip(new['frames'], (x['bbox_px'] for x in new['dets'])))
        cells, rows = [], []
        pred = odet[c['lost_last_frame']]
        for fi in range(max(lo, c['lost_last_frame'] - span), min(hi, c['new_first_frame'] + span) + 1):
            if fi > c['lost_last_frame']:
                pred = move_box(pred, motions.get(fi))
            boxes, ref = [], None
            if fi in odet:
                boxes.append({'b': odet[fi], 'color': '#ff4040', 'label': f"p{old['id']}"}); ref = odet[fi]
            if fi in ndet:
                boxes.append({'b': ndet[fi], 'color': '#00e5ff', 'label': f"p{new['id']}"}); ref = ref or ndet[fi]
            if fi > c['lost_last_frame'] and fi not in odet:
                boxes.append({'b': pred, 'color': '#ffff00', 'label': 'pred', 'dashed': True}); ref = ref or pred
            if ref is None:   # 끊긴 트랙 시작 전 프레임: 그 트랙의 첫 박스 위치를 기준으로 자른다(박스는 그리지 않음)
                ref = odet[min(odet)]
            cells.append({'index': fi, 'crop': crop_around(center(ref)), 'boxes': boxes,
                          'caption': f"f{fi} edge {edge_distance(ref)}px"})
            rows.append({'frame': fi, 'pts_ticks': pts.get(fi), 'old_bbox': odet.get(fi), 'new_bbox': ndet.get(fi),
                         'old_pred_bbox(camera-compensated, gap only)': [round(v, 1) for v in pred] if fi > c['lost_last_frame'] and fi not in odet else None,
                         'ref_edge_distance_px': edge_distance(ref)})
        items = out / f'case{k}_sheet_items.json'
        items.write_text(json.dumps(cells), encoding='utf-8')
        cases.append({**c, 'case': k, 'lost_last_pts_ticks': pts.get(c['lost_last_frame']), 'new_first_pts_ticks': pts.get(c['new_first_frame']),
                      'lost_track_frames': [old['frames'][0], old['frames'][-1]], 'new_track_frames': [new['frames'][0], new['frames'][-1]],
                      'lost_last_edge_distance_px': edge_distance(c['lost_last_bbox']), 'new_first_edge_distance_px': edge_distance(c['new_first_bbox']),
                      'sheet_items': str(items), 'frames_table': rows})
    (out / 'restart-cases.json').write_text(json.dumps({'count': n, 'cases': cases}, ensure_ascii=False, indent=1), encoding='utf-8')
    for c in cases:
        print({k: c[k] for k in ('case', 'lost_track', 'lost_last_frame', 'new_track', 'new_first_frame', 'gap_frames', 'camera_compensated_distance_px', 'lost_last_edge_distance_px', 'new_first_edge_distance_px')})
    print('count', n)


if __name__ == '__main__':
    main(*sys.argv[1:4])
