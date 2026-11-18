"""실험 5-1: 사람 추적 기존 설정(IoU, 유지 10프레임) vs 수정(IoU+높이 정규화 거리·크기 게이트, 유지 25프레임=1초) 비교.
정답 없음: 트랙 수·길이·재시작 대리 지표·재연결 사건 통계와 병합 위험 검토 자료만 낸다."""
from __future__ import annotations

import json
import statistics as st
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from analysis.track import Tracker, load_motions, restart_proxy, length_stats, iou  # noqa: E402

CONFIGS = {
    'baseline': dict(high=0.5, low=0.1, new=0.5, match_iou=0.3, low_iou=0.5, max_lost=10, assoc='iou'),
    'iou+dist': dict(high=0.5, low=0.1, new=0.5, match_iou=0.3, low_iou=0.5, max_lost=25, assoc='iou+dist'),
}


def run_clip(det_folder, motion_path, cfg):
    d = json.loads((Path(det_folder) / 'detections.json').read_text(encoding='utf-8'))
    motions = load_motions(motion_path)
    frames = sorted(d['frames'], key=lambda f: f['index'])
    tr = Tracker('person', **cfg)
    active = []
    for f in frames:
        tr.step(f['index'], [dict(c) for c in f['modes']['full']['candidates'] if c['raw_class'] == 'person'], motions.get(f['index']))
        active.append(sum(1 for t in tr.tracks if t['lost'] == 0))
    tracks = tr.close()
    details = []
    stats = {**length_stats(tracks), 'active_per_frame_median': st.median(active),
             'restart_near_lost_proxy': restart_proxy(tracks, motions, details=details), 'reassociations': len(tr.reassoc)}
    if tr.reassoc:
        ra = tr.reassoc
        stats['reassoc_lost_frames'] = {'median': st.median(r['lost_frames'] for r in ra), 'max': max(r['lost_frames'] for r in ra),
                                        '>10(이전 설정이면 끊김)': sum(r['lost_frames'] > 10 for r in ra)}
        stats['reassoc_by_distance_only(IoU<0.3)'] = sum(r['iou'] < 0.3 for r in ra)
        stats['reassoc_height_ratio_outside_0.8-1.25'] = sum(not (0.8 <= r['height_ratio'] <= 1.25) for r in ra)
        stats['reassoc_with_other_track_in_gate'] = sum(r['others_within_gate'] > 0 for r in ra)
    return d, frames, tracks, tr.reassoc, stats, details


def track_of(tracks, frame, bbox):
    for t in tracks:
        for f, dd in zip(t['frames'], t['dets']):
            if f == frame and iou(dd['bbox_px'], bbox) > 0.99:
                return t['id']
    return None


def main(cfg_path, out_folder):
    cfg = json.loads(Path(cfg_path).read_text(encoding='utf-8'))
    out = Path(out_folder); out.mkdir(parents=True, exist_ok=True)
    report = {'configs': CONFIGS, 'clips': {}}
    risky_all = []
    for name, (folder, motion) in cfg['clips'].items():
        rec = {}
        for cname, c in CONFIGS.items():
            d, frames, tracks, reassoc, stats, details = run_clip(folder, motion, c)
            rec[cname] = stats
            if cname == 'iou+dist':
                for r in reassoc:
                    r['clip'] = name; r['video'] = d['cfg']['video']; r['quarter'] = d['cfg']['quarter']
                    risky_all.append(r)
                if name == 'q1_40_50':
                    cases = json.loads(Path(cfg['restart_cases']).read_text(encoding='utf-8'))['cases']
                    rec['restart_cases_after_fix'] = [{'case': c2['case'],
                        'old_track_at_lost_last': track_of(tracks, c2['lost_last_frame'], c2['lost_last_bbox']),
                        'track_at_new_first': track_of(tracks, c2['new_first_frame'], c2['new_first_bbox'])} for c2 in cases]
                    for c2 in rec['restart_cases_after_fix']:
                        c2['same_track_now'] = c2['old_track_at_lost_last'] is not None and c2['old_track_at_lost_last'] == c2['track_at_new_first']
        report['clips'][name] = rec
    # 병합 위험 검토 대상: 이전 설정이면 끊겼을 재연결(놓침 >10), 거리만으로 연결(IoU<0.3), 게이트 안 다른 트랙 존재
    risky = [r for r in risky_all if r['lost_frames'] > 10 or r['iou'] < 0.3 or r['others_within_gate'] > 0]
    report['reassoc_total'] = len(risky_all)
    report['reassoc_review_set'] = len(risky)
    (out / 'reassociations.json').write_text(json.dumps(risky_all, ensure_ascii=False, indent=1), encoding='utf-8')
    (out / 'reassoc-review-set.json').write_text(json.dumps(risky, ensure_ascii=False, indent=1), encoding='utf-8')
    (out / 'exp5-tracks-summary.json').write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2])
