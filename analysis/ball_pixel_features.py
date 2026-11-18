"""공 후보 픽셀 특징(분석 도구, 학습 venv opencv·numpy). B2t 구조 규칙 입력. 사용: python analysis/ball_pixel_features.py Q [out.json]
- 대상: 전체 배치 공 후보(5fps, sports_ball, 점수 ≥0.05). 보호 구간(300–310·600–610초) 프레임은 읽지 않는다.
- green: 후보 주변 고리(상자 크기 s의 1.5–3배)에서 잔디색(H 30–90, S≥40, V≥40) 비율. v_std: 고리 밝기 표준편차.
- line: 후보를 관통하는 흰 직선 점수. 4방향(0·45·90·135°)마다 상자 바깥 양쪽 선분(1.5s–4s)의 흰 픽셀(S<60, V>165) 비율 중 작은 쪽, 그 최댓값.
  기둥·크로스바·그물 틀·경기장 흰 선 위의 고정 후보는 양쪽이 모두 희다(공 자체는 바깥으로 이어지지 않음).
- white_ring: 고리 전체의 흰 픽셀 비율(골대 틀·그물·고리). lap: 고리 밝기 라플라시안 절댓값 평균(질감: 나뭇잎은 큼, 잔디는 작음). v_mean: 고리 평균 밝기.
결과: {"frame:k": [green, v_std, line, white_ring, lap, v_mean]} — analysis/board_export.py가 읽는다(없으면 픽셀 규칙 없이 동작)."""
import json, sys, glob, math
from pathlib import Path
import numpy as np, cv2
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT))
from analysis.board_export import load_chunks
PROT = ((7500, 7750), (15000, 15250))


def features(hsv, white, b, lap=None):
    x0, y0, x1, y1 = b; s = max(x1 - x0, y1 - y0, 4.0); cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    X0, X1, Y0, Y1 = int(max(0, cx - 3 * s)), int(min(1280, cx + 3 * s)), int(max(0, cy - 3 * s)), int(min(720, cy + 3 * s))
    p = hsv[Y0:Y1, X0:X1]; yy, xx = np.mgrid[Y0:Y1, X0:X1]
    ring = ((np.abs(xx - cx) > 1.5 * s) | (np.abs(yy - cy) > 1.5 * s)).reshape(-1)
    q = p.reshape(-1, 3)[ring].astype(float)
    green = float(np.mean((q[:, 0] >= 30) & (q[:, 0] <= 90) & (q[:, 1] >= 40) & (q[:, 2] >= 40))) if len(q) >= 10 else 1.0
    rmask = ring.reshape(Y1 - Y0, X1 - X0)
    wring = float(white[Y0:Y1, X0:X1][rmask].mean()) if rmask.any() else 0.0
    lapm = float(np.abs(lap[Y0:Y1, X0:X1][rmask]).mean()) if lap is not None and rmask.any() else 0.0
    vmean = float(q[:, 2].mean()) if len(q) else 0.0
    vstd = float(q[:, 2].std()) if len(q) >= 10 else 0.0
    best = 0.0
    for ang in (0, 45, 90, 135):
        dx, dy = math.cos(math.radians(ang)), math.sin(math.radians(ang)); sides = []
        for sign in (1, -1):
            ts = np.linspace(1.5 * s, 4 * s, 12)
            xs = np.clip((cx + sign * dx * ts).astype(int), 0, 1279); ys = np.clip((cy + sign * dy * ts).astype(int), 0, 719)
            inside = (cx + sign * dx * ts >= 0) & (cx + sign * dx * ts < 1280) & (cy + sign * dy * ts >= 0) & (cy + sign * dy * ts < 720)
            sides.append(float(white[ys[inside], xs[inside]].mean()) if inside.any() else 0.0)
        best = max(best, min(sides))
    return [round(green, 3), round(vstd, 1), round(best, 3), round(wring, 3), round(lapm, 1), round(vmean, 1)]


def main(q, out):
    want = {}
    for f in load_chunks(ROOT / f'analysis/work/full/q{q}/ball'):
        m = f['modes']['sq420']
        for k, c in enumerate(m['candidates']):
            if c['raw_class'] == 'sports_ball' and c['score'] >= 0.05:
                want.setdefault(f['index'], []).append((k, c['bbox_px']))
    cap = cv2.VideoCapture(glob.glob(str(ROOT / 'video' / f'*{q}Q*.mp4'))[0])
    res, i, last = {}, 0, max(want) if want else -1
    while i <= last:
        if not cap.grab():
            break
        if i in want and not any(a <= i < b for a, b in PROT):
            ok, img = cap.retrieve()
            hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV); white = (hsv[..., 1] < 60) & (hsv[..., 2] > 165)
            lap = cv2.Laplacian(hsv[..., 2], cv2.CV_32F)
            for k, b in want[i]:
                res[f'{i}:{k}'] = features(hsv, white, b, lap)
        i += 1
    Path(out).write_text(json.dumps(res), encoding='utf-8')
    print(q, 'candidates', len(res))


if __name__ == '__main__':
    q = int(sys.argv[1]); main(q, sys.argv[2] if len(sys.argv) > 2 else ROOT / f'analysis/work/board/ballfeat-q{q}.json')
