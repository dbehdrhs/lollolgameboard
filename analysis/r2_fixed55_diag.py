# #55 고정 카메라 처음 60초 보정 진단(판정 뒤, docs/research/realtime-r2-recheck-55.md 4.1): 발 차이를 하프라인 원점으로 다시 본다. r2_fixed55 뒤에 프로젝트 폴더에서 python.exe analysis/r2_fixed55_diag.py
import json, glob, math, sys
sys.path.insert(0, '.')
from analysis.field_ptz import project, backproject
import numpy as np
a = json.load(open('analysis/work/issue55/fixed-same/calib-A-posts.json')); b = json.load(open('analysis/work/issue55/fixed60/calib-A-posts.json'))
want = {m['frame'] for m in json.load(open('app/dev/truth64-moments.json', encoding='utf-8'))['moments']}
rows = []
for fn in sorted(glob.glob('app/auto/261206_01/v5/field-q1-*.json')):
    for fr in json.load(open(fn, encoding='utf-8'))['frames']:
        if fr['i'] in want:
            for o in fr['o']:
                if o['k'] == 'p':
                    g = backproject(b['cam'], project(a['cam'], (o['X'], o['Y'], 0.0)))
                    rows.append((o['X'], o['Y'], g[0], g[1]))
r = np.array(rows); dL = b['half_len'] - a['half_len']
d0 = np.hypot(r[:, 2] - r[:, 0], r[:, 3] - r[:, 1]); d1 = np.hypot(r[:, 2] - dL - r[:, 0], r[:, 3] - r[:, 1])
print('goal origin', round(float(np.median(d0)), 3), 'halfway origin', round(float(np.median(d1)), 3), round(float(np.percentile(d1, 90)), 3), round(float(d1.max()), 3))
for lo, hi in ((-10, 15), (15, 30), (30, 45), (45, 100)):
    m = (r[:, 0] >= lo) & (r[:, 0] < hi)
    print(lo, hi, int(m.sum()), round(float(np.median(d0[m])), 2) if m.any() else None, round(float(np.median(d1[m])), 2) if m.any() else None)
