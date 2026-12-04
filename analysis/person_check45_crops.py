"""#45 선수 40개 사람 확인 그림(학습 venv의 OpenCV, GPU 안 씀). 입력 analysis/work/issue45/check/person-items.json(person_far45 pick40).
항목마다 확대(박스 둘레, 960×540)와 전체 화면(640×360) 그림에 박스를 그려 check/img/에 둔다. 영상은 읽기만 한다.
사용: analysis/train/.venv/Scripts/python.exe analysis/person_check45_crops.py"""
import json, glob
from pathlib import Path
import cv2

ROOT = Path(__file__).resolve().parents[1]
C = ROOT / 'analysis/work/issue45/check'
items = json.loads((C / 'person-items.json').read_text(encoding='utf-8'))['items']
(C / 'img').mkdir(parents=True, exist_ok=True)
cap = cv2.VideoCapture(glob.glob(str(ROOT / 'video' / '*1Q*.mp4'))[0])
YEL = (77, 225, 255)
for it in items:
    cap.set(cv2.CAP_PROP_POS_FRAMES, it['frame']); ok, img = cap.read()
    if not ok:
        continue
    x0, y0, x1, y1 = it['bbox']; cx, cy, bh = (x0 + x1) / 2, (y0 + y1) / 2, max(20, y1 - y0)
    w = max(192, bh * 5); h = w * 9 / 16
    ax, ay = int(max(0, min(1280 - w, cx - w / 2))), int(max(0, min(720 - h, cy - h / 2)))
    z = cv2.resize(img[ay:ay + int(h), ax:ax + int(w)], (960, 540), interpolation=cv2.INTER_CUBIC); k = 960 / w
    cv2.rectangle(z, (int((x0 - ax) * k) - 3, int((y0 - ay) * k) - 3), (int((x1 - ax) * k) + 3, int((y1 - ay) * k) + 3), YEL, 2)
    cv2.imencode('.jpg', z, [cv2.IMWRITE_JPEG_QUALITY, 88])[1].tofile(str(C / 'img' / f"{it['id']:02d}-zoom.jpg"))
    s = cv2.resize(img, (640, 360)); cv2.rectangle(s, (int(x0 / 2) - 3, int(y0 / 2) - 3), (int(x1 / 2) + 3, int(y1 / 2) + 3), YEL, 2)
    cv2.imencode('.jpg', s, [cv2.IMWRITE_JPEG_QUALITY, 85])[1].tofile(str(C / 'img' / f"{it['id']:02d}-ctx.jpg"))
cap.release()
print('done', len(items))
