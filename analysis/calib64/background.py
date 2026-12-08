# #64 A 고정 카메라: 격자 프레임 4장(grab.py 결과)의 중앙값 배경(선수 지움) → analysis/work/m64/A-bg.png. fit.py가 이 배경의 흰 선 마루를 쓴다.
import cv2, numpy as np, glob
fs = sorted(glob.glob('analysis/work/m64/A-f*.png'))
bg = np.median(np.stack([cv2.imread(f) for f in fs]), axis=0).astype(np.uint8)
cv2.imwrite('analysis/work/m64/A-bg.png', bg)
print(len(fs), 'frames')
