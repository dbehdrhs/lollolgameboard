# calib-A-posts.json(골대 기둥 바닥 포함 맞춤) → field_export --fixed 입력(cam·dims·좌표 설명)
# #55(2026-12-11): 구장 치수 110 × 50 m 고정판(calib-A-export-v3-110x50.json)을 시험했다가 되돌렸다(docs/research/realtime-r2-recheck-55.md 9–10절). 앱은 이 파일이 만드는 88.3 × 52.8 m 보정을 쓴다.
import json
c = json.load(open('analysis/work/m64/calib-A-posts.json'))
L, hw = c['half_len'], c['half_w']
d = {'goal_line_to_halfway': round(L, 2), 'length': round(2 * L, 1), 'width': round(2 * hw, 1), 'box_depth': 16.5, 'box_width': 40.32,
     'goal_area_depth': 5.5, 'goal_area_width': 18.32, 'spot': 11.0, 'arc_r': 9.15, 'circle_r': 9.15, 'goal_width': 7.32}
out = {'method': 'field_ptz camera (position, pan/tilt/roll, f, k1) + half length/width fitted to white-line ridge points of a 4-frame median background plus the two goal-post feet (x 1049/1148, y 448 in 1280x720) as (0, -/+3.66) (dev, not human labels); scale from standard centre circle r=9.15 m',
       'cam': c['cam'], 'dims': d, 'residual_px': {'median': round(c['median_px'], 2), 'per_line_median': c['per_line_median_px']},
       'landmarks_used': c['n_points'],
       'coordinate': 'origin = center of the right goal (in A view) on its goal line; X = toward the halfway line; Y = toward the camera-side (near) touchline; Y=0 = centre-circle line',
       'dims_label_ko': f'추정 치수(센터 서클 9.15m 가정, 약 {2*L:.0f}×{2*hw:.0f}m)',
       'note': 'one calibration for the whole video (fixed camera). Goal line = the upper faint line at the right end, where both goal posts stand (posts reproject within 1 px). The lower faint line (y about 465) lies about 13.5-15 m in front of the goal line under this fit, so it is likely the penalty-box front line; board box lines remain standard-size assumptions. v1 used the lower line as the goal line, which put the goal centre about 60 px off the posts and the goalkeeper 3-6 m behind the goal line.'}
json.dump(out, open('analysis/calib64/calib-A-export.json', 'w'), indent=1)
print(d['length'], d['width'])
