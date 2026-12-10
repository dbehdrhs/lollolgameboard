# #55 길이 제약 사전 조사(docs/research/realtime-r2-recheck-55.md 5.1): 두 배경의 흰 선 마루를 지금 두 보정으로 땅에 내려 찍는다. r2_fixed55 뒤에 프로젝트 폴더에서 python.exe analysis/r2_fixed55_probe.py
import cv2, numpy as np, sys, json
sys.path.insert(0, '.')
from analysis.field_ptz import backproject
for name, bgp, cp in (('full', 'analysis/work/m64/A-bg.png', 'analysis/work/issue55/fixed-same/calib-A-posts.json'), ('first60', 'analysis/work/issue55/fixed60-bg.png', 'analysis/work/issue55/fixed60/calib-A-posts.json')):
    g = cv2.cvtColor(cv2.imread(bgp), cv2.COLOR_BGR2GRAY).astype(np.float32)
    th = cv2.morphologyEx(g, cv2.MORPH_TOPHAT, cv2.getStructuringElement(cv2.MORPH_RECT, (9, 9)))
    cam = json.load(open(cp))['cam']
    print('==', name)
    for x in range(700, 1280, 40):
        col = th[425:540, x]; pk = [(425 + i, int(col[i])) for i in range(1, len(col) - 1) if col[i] > 10 and col[i] >= col[i - 1] and col[i] > col[i + 1]]
        out = []
        for y, v in pk:
            w = backproject(cam, (x, y)); out.append(f'y{y}:{v}@({w[0]:.1f},{w[1]:.1f})' if w else f'y{y}:{v}')
        print(x, ' '.join(out))
