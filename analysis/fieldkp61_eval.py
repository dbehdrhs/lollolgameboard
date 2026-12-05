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
LAST = {}
CORNER_Y = 28.0   # 0.3절 볼록 검사 사각형 y 위쪽 끝. 0.6절 진단은 --corner-y-max 20(카메라 앞)
X2 = 1280 / W


def peaks(hm, S=S):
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
    if Hm is not None and inl is not None and n_inl:   # 2판 S2·원인 분석용: 인라이어 재투영 오차와 화면 위치
        keep = inl.ravel().astype(bool)
        rep = np.hypot(*(cv2.perspectiveTransform(src[keep].reshape(-1, 1, 2), Hm).reshape(-1, 2) - dst[keep]).T)
        LAST.update(rep=float(np.median(rep)), y=float(dst[keep, 1].mean()), xs=float(np.ptp(dst[keep, 0])), ys=float(np.ptp(dst[keep, 1])), Hraw=Hm)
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


IMG_Q = np.float32([[[0, 400]], [[1280, 400]], [[1280, 715]], [[0, 715]]])


def quad_ok(Hm, box=(-40, 135, -80, 80)):
    """2판 S2-2: 영상 아래 영역(y 400–715) 네 모서리를 지면으로 되돌려 유한·같은 쪽·둘레 안·볼록(정답 오프라인 3Q 100% 통과)"""
    h = np.c_[IMG_Q.reshape(-1, 2), np.ones(4)] @ np.linalg.inv(Hm).T
    if (np.abs(h[:, 2]) < 1e-9).any() or not (np.sign(h[:, 2]) == np.sign(h[0, 2])).all():
        return False
    g = (h[:, :2] / h[:, 2:3]).astype(np.float32)
    inside = (g[:, 0] > box[0]) & (g[:, 0] < box[1]) & (g[:, 1] > box[2]) & (g[:, 1] < box[3])
    return bool(np.isfinite(g).all() and inside.all() and cv2.isContourConvex(g.reshape(-1, 1, 2)))


GRID = np.float32([[x, y] for y in (420, 560, 700) for x in (160, 640, 1120)])
JUMP_M = 5.0   # 3판 거르기: 0.2초당 격자 점 최대 이동(정답 오프라인 3Q 99.04% 통과)


def grid_ground(Hm):
    return cv2.perspectiveTransform(GRID.reshape(-1, 1, 2), np.linalg.inv(Hm)).reshape(-1, 2)


def probe_ground(Hm, p=(640, 600)):
    h = np.linalg.inv(Hm) @ np.array([p[0], p[1], 1.0])
    return h[:2] / h[2]


def main():
    lab = json.loads((D / f'labels-q{Q}.json').read_text(encoding='utf-8'))
    world, rows = lab['kp_world'], [r for r in lab['rows'] if r['split'] == SPLIT]
    gpu_lock()
    dev = torch.device('cuda')
    ck = torch.load(D / RUN / 'best.pt', map_location=dev)
    stride = ck.get('stride', 4)
    net = KPNet(stride=stride).to(dev)
    net.load_state_dict(ck['state'])
    net.eval()
    m = offline_map(Q)
    oa = {int(k): v['cam'] for k, v in m['anchors'].items() if 'cam' in v}
    of = {int(k): v for k, v in m['frames'].items() if v.get('a') is not None and v['a'] in oa}
    persons = {f['index']: [c['bbox_px'] for c in f['modes']['full']['candidates'] if c['raw_class'] == 'person' and c['score'] >= .5]
               for f in load_chunks(ROOT / f'analysis/work/full/q{Q}/persons')}
    cap = video(Q)
    per, prev2, prevF = [], None, None
    for k in range(0, len(rows), 16):
        batch = rows[k:k + 16]
        imgs = [cv2.imdecode(np.fromfile(str(D / 'img' / f"q{r['q']}-{r['i']}.jpg"), np.uint8), cv2.IMREAD_COLOR) for r in batch]
        x = torch.from_numpy(np.stack([im[..., ::-1].transpose(2, 0, 1) for im in imgs]).astype(np.float32) / 255.).to(dev)
        with torch.no_grad():
            hms = net(x).float().cpu().numpy()
        for r, hm in zip(batch, hms):
            i = r['i']
            LAST.clear()
            Hm, seen, inl = fit(world, peaks(hm, stride))
            rec = {'i': i, 'sus': r['sus'], 'seen': seen, 'inl': inl, 'ok': Hm is not None, **{k: round(v, 2) for k, v in LAST.items() if k != 'Hraw'}}
            # 2판 S2: 인라이어 ≥ 6 · 재투영 중앙값 ≤ 4 px · 영상 아래 영역 사각형 · 0.4초 안 직전 성공과의 지면 이동 ≤ 3 m/0.2초
            H2 = LAST.get('Hraw')
            ok2 = H2 is not None and inl >= MIN_INL and LAST['rep'] <= 4.0 and quad_ok(H2)
            if ok2 and prev2 and i - prev2[0] <= 10:
                ok2 = float(np.linalg.norm(probe_ground(H2) - probe_ground(prev2[1]))) <= 3.0 * (i - prev2[0]) / 5
            rec['ok2'] = bool(ok2)
            if ok2:
                prev2 = (i, H2)
            # 3판 거르기(인과): 0.4초 안 직전 '새 값'과 견줘 격자 점이 0.2초당 5 m 넘게 뛰면 버리고 직전 값을 유지(보정 불확실)
            fresh = ok2
            if ok2 and prevF and i - prevF[0] <= 10:
                fresh = float(np.max(np.linalg.norm(grid_ground(H2) - grid_ground(prevF[1]), axis=1))) <= JUMP_M * (i - prevF[0]) / 5
            rec['fresh'], rec['held'] = bool(fresh), bool(ok2 and not fresh)
            if fresh:
                prevF = (i, H2)
            if ok2 and Hm is None:   # S2로 성공한 프레임도 발·선 차이를 잰다
                Hm = H2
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
        fm2 = [d for p in sel if p['ok2'] for d in p.get('feet', [])]
        fm3 = [d for p in sel if p['fresh'] for d in p.get('feet', [])]
        minutes.append({'min': mi, 'frames': len(sel), 'ok': round(sum(p['ok'] for p in sel) / len(sel), 3) if sel else None,
                        'ok2': round(sum(p['ok2'] for p in sel) / len(sel), 3) if sel else None, 'foot_m_s2': q(fm2, 50),
                        'fresh': round(sum(p['fresh'] for p in sel) / len(sel), 3) if sel else None, 'foot_m_v3': q(fm3, 50),
                        'foot_m': q(fm, 50), 'line_px': q([p['line'] for p in sel if p.get('line') is not None], 50)})
    sus = [p for p in per if 'W_offline' in p]
    res = {'quarter': Q, 'run': RUN, 'stride': stride, 'corner_y_max': CORNER_Y, 'epoch': ck['epoch'], 'val_loss': ck['val_loss'], 'frames': len(per), 'judged': len(judged),
           'K1_foot_m_median': q(feet, 50), 'foot_m_p90': q(feet, 90), 'feet': len(feet),
           'K2_success': round(sum(p['ok'] for p in judged) / len(judged), 4) if judged else None,
           'S2_success': round(sum(p['ok2'] for p in judged) / len(judged), 4) if judged else None,
           'S2_foot_m_median': q([d for p in judged if p['ok2'] for d in p.get('feet', [])], 50),
           'v3_K2_fresh': round(sum(p['fresh'] for p in judged) / len(judged), 4) if judged else None,
           'v3_held': round(sum(p['held'] for p in judged) / len(judged), 4) if judged else None,
           'v3_K1_foot_m_median': q([d for p in judged if p['fresh'] for d in p.get('feet', [])], 50),
           'v3_K4_over3m': round(sum(1 for p in judged if p['fresh'] and p.get('feet') and float(np.median(p['feet'])) > 3) / max(1, sum(1 for p in judged if p['fresh'] and p.get('feet'))), 4),
           'S2_over3m': round(sum(1 for p in judged if p['ok2'] and p.get('feet') and float(np.median(p['feet'])) > 3) / max(1, sum(1 for p in judged if p['ok2'] and p.get('feet'))), 4),
           'line_px_median': q(lines, 50), 'line_px_p90': q(lines, 90), 'seen_median': q([p['seen'] for p in judged], 50),
           'per_minute_620_1220': minutes,
           'sus_frames': len([p for p in per if p['sus']]), 'sus_W_model_median': q([p['W_model'] for p in sus if p['W_model'] is not None], 50),
           'sus_W_offline_median': q([p['W_offline'] for p in sus if p['W_offline'] is not None], 50), 'sus_W_n': len(sus),
           'sus_success': round(sum(p['ok'] for p in per if p['sus']) / max(1, len([p for p in per if p['sus']])), 4)}
    (D / f'eval-q{Q}{SUFFIX}.json').write_text(json.dumps({**res, 'per_frame': per}), encoding='utf-8')
    print(json.dumps(res, ensure_ascii=False))


if __name__ == '__main__':
    SUFFIX, SPLIT, RUN = '', 'eval', 'run'
    if '--peak' in sys.argv:   # 진단 전용(판정 아님): 열지도 문턱을 바꿔 본다. 검증 자료에서만 쓴다
        PEAK = float(sys.argv[sys.argv.index('--peak') + 1])
        SUFFIX += f'-peak{PEAK}'
    if '--run' in sys.argv:   # 2판 모델은 run2
        RUN = sys.argv[sys.argv.index('--run') + 1]
        SUFFIX += '-' + RUN
    if '--split' in sys.argv:   # 2판 원인 분석은 검증(4Q 끝 20%)에서 한다
        SPLIT = sys.argv[sys.argv.index('--split') + 1]
        SUFFIX += '-' + SPLIT
    if '--corner-y-max' in sys.argv:
        CORNER_Y = float(sys.argv[sys.argv.index('--corner-y-max') + 1])
        SUFFIX = '-diag'
    main()
