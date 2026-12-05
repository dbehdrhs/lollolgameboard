"""#61 학습 자료 만들기: 오프라인 맵으로 기준점 120개의 영상 위치를 정답으로 만든다(사람 표시 없음). 규칙은 docs/research/field-keypoints-61.md 0.1절.

Windows 학습 venv로 돈다(영상 읽기만 한다).
  analysis/train/.venv/Scripts/python.exe -m analysis.fieldkp61_data 1,2,3,4
  analysis/train/.venv/Scripts/python.exe -m analysis.fieldkp61_data 1,2,4 --v3   → labels3-q*.json(3판, 3장 중 2장)
  analysis/train/.venv/Scripts/python.exe -m analysis.fieldkp61_data 3,2 --v5      → labels5-q3.json(학습, 3장 중 2장), labels5-q2.json(평가, 5프레임마다 sus=0) (5판 8.1절)
→ analysis/work/issue61/img/q{q}-{i}.jpg(640×360), analysis/work/issue61/labels-q{q}.json
"""
import glob
import json
import sys
from pathlib import Path

import numpy as np
import cv2

ROOT = Path(__file__).resolve().parents[1]
FIELD = ROOT / 'analysis/work/field'
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(FIELD))
from realign import proj  # noqa: E402
from analysis.ball_data import MAPS, holdout_frames, near_holdout, protected  # noqa: E402
from analysis.field_ptz import DIMS  # noqa: E402

OUT = ROOT / 'analysis/work/issue61'
FIT = json.loads((FIELD / 'fit-v54b.json').read_text(encoding='utf-8'))
W, H = 640, 360
TRAIN_STEP, EVAL_STEP, EVAL_Q = 10, 5, 3


def keypoints():
    """0.1절 기준점 120개: 선 위 21개 + 격자 99개(경기장 좌표 [x, y, 0])"""
    s, L = FIT['box_scale'], FIT['half_len']
    bw = DIMS['box_w'] * FIT.get('box_w_scale', 1.0) / 2
    gw = DIMS['goal_area_w'] * FIT.get('box_w_scale', 1.0) / 2
    bd, gd, spot, r = DIMS['box_d'] * s, DIMS['goal_area_d'] * s, DIMS['spot'] * s, FIT['circle_r']
    half = [(0, -bw), (bd, -bw), (bd, bw), (0, bw), (0, -gw), (gd, -gw), (gd, gw), (0, gw), (spot, 0)]
    pts = half + [(2 * L - x, -y) for x, y in half] + [(L, 0), (L, -r), (L, r)]
    pts += [(x, y) for x in np.linspace(0, 2 * L, 11) for y in range(-28, 29, 7)]
    return np.array([[x, y, 0.0] for x, y in pts])


KP = keypoints()


def to_image(cam, T, pts):
    uv, ok = proj(cam, pts)
    h = np.c_[uv, np.ones(len(uv))] @ np.linalg.inv(np.asarray(T)).T
    return h[:, :2] / h[:, 2:3], ok


def sus_of(q):
    out = {}
    for f in sorted(glob.glob(str(ROOT / f'app/auto-v5/field-q{q}-*.json'))):
        for fr in json.loads(Path(f).read_text(encoding='utf-8'))['frames']:
            out[fr['i']] = fr.get('sus', 0)
    return out


def build(q, v3=False, v5=False):
    m = json.loads((FIELD / MAPS[q]).read_text(encoding='utf-8'))
    cams = {int(k): v['cam'] for k, v in m['anchors'].items() if 'cam' in v}
    sus, ho = sus_of(q), holdout_frames()
    frames = {int(k): v for k, v in m['frames'].items() if v.get('a') is not None and v['a'] in cams}
    last = max(frames)
    eval_q = 2 if v5 else EVAL_Q   # 5판: 평가 2Q, 학습 1·3·4Q(8.1절)
    step = EVAL_STEP if q == eval_q else TRAIN_STEP
    keep = (lambda i: i % 3 != 2) if (v3 or v5) and q != eval_q else (lambda i: i % step == 0)   # 3판: 조건 맞는 프레임 3장 중 2장(약 2만 장, PM 12-04 23:40Z)
    cap = cv2.VideoCapture(glob.glob(str(ROOT / 'video' / f'*{q}Q*.mp4'))[0])
    (OUT / 'img').mkdir(parents=True, exist_ok=True)
    rows, skipped = [], {'no_map': 0, 'sus': 0, 'holdout': 0, 'protected': 0}
    i = -1
    while True:
        ok = cap.grab()
        if not ok:
            break
        i += 1
        if not keep(i):
            continue
        why = ('protected' if protected(i) else 'holdout' if near_holdout(q, i, ho) else 'no_map' if i not in frames
               else 'sus' if sus.get(i, 1) and (q != eval_q or v5) else None)   # 5판 평가는 판정 프레임(sus=0)만
        if why:
            skipped[why] += 1
            continue
        _, img = cap.retrieve()
        fr = frames[i]
        uv, okp = to_image(cams[fr['a']], fr['T'], KP)
        uv = uv * (W / 1280)
        vis = okp & (uv[:, 0] >= 0) & (uv[:, 0] < W) & (uv[:, 1] >= 0) & (uv[:, 1] < H)
        # Windows OpenCV는 한글 경로에 imwrite가 조용히 실패한다 → 메모리에서 인코딩 후 numpy로 쓴다
        cv2.imencode('.jpg', cv2.resize(img, (W, H), interpolation=cv2.INTER_AREA), [cv2.IMWRITE_JPEG_QUALITY, 90])[1].tofile(str(OUT / 'img' / f'q{q}-{i}.jpg'))
        split = 'eval' if q == eval_q else 'val' if q == 4 and i >= 0.8 * last else 'train'
        rows.append({'q': q, 'i': i, 'split': split, 'sus': sus.get(i, 1), 'kp': [[round(float(x), 2), round(float(y), 2), int(v)] for (x, y), v in zip(uv, vis)]})
    (OUT / f"labels{'5' if v5 else '3' if v3 else ''}-q{q}.json").write_text(json.dumps({'quarter': q, 'w': W, 'h': H, 'kp_world': KP.tolist(), 'rows': rows}), encoding='utf-8')
    vis_n = [sum(k[2] for k in r['kp']) for r in rows]
    print(json.dumps({'q': q, 'rows': len(rows), 'splits': {s: sum(1 for r in rows if r['split'] == s) for s in ('train', 'val', 'eval')},
                      'skipped': skipped, 'visible_median': float(np.median(vis_n)) if vis_n else None, 'visible_min': min(vis_n) if vis_n else None}))


if __name__ == '__main__':
    for q in [int(v) for v in sys.argv[1].split(',')]:
        build(q, '--v3' in sys.argv, '--v5' in sys.argv)
