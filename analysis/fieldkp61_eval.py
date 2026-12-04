"""#61 평가(0.3·0.4절): 3Q 5프레임마다 열지도 → 기준점 → RANSAC 호모그래피, 오프라인 맵과 비교. GPU 한 프로세스.

  analysis/train/.venv/Scripts/python.exe -u -m analysis.fieldkp61_eval --q 3
  → analysis/work/issue61/eval-q3.json
"""
import json
import math
import sys
from pathlib import Path

import numpy as np
import cv2
import torch

from analysis.realtime_r2 import Q, ROOT, P, offline_map, img_points, score_same_path, video, read_at, boxes_of, dt_of, load_chunks, ground
from analysis.fieldkp61_train import KPNet, D, S, W, H, gpu_lock

PEAK, RANSAC_PX, MIN_INL = 0.25, 8.0, 6
CORNER_Y = 28.0   # 0.3절 볼록 검사 사각형 y 위쪽 끝. 0.6절 진단은 --corner-y-max 20(카메라 앞)
X2 = 1280 / W


def peaks(hm):
    """열지도 [K, h, w] → 기준점마다 (x, y) 1280×720 좌표 또는 None. 최댓값 주변 3×3 가중 평균"""
    out = []
    for m in hm:
        k = int(m.argmax())
        y, x = divmod(k, m.shape[1])
        if m[y, x] < PEAK:
            out.append(None)
            continue
        y0, y1, x0, x1 = max(0, y - 1), min(m.shape[0], y + 2), max(0, x - 1), min(m.shape[1], x + 2)
        w = np.clip(m[y0:y1, x0:x1], 0, None)
        yy, xx = np.mgrid[y0:y1, x0:x1]
        cx, cy = (w * xx).sum() / w.sum(), (w * yy).sum() / w.sum()
        out.append(((cx * S + (S - 1) / 2) * X2, (cy * S + (S - 1) / 2) * X2))
    return out


def fit(world, pts):
    """경기장 → 영상 H(RANSAC). 인라이어 6개 이상 + 경기장 네 모서리 투영이 볼록 사각형이면 성공"""
    idx = [k for k, p in enumerate(pts) if p is not None]
    if len(idx) < 4:
        return None, len(idx), 0
    src = np.float32([world[k][:2] for k in idx])
    dst = np.float32([pts[k] for k in idx])
    Hm, inl = cv2.findHomography(src, dst, cv2.RANSAC, RANSAC_PX)
    n_inl = int(inl.sum()) if inl is not None else 0
    if Hm is None or n_inl < MIN_INL:
        return None, len(idx), n_inl
    L2 = max(w[0] for w in world)
    corners = cv2.perspectiveTransform(np.float32([[[0, -28]], [[L2, -28]], [[L2, CORNER_Y]], [[0, CORNER_Y]]]), Hm)
    if not np.isfinite(corners).all() or not cv2.isContourConvex(corners.astype(np.float32)):
        return None, len(idx), n_inl
    return Hm, len(idx), n_inl


def h_points(Hm):
    uv = cv2.perspectiveTransform(np.float32(P[:, :2]).reshape(-1, 1, 2), Hm).reshape(-1, 2)
    return uv


def h_ground(Hm, p):
    g = cv2.perspectiveTransform(np.float32([[p]]), np.linalg.inv(Hm)).reshape(2)
    return g if np.isfinite(g).all() and abs(g[0]) < 150 and abs(g[1]) < 100 else None


def h_white(Hm, dt):
    q = h_points(Hm)
    ins = (q[:, 0] > 5) & (q[:, 0] < 1275) & (q[:, 1] > 205) & (q[:, 1] < 715)
    if ins.sum() < 40:
        return 25.0
    xi, yi = np.clip(q[ins, 0].round().astype(int), 0, 1279), np.clip(q[ins, 1].round().astype(int), 0, 719)
    return float(np.median(dt[yi, xi]))


def main():
    lab = json.loads((D / f'labels-q{Q}.json').read_text(encoding='utf-8'))
    world, rows = lab['kp_world'], [r for r in lab['rows'] if r['split'] == 'eval']
    gpu_lock()
    dev = torch.device('cuda')
    net = KPNet().to(dev)
    ck = torch.load(D / 'run' / 'best.pt', map_location=dev)
    net.load_state_dict(ck['state'])
    net.eval()
    m = offline_map(Q)
    oa = {int(k): v['cam'] for k, v in m['anchors'].items() if 'cam' in v}
    of = {int(k): v for k, v in m['frames'].items() if v.get('a') is not None and v['a'] in oa}
    persons = {f['index']: [c['bbox_px'] for c in f['modes']['full']['candidates'] if c['raw_class'] == 'person' and c['score'] >= .5]
               for f in load_chunks(ROOT / f'analysis/work/full/q{Q}/persons')}
    cap = video(Q)
    per = []
    for k in range(0, len(rows), 16):
        batch = rows[k:k + 16]
        imgs = [cv2.imdecode(np.fromfile(str(D / 'img' / f"q{r['q']}-{r['i']}.jpg"), np.uint8), cv2.IMREAD_COLOR) for r in batch]
        x = torch.from_numpy(np.stack([im[..., ::-1].transpose(2, 0, 1) for im in imgs]).astype(np.float32) / 255.).to(dev)
        with torch.no_grad():
            hms = net(x).float().cpu().numpy()
        for r, hm in zip(batch, hms):
            i = r['i']
            Hm, seen, inl = fit(world, peaks(hm))
            rec = {'i': i, 'sus': r['sus'], 'seen': seen, 'inl': inl, 'ok': Hm is not None}
            fr = of.get(i)
            if Hm is not None and fr:
                po, oko = img_points(oa[fr['a']], fr['T'])
                pc = h_points(Hm)
                inside = oko & (po[:, 0] >= 0) & (po[:, 0] < 1280) & (po[:, 1] >= 0) & (po[:, 1] < 720)
                rec['line'] = float(np.median(np.hypot(*(pc[inside] - po[inside]).T))) if inside.any() else None
                feet = []
                for b in persons.get(i, []):
                    p = ((b[0] + b[2]) / 2, b[3])
                    gc, go = h_ground(Hm, p), ground(oa[fr['a']], fr['T'], p)
                    if gc is not None and go is not None:
                        feet.append(math.dist(gc, go))
                rec['feet'] = [round(v, 3) for v in feet]
            if r['sus'] and i % 25 == 0:   # 0.4절: 의심 프레임은 같은 경로 흰 선 잔차를 적기만 한다
                img = read_at(cap, i)
                dt, _ = dt_of(img, boxes_of(Q).get(i, []))
                rec['W_model'] = round(h_white(Hm, dt), 2) if Hm is not None else None
                rec['W_offline'] = round(score_same_path(oa[fr['a']], fr['T'], dt), 2) if fr else None
            per.append(rec)
    judged = [p for p in per if not p['sus'] and p['i'] in of]
    feet = [d for p in judged for d in p.get('feet', [])]
    lines = [p['line'] for p in judged if p.get('line') is not None]
    q = lambda v, pc: round(float(np.percentile(v, pc)), 3) if v else None
    minutes = []
    for mi in range(10):
        lo, hi = 15500 + mi * 1500, 15500 + (mi + 1) * 1500
        sel = [p for p in judged if lo <= p['i'] < hi]
        fm = [d for p in sel for d in p.get('feet', [])]
        minutes.append({'min': mi, 'frames': len(sel), 'ok': round(sum(p['ok'] for p in sel) / len(sel), 3) if sel else None,
                        'foot_m': q(fm, 50), 'line_px': q([p['line'] for p in sel if p.get('line') is not None], 50)})
    sus = [p for p in per if 'W_offline' in p]
    res = {'quarter': Q, 'corner_y_max': CORNER_Y, 'epoch': ck['epoch'], 'val_loss': ck['val_loss'], 'frames': len(per), 'judged': len(judged),
           'K1_foot_m_median': q(feet, 50), 'foot_m_p90': q(feet, 90), 'feet': len(feet),
           'K2_success': round(sum(p['ok'] for p in judged) / len(judged), 4) if judged else None,
           'line_px_median': q(lines, 50), 'line_px_p90': q(lines, 90), 'seen_median': q([p['seen'] for p in judged], 50),
           'per_minute_620_1220': minutes,
           'sus_frames': len([p for p in per if p['sus']]), 'sus_W_model_median': q([p['W_model'] for p in sus if p['W_model'] is not None], 50),
           'sus_W_offline_median': q([p['W_offline'] for p in sus if p['W_offline'] is not None], 50), 'sus_W_n': len(sus),
           'sus_success': round(sum(p['ok'] for p in per if p['sus']) / max(1, len([p for p in per if p['sus']])), 4)}
    (D / f'eval-q{Q}{SUFFIX}.json').write_text(json.dumps({**res, 'per_frame': per}), encoding='utf-8')
    print(json.dumps(res, ensure_ascii=False))


if __name__ == '__main__':
    SUFFIX = ''
    if '--corner-y-max' in sys.argv:
        CORNER_Y = float(sys.argv[sys.argv.index('--corner-y-max') + 1])
        SUFFIX = '-diag'
    main()
