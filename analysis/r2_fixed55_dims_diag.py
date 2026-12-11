# #55 8.2절 판정 뒤 진단(python.exe analysis/r2_fixed55_dims_diag.py): 치수 고정 보정과 지금 앱 보정의 선수 위치를 경기장 비율(X/반길이, Y/반폭)로 견준다
import sys, json, glob, math
import numpy as np
sys.path.insert(0, '.')
from analysis.field_ptz import project, backproject
OLD = json.load(open('analysis/calib64/calib-A-export.json', encoding='utf-8'))
new = json.load(open('analysis/work/issue55/fixed-dims.json', encoding='utf-8'))['dims']['full']
L0, W0 = OLD['dims']['goal_line_to_halfway'], OLD['dims']['width'] / 2
want = {m['frame'] for m in json.load(open('app/dev/truth64-moments.json', encoding='utf-8'))['moments']}
dx, dy, dm, out = [], [], [], 0
for fn in sorted(glob.glob('app/auto/261206_01/v5/field-q1-*.json')):
    for fr in json.load(open(fn, encoding='utf-8'))['frames']:
        if fr['i'] in want:
            for o in fr['o']:
                if o['k'] == 'p':
                    g = backproject(new['cam'], project(OLD['cam'], (o['X'], o['Y'], 0.0)))
                    a, b = g[0] / 55 - o['X'] / L0, g[1] / 25 - o['Y'] / W0
                    dx.append(abs(a)); dy.append(abs(b)); dm.append(math.hypot(a * 55, b * 25)); out += abs(g[1]) > 25 or g[0] < 0
p = lambda d: [round(float(np.percentile(d, q)), 3) for q in (50, 90, 100)]
print(json.dumps({'n': len(dx), 'x_ratio': p(dx), 'y_ratio': p(dy), 'as_m_on_110x50': p(dm), 'outside_new_pitch': int(out), 'old_dims': [L0, W0]}))
