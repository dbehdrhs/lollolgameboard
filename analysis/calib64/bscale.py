# #64 축척 확인: B 골문 쪽 화면(B 카메라 확정 프레임)의 흰 선 픽셀을 경기장으로 되돌려 골라인에서의 거리(X) 분포를 본다.
# 벌칙 구역 앞선(표준 16.5 m)·골 에어리어 앞선(5.5 m)이 A 축척(센터 서클 9.15 m 가정)에서 몇 m에 서는지 → A 치수 가정 확인.
# 프로젝트 폴더에서 Windows Python: bscale.py analysis/work/m64/btrack-v1.json → 봉우리 출력, analysis/work/m64/bscale.json
import sys, json, numpy as np, av
sys.path.insert(0, '.')
from analysis.calib64 import bline as S
from analysis.calib64 import btrack as T
from analysis.board_export import load_chunks
bt = json.load(open(sys.argv[1])); C = bt['C']; fr = bt['frames']
boxes = {f['index']: [c['bbox_px'] for c in f['modes']['full']['candidates'] if c['raw_class'] == 'person' and c['score'] >= .3] for f in load_chunks(T.PERSONS)}
L = 2 * S.Lh
sides = {'right(X=0)': lambda v: v['pan'] < -2.2, 'left(X=L)': lambda v: v['pan'] > -0.9}
c = av.open(T.B_VIDEO); v = c.streams.video[0]; tb = float(v.time_base)
out = {}
for name, cond in sides.items():
    ks = sorted(int(k) for k, x in fr.items() if x and x['how'] in ('line', 'players') and cond(x))
    ks = ks[::max(1, len(ks) // 120)]
    H = np.zeros(int(30 / 0.25)); used = 0
    for k in ks:
        c.seek(int(max(0, k / 25 - 1) / tb), stream=v, backward=True)
        img = None
        for f in c.decode(v):
            if round(f.pts * tb * 25) == k: img = f.to_ndarray(format='bgr24'); break
        if img is None: continue
        m = S.white_dt(img, boxes.get(k, []))[1]; ys, xs = np.nonzero(m)
        P = T.back({**fr[str(k)], 'C': C}, np.c_[xs, ys].astype(float))
        d = P[:, 0] if name.startswith('right') else L - P[:, 0]
        ok = np.isfinite(d) & (np.abs(P[:, 1]) < 12) & (d > 0) & (d < 30)
        H += np.histogram(d[ok], bins=len(H), range=(0, 30))[0]; used += 1
    sm = np.convolve(H, np.ones(3) / 3, 'same')
    peaks = [(round(i * 0.25 + 0.125, 2), int(sm[i])) for i in range(1, len(sm) - 1) if sm[i] >= sm[i - 1] and sm[i] >= sm[i + 1] and sm[i] > 0.25 * sm.max()]
    out[name] = {'frames': used, 'candidates': len(ks), 'peaks_m': peaks, 'hist_0.25m': H.astype(int).tolist()}
    print(name, 'frames', used, 'peaks (m from goal line, count):', peaks, flush=True)
json.dump(out, open('analysis/work/m64/bscale.json', 'w'))
