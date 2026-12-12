# #68 2회차 원인 가르기: 정답 순간의 관측 공이 5 m 넘게 틀릴 때 (가) 다른 물체인지 (나) 공은 맞고 바닥 위치가 틀린지.
# 순간마다 검출 자리(px)와 정답 자리를 같은 화면에 놓고 거리·방향을 적고, 사람이 볼 잘라낸 그림을 만든다(원본 영상은 읽기만).
# 프로젝트 폴더에서 Windows Python: python -m analysis.calib65.balldiag68 --match 261206_01 --out analysis/work/m68/diag
import sys, os, json, math, glob, argparse
import numpy as np
sys.path.insert(0, '.'); sys.path.insert(0, 'analysis/truth64')
import score as S
from analysis import field_ptz as F
from analysis.board_export import load_chunks
from analysis.calib64 import btrack as T, integrate as I64
from analysis.calib65 import eval68 as E

HIT_M, CROP = 5.0, 96   # 잘라낼 반쪽 크기(분석 해상도 1280×720 px)


def cam_ground_line(C, det, truth):
    """카메라 바닥 자리 C → 검출 바닥 자리 det 직선에서 정답이 벗어난 거리(m), 정답·검출의 카메라 거리, 정답 위에 공이 떠 있다고 볼 때의 높이(m)."""
    d = np.array(det) - C[:2]; t = np.array(truth) - C[:2]; L = np.hypot(*d)
    perp = abs(d[0] * t[1] - d[1] * t[0]) / L; along = float(d @ t) / L
    h = C[2] * (1 - along / L) if L > 0 else None
    return round(float(perp), 1), round(along, 1), round(float(L), 1), round(float(h), 1)


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--match', default='261206_01'); ap.add_argument('--out', default='analysis/work/m68/diag'); ap.add_argument('--no-img', action='store_true')
    a = ap.parse_args()
    cfg = json.load(open('analysis/calib65/matches.json', encoding='utf-8'))[a.match]
    moments = json.load(open(cfg['moments'], encoding='utf-8'))['moments']; t1 = S.tagged(open(cfg['truth'], encoding='utf-8').read(), 'truth64-json')
    M = E.load(cfg['out']); A5 = E.load(cfg['v5'])
    cam_a = json.load(open(cfg['cam_a'], encoding='utf-8'))['cam']
    bt = json.load(open(cfg['btrack'])); CB = np.array(bt['C'])
    sync = json.load(open(cfg['sync'], encoding='utf-8'))['quarter']['videos']; segs = sync[1]['segments']
    I64.B_DIR = cfg['b_dir']; ballsB = I64.b_dets('ball', 'sports_ball')
    ballsA = {f['index']: [(c['bbox_px'], c['score']) for m in f['modes'].values() for c in m['candidates'] if c['raw_class'] == 'sports_ball'] for f in load_chunks(os.path.join(cfg['a_dir'], 'ball'))}
    dims = json.load(open(sorted(glob.glob(cfg['v5'] + '/field-q*-*.json'))[0], encoding='utf-8'))['dims_assumed']
    os.makedirs(a.out, exist_ok=True); rows = []
    for m in moments:
        b = (t1.get(m['id']) or {}).get('ball')
        if not (b and b.get('kind') == 'pos' and 0 <= b['X'] <= dims['length'] and abs(b['Y']) <= dims['width'] / 2): continue
        hit = next(((m['frame'] + d, o) for d in E.WINDOW for o in [S.ball_of(M.get(m['frame'] + d))] if o), None)
        if not hit: continue
        i, o = hit; tr = (b['X'], b['Y']); via = o.get('via', 'A')
        r = {'id': m['id'], 'frame': i, 't': round(i / 25, 2), 'via': via, 'err_m': round(math.hypot(o['X'] - tr[0], o['Y'] - tr[1]), 1), 'truth': tr}
        j = I64.b_frame(i, segs); camb = {**bt['frames'][str(j)], 'C': list(CB)} if j is not None and str(j) in bt['frames'] else None
        if via == 'B':
            Q = T.back(camb, np.array([[(x[0] + x[2]) / 2, (x[1] + x[3]) / 2] for x, s in ballsB[j]]))
            k = int(np.nanargmin(np.hypot(Q[:, 0] - o['X'], Q[:, 1] - o['Y']))); box, sc = ballsB[j][k]; cam, C, det = camb, CB, tuple(Q[k]); r['b_cam'] = camb['how']
        else:
            oa = S.ball_of(A5[i]); g = [F.backproject(cam_a, ((x[0] + x[2]) / 2, (x[1] + x[3]) / 2)) for x, s in ballsA[i]]
            k = min(range(len(g)), key=lambda k: math.hypot(g[k][0] - oa['X'], g[k][1] - oa['Y']) if g[k] else 1e9); box, sc = ballsA[i][k]; cam, C, det = cam_a, np.array(cam_a['C']), g[k]
        px = ((box[0] + box[2]) / 2, (box[1] + box[3]) / 2); tp = F.project(cam, (tr[0], tr[1], 0.0))
        r.update(score=round(sc, 2), det_px=[round(v) for v in px], size_px=[round(box[2] - box[0], 1), round(box[3] - box[1], 1)], truth_px=[round(v) for v in tp] if tp else None,
                 d_px=[round(px[0] - tp[0]), round(px[1] - tp[1])] if tp else None)
        r['perp_m'], r['truth_range_m'], r['det_range_m'], r['height_if_above_truth_m'] = cam_ground_line(C, det, tr)
        # 다른 카메라가 같은 때(±2프레임) 본 후보: 정답 5 m 안 최고 점수, 검출 바닥 자리 5 m 안 최고 점수
        other = []
        if via == 'B':
            for jj in range(i - 2, i + 3):
                for x, s in ballsA.get(jj, []):
                    g = F.backproject(cam_a, ((x[0] + x[2]) / 2, (x[1] + x[3]) / 2))
                    if g: other.append((s, g))
        elif camb and camb['how'] in I64.OK:
            for jj in range(j - 2, j + 3):
                bb = ballsB.get(jj, [])
                if bb:
                    Q = T.back(camb, np.array([[(x[0] + x[2]) / 2, (x[1] + x[3]) / 2] for x, s in bb]))
                    other += [(s, tuple(q)) for (x, s), q in zip(bb, Q) if np.isfinite(q).all()]
        best = lambda p: max((round(s, 2) for s, g in other if math.hypot(g[0] - p[0], g[1] - p[1]) <= HIT_M), default=None)
        r['other_cam_near_truth'], r['other_cam_near_det'] = best(tr), best(det)
        rows.append(r)
        if not a.no_img:
            import cv2
            v = sync[1] if via == 'B' else sync[0]; tsec = (j / 25) if via == 'B' else i / 25
            cap = cv2.VideoCapture(v['file']); cap.set(cv2.CAP_PROP_POS_MSEC, tsec * 1000); ok, img = cap.read(); cap.release()
            if not ok: r['img'] = None; continue
            sc_ = img.shape[1] / F.W
            def crop(p, color):
                x0, y0 = int((p[0] - CROP) * sc_), int((p[1] - CROP) * sc_); c = img[max(0, y0):max(0, y0) + int(2 * CROP * sc_), max(0, x0):max(0, x0) + int(2 * CROP * sc_)].copy()
                c = cv2.resize(c, (576, 576), interpolation=cv2.INTER_CUBIC) if c.size else np.zeros((576, 576, 3), np.uint8)
                cx, cy = int((p[0] * sc_ - max(0, x0)) * 576 / (2 * CROP * sc_)), int((p[1] * sc_ - max(0, y0)) * 576 / (2 * CROP * sc_))
                cv2.circle(c, (cx, cy), 26, color, 1); return c
            left = crop(px, (0, 0, 255)); right = crop(tp, (0, 255, 0)) if tp else np.zeros((576, 576, 3), np.uint8)
            ctx = cv2.resize(img, (1152, 648)); k = 1152 / F.W
            cv2.circle(ctx, (int(px[0] * k), int(px[1] * k)), 14, (0, 0, 255), 2)
            if tp: cv2.circle(ctx, (int(tp[0] * k), int(tp[1] * k)), 14, (0, 255, 0), 2)
            cv2.imwrite(os.path.join(a.out, f"{m['id']}-{via}.jpg"), np.vstack([np.hstack([left, right]), ctx]), [cv2.IMWRITE_JPEG_QUALITY, 90]); r['img'] = f"{m['id']}-{via}.jpg"
    json.dump(rows, open(os.path.join(a.out, 'balldiag68.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    for r in rows: print(json.dumps(r, ensure_ascii=False))


if __name__ == '__main__':
    main()
