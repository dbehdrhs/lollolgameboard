# 25fps 격자 프레임 i = 시각 (i+0.5)/25에 보이는 원본 프레임을 1280x720 PNG로(검출 실행기와 같은 크기). 원본 파일은 읽기만.
import av, sys, cv2, numpy as np
src, out = sys.argv[1], sys.argv[2]; idx = [int(x) for x in sys.argv[3:]]
c = av.open(src); v = c.streams.video[0]; tb = float(v.time_base)
for i in idx:
    t = (i + .5) / 25
    c.seek(int(max(0, t - 2) / tb), stream=v, backward=True)
    last = None
    for fr in c.decode(v):
        if fr.pts * tb > t + 1e-6: break
        last = fr
    img = cv2.resize(last.to_ndarray(format='bgr24'), (1280, 720), interpolation=cv2.INTER_AREA)
    cv2.imwrite(f'{out}/A-f{i:06d}.png', img); print(i, round(last.pts * tb, 4))
