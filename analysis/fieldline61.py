"""#61 6판(docs/research/field-keypoints-61.md 10절): 경기장 선 분할 + 거리 변환 정렬. 칼만 없이 '정렬 잔차 ≤ 문턱일 때만 갱신'.

  python.exe -m analysis.fieldline61 cams                       # CPU, 쿼터별 오프라인 카메라(기준 화면 cam + T) → lines6-cams-q{q}.json
  python.exe -u -m analysis.fieldline61 train --run run6 --epochs 8   # GPU, 1·3·4Q(5판 프레임 목록)
  python.exe -u -m analysis.fieldline61 masks --run run6 --set thr|val|eval   # GPU, 선 확률(uint8) → masks6-<set>.npz
  python.exe -m analysis.fieldline61 thr                        # 1·3·4Q 정답 풀이로 정렬 문턱(10.4) → line6-params.json
  python.exe -m analysis.fieldline61 entry                      # 4Q 검증 진입 조건(10.5). 못 맞추면 여기서 멈춘다
  python.exe -m analysis.fieldline61 g2                         # 2Q 정답 기준점 풀이 성공률 G(모델 안 씀)
  python.exe -m analysis.fieldline61 eval                       # 2Q 판정 1회
"""
import json
import math
import random
import sys
import time
from pathlib import Path

import numpy as np
import cv2

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'analysis/work/field'))
from analysis.field_ptz import template, DIMS  # noqa: E402

D = ROOT / 'analysis/work/issue61'
FIT = json.loads((ROOT / 'analysis/work/field/fit-v54b.json').read_text(encoding='utf-8'))
W, H, STRIDE = 640, 360, 2
LINE_T = 2                  # 정답 선 굵기(출력 칸, 1/2 해상도 → 1280 기준 8 px)
POS_W = 10.0                # 선 칸 BCE 가중
MASK_P = 0.5                # 정렬에 쓰는 선 확률 문턱
CAP = 25.0                  # 판정용 거리 상한(1280 px)
CAPS = (60.0, 25.0)         # 정렬: 넓은 상한으로 한 번, 좁은 상한으로 한 번
MIN_PTS = 150               # 화면 안 선 모형 점 최소(오프라인 재정렬과 같음)
LOST = 10                   # 0.4초 넘게 받아들인 값이 없으면 5판 기준점으로 다시 시작
KP_THR = 0.4                # 5판 봉우리 문턱(9.3절에서 고른 값)
V5_VAL_SOLVED = 727         # 5판 4Q 검증 풀이 성공(9.3절)
THR_PCT = 99                # 정답 풀이를 1% 이하로 버리는 문턱


def segments(fit=FIT, step=0.5):
    """realign.field_points와 같은 선(골라인 근처·페널티 박스·아크·골 에어리어·하프라인·센터서클)을 선분 목록으로. 터치라인은 폭을 몰라 없다."""
    d = {key: v * fit['box_scale'] for key, v in DIMS.items()}
    d['box_w'] = DIMS['box_w'] * fit.get('box_w_scale', 1.0)
    d['goal_area_w'] = DIMS['goal_area_w'] * fit.get('box_w_scale', 1.0)
    d['circle_r'] = fit['circle_r']
    d['goal_w'] = 2 * fit['goal_half_w']
    L = fit['half_len']
    tl = template(L, 30.0, d)
    segs = []
    for name in ('penalty_box', 'penalty_arc', 'goal_area'):
        segs += [tl[name], [(2 * L - x, -y) for x, y in tl[name]]]
    gl = [(0, -d['box_w'] / 2 - 4), (0, d['box_w'] / 2 + 4)]
    segs += [gl, [(2 * L - x, -y) for x, y in gl], [(L, -22), (L, 22)], tl['center_circle']]
    out = []
    for p in segs:
        pts = []
        for i in range(len(p) - 1):
            n = max(2, int(math.hypot(p[i + 1][0] - p[i][0], p[i + 1][1] - p[i][1]) / step))
            pts += [(p[i][0] + (p[i + 1][0] - p[i][0]) * k / n, p[i][1] + (p[i + 1][1] - p[i][1]) * k / n) for k in range(n)]
        pts.append(p[-1])
        out.append(np.array([[x, y, 0.0] for x, y in pts]))
    return out


SEGS = segments()
P = np.concatenate(SEGS)     # 정렬에 쓰는 점(선분 끝점 포함)


def frame_px(cam, T, pts):
    """세계 점 → 그 프레임 1280×720 px(기준 화면 카메라로 투영 → T의 역). realtime_r2.img_points와 같은 식."""
    from realign import proj
    uv, ok = proj(cam, pts)
    h = np.c_[uv, np.ones(len(uv))] @ np.linalg.inv(np.asarray(T)).T
    return h[:, :2] / h[:, 2:3], ok


def render(cam, T, M=None, stride=STRIDE):
    """정답 선 마스크(H/stride × W/stride, 0/1). M: 640×360 입력에 건 2×3 증강 변환"""
    hh, hw = H // stride, W // stride
    m = np.zeros((hh, hw), np.uint8)
    for seg in SEGS:
        uv, ok = frame_px(cam, T, seg)
        uv = uv / 2
        if M is not None:
            uv = uv @ M[:, :2].T + M[:, 2]
        c = (uv - (stride - 1) / 2) / stride
        run = []
        for p, good in zip(c, ok & np.all(np.abs(c) < 1e4, axis=1)):
            if good:
                run.append(p)
            elif run:
                if len(run) > 1:
                    cv2.polylines(m, [np.round(np.array(run) * 4).astype(np.int32)], False, 1, LINE_T, cv2.LINE_8, 2)
                run = []
        if len(run) > 1:
            cv2.polylines(m, [np.round(np.array(run) * 4).astype(np.int32)], False, 1, LINE_T, cv2.LINE_8, 2)
    return m


def cams_cmd():
    """쿼터별 {프레임: [기준 화면 키, T]}, {기준 화면 키: cam}. 학습 중에 realtime_r2를 부르지 않으려고 따로 만든다."""
    from analysis.realtime_r2 import offline_map
    for q in (1, 2, 3, 4):
        m = offline_map(q)
        oa = {k: v['cam'] for k, v in m['anchors'].items() if 'cam' in v}
        fr = {k: [str(v['a']), v['T']] for k, v in m['frames'].items() if v.get('a') is not None and str(v['a']) in oa}
        (D / f'lines6-cams-q{q}.json').write_text(json.dumps({'anchors': oa, 'frames': fr}), encoding='utf-8')
        print(q, len(fr))


def load_cams():
    return {q: json.loads((D / f'lines6-cams-q{q}.json').read_text(encoding='utf-8')) for q in (1, 2, 3, 4)}


# ---------------- 학습 ----------------

def train_cmd(run, epochs):
    import torch
    import torch.nn.functional as F
    from analysis.fieldkp61_train import KPNet5, rows5, gpu_lock
    random.seed(61)
    torch.manual_seed(61)
    cams = load_cams()

    class DS6(torch.utils.data.Dataset):
        def __init__(self, rs, aug):
            self.rs, self.aug = rs, aug

        def __len__(self):
            return len(self.rs)

        def __getitem__(self, n):
            r = self.rs[n]
            img = cv2.imdecode(np.fromfile(str(D / 'img' / f"q{r['q']}-{r['i']}.jpg"), np.uint8), cv2.IMREAD_COLOR)
            a, T = cams[r['q']]['frames'][str(r['i'])]
            cam = cams[r['q']]['anchors'][a]
            M = None
            if self.aug:   # 5판(3판)과 같은 증강
                s = random.uniform(0.8, 1.25)
                tx, ty = random.uniform(-.05, .05) * W, random.uniform(-.05, .05) * H
                M = np.array([[s, 0, (1 - s) * W / 2 + tx], [0, s, (1 - s) * H / 2 + ty]], np.float32)
                img = cv2.warpAffine(img, M, (W, H), borderMode=cv2.BORDER_CONSTANT)
                hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV).astype(np.float32)
                hsv[..., 1] *= random.uniform(.8, 1.2)
                img = cv2.cvtColor(np.clip(hsv, 0, 255).astype(np.uint8), cv2.COLOR_HSV2BGR).astype(np.float32)
                img = np.clip((img - 128) * random.uniform(.8, 1.2) + 128 * random.uniform(.8, 1.2), 0, 255)
                if random.random() < 0.3:
                    img = cv2.GaussianBlur(img, (0, 0), random.uniform(0.5, 1.5))
            x = torch.from_numpy(np.ascontiguousarray(img[..., ::-1].transpose(2, 0, 1)).astype(np.float32) / 255.)
            return x, torch.from_numpy(render(cam, T, M)[None].astype(np.float32))

    tr, va = rows5('train'), rows5('val')
    gpu_lock()
    dev = torch.device('cuda')
    net = KPNet5(k=1, stride=STRIDE, pretrained=True).to(dev)
    enc = set(id(p) for p in net.enc.parameters())
    opt = torch.optim.AdamW([{'params': [p for p in net.parameters() if id(p) in enc], 'lr': 1e-4},
                             {'params': [p for p in net.parameters() if id(p) not in enc], 'lr': 1e-3}], weight_decay=1e-4)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, epochs)
    dl = torch.utils.data.DataLoader(DS6(tr, True), batch_size=16, shuffle=True, num_workers=0, drop_last=True)
    dv = torch.utils.data.DataLoader(DS6(va, False), batch_size=16, shuffle=False, num_workers=0)
    pw = torch.tensor([POS_W], device=dev)
    loss_fn = lambda p, t: F.binary_cross_entropy_with_logits(p, t, pos_weight=pw)
    out = D / run
    out.mkdir(parents=True, exist_ok=True)
    best = math.inf
    print(json.dumps({'train': len(tr), 'val': len(va), 'params': sum(p.numel() for p in net.parameters()), 'device': torch.cuda.get_device_name(0)}), flush=True)
    for ep in range(epochs):
        t0 = time.time()
        net.train()
        tl = []
        for x, t in dl:
            x, t = x.to(dev), t.to(dev)
            l = loss_fn(net(x), t)
            opt.zero_grad()
            l.backward()
            opt.step()
            tl.append(l.item())
        sched.step()
        net.eval()
        vl, inter, union = [], 0.0, 0.0
        with torch.no_grad():
            for x, t in dv:
                p = net(x.to(dev))
                t = t.to(dev)
                vl.append(loss_fn(p, t).item())
                b = (torch.sigmoid(p) >= MASK_P).float()
                inter += float((b * t).sum())
                union += float(((b + t) > 0).float().sum())
        v = float(np.mean(vl))
        rec = {'epoch': ep, 'train_loss': round(float(np.mean(tl)), 6), 'val_loss': round(v, 6), 'val_iou': round(inter / max(union, 1), 4), 'seconds': round(time.time() - t0, 1)}
        if v < best:
            best = v
            torch.save({'state': net.state_dict(), 'epoch': ep, 'val_loss': v, 'stride': STRIDE, 'arch': 'r18', 'k': 1, 'head': 'lines'}, out / 'best.pt')
            rec['best'] = True
        with (out / 'log.jsonl').open('a', encoding='utf-8') as f:
            f.write(json.dumps(rec) + '\n')
        print(json.dumps(rec), flush=True)


# ---------------- 마스크(추론) ----------------

def set_rows(name):
    """thr: 1·3·4Q 학습 자료(5판 목록, train+val) 가운데 i % 25 == 0. val: 4Q 검증 1,652장. eval: 2Q 판정 1,147장."""
    from analysis.fieldkp61_train import rows5
    if name == 'thr':
        return sorted([r for r in rows5('train') + rows5('val') if r['i'] % 25 == 0], key=lambda r: (r['q'], r['i']))
    if name == 'val':
        return sorted(rows5('val'), key=lambda r: r['i'])
    if name == 'eval':
        return sorted([r for r in json.loads((D / 'labels5-q2.json').read_text(encoding='utf-8'))['rows'] if r['split'] == 'eval'], key=lambda r: r['i'])
    raise SystemExit(name)


def masks_cmd(run, name):
    import torch
    from analysis.fieldkp61_train import gpu_lock, load_net
    rows = set_rows(name)
    gpu_lock()
    dev = torch.device('cuda')
    net = load_net(torch.load(D / run / 'best.pt', map_location=dev), dev)
    probs = []
    for k in range(0, len(rows), 16):
        batch = rows[k:k + 16]
        imgs = [cv2.imdecode(np.fromfile(str(D / 'img' / f"q{r['q']}-{r['i']}.jpg"), np.uint8), cv2.IMREAD_COLOR) for r in batch]
        x = torch.from_numpy(np.stack([im[..., ::-1].transpose(2, 0, 1) for im in imgs]).astype(np.float32) / 255.).to(dev)
        with torch.no_grad():
            p = torch.sigmoid(net(x)).float().cpu().numpy()[:, 0]
        probs.append(np.round(p * 255).astype(np.uint8))
    np.savez_compressed(D / f'masks6-{name}.npz', q=np.array([r['q'] for r in rows]), i=np.array([r['i'] for r in rows]), p=np.concatenate(probs))
    print(name, len(rows))


def load_masks(name):
    z = np.load(D / f'masks6-{name}.npz')
    return {(int(q), int(i)): p for q, i, p in zip(z['q'], z['i'], z['p'])}


# ---------------- 정렬 ----------------

def ridge(prob):
    """선 확률(uint8, 1/2 해상도) → 640×360 중심선(능선): 확률 ≥ MASK_P이고 네 방향(가로·세로·두 대각) 가운데 하나에서 양옆보다 크거나 같다.
    두꺼운 마스크로 거리 변환을 하면 띠 안이 0인 평평한 바닥이 생겨 정렬이 떠다닌다(10.3)."""
    p = cv2.resize(prob, (W, H), interpolation=cv2.INTER_LINEAR).astype(np.float32)
    q = np.pad(p, 1, mode='edge')
    c = q[1:-1, 1:-1]
    sh = lambda dy, dx: q[1 + dy:1 + dy + H, 1 + dx:1 + dx + W]
    peak = np.zeros_like(c, bool)
    for (ay, ax), (by, bx) in (((0, -1), (0, 1)), ((-1, 0), (1, 0)), ((-1, -1), (1, 1)), ((-1, 1), (1, -1))):
        peak |= (c >= sh(ay, ax)) & (c >= sh(by, bx)) & ((c > sh(ay, ax)) | (c > sh(by, bx)))
    return peak & (c >= MASK_P * 255)


def dt_of(prob):
    """선 확률 → 중심선 거리 변환(1280 px, 상한 없음). 중심선 점이 20개 미만이면 None"""
    m = ridge(prob)
    if m.sum() < 20:
        return None
    return cv2.distanceTransform((~m).astype(np.uint8), cv2.DIST_L2, 3) * (1280 / W)


def sample(dt, uv, cap=CAP):
    """1280 px 점 → 중심선까지 거리(px, cap에서 자름). 640 화소 중심 = 1280 px / 2"""
    from scipy.ndimage import map_coordinates
    c = uv * (W / 1280)
    return np.minimum(map_coordinates(dt, [c[:, 1], c[:, 0]], order=1, mode='nearest'), cap)


def inside(uv, ok):
    return ok & (uv[:, 0] >= 0) & (uv[:, 0] < 1280) & (uv[:, 1] >= 0) & (uv[:, 1] < 720)


def score(x, dt):
    """(화면 안 선 모형 점의 중심선 거리 평균 px, 상한 CAP, 점 수). 중앙값은 선을 따라 미끄러진 답을 못 가려 평균을 쓴다."""
    from analysis.fieldkp61_cam import proj
    uv, ok = proj(x, P)
    ins = inside(uv, ok)
    if ins.sum() == 0:
        return CAP, 0
    return float(np.mean(sample(dt, uv[ins]))), int(ins.sum())


def align(x0, dt, nfev=100):
    """x0(pan, tilt, roll, f)에서 시작해 선 모형 점의 중심선 거리(soft-L1)가 최소인 카메라. 거리 상한 CAPS 순서로 두 번(넓게 → 좁게).
    → (x, 잔차 평균 px, 점 수)"""
    from scipy.optimize import least_squares
    from analysis.fieldkp61_cam import proj, ROLL_BOUND, F_BOUND
    lo = [-np.inf, -0.6, -ROLL_BOUND, F_BOUND[0]]
    hi = [np.inf, 0.8, ROLL_BOUND, F_BOUND[1]]

    def res(x, cap):
        uv, ok = proj(x, P)
        ins = inside(uv, ok)
        if ins.sum() < 40:
            return np.full(len(P), cap)
        r = np.zeros(len(P))
        r[ins] = sample(dt, uv[ins], cap)
        return r / max(1.0, math.sqrt(ins.sum()) / 10)

    x = np.clip(np.asarray(x0, float), np.array(lo) + 1e-9, np.array(hi) - 1e-9)
    for cap in CAPS:
        x = least_squares(res, x, args=(cap,), bounds=(lo, hi), loss='soft_l1', f_scale=3.0, max_nfev=nfev, diff_step=[1e-4, 1e-4, 1e-4, 1e-4]).x
    med, n = score(x, dt)
    return x, med, n


def params():
    return json.loads((D / 'line6-params.json').read_text(encoding='utf-8'))


def thr_cmd():
    """10.4: 1·3·4Q 정답 풀이(cam-gt-q1·q4, cam-gt5-q3)에서 시작해 정렬한 잔차의 99% 값. 점 수 미달 프레임은 따로 센다."""
    from analysis.fieldkp61_cam import gt_solutions
    world = np.array(json.loads((D / 'labels-q4.json').read_text(encoding='utf-8'))['kp_world'])
    gts = {1: gt_solutions(1, 'labels3', world), 3: gt_solutions(3, 'labels5', world), 4: gt_solutions(4, 'labels3', world)}
    mk = load_masks('thr')
    res, few, nogt, nomask = [], 0, 0, 0
    for (q, i), p in sorted(mk.items()):
        x = gts[q].get(i)
        if x is None:
            nogt += 1
            continue
        dt = dt_of(p)
        if dt is None:
            nomask += 1
            continue
        _, med, n = align(x, dt)
        if n < MIN_PTS:
            few += 1
            continue
        res.append(med)
    res = np.array(res)
    out = {'frames': len(mk), 'no_gt_solution': nogt, 'no_mask': nomask, 'few_points': few, 'used': len(res),
           'residual_px': {str(pc): round(float(np.percentile(res, pc)), 3) for pc in (50, 90, 95, 99)},
           'thr_px': round(float(np.percentile(res, THR_PCT)), 3)}
    (D / 'line6-params.json').write_text(json.dumps(out, indent=1), encoding='utf-8')
    print(json.dumps(out))


def run_seq(q, rows, mk, peaks, thr_px):
    """프레임 순서대로: 0.4초 안에 받아들인 값이 있으면 그 값에서, 없으면 5판 기준점 풀이로 시작해 정렬. 잔차 ≤ thr_px이고 점 ≥ MIN_PTS면 받아들인다."""
    from analysis.fieldkp61_cam import observations, solve, REP_MAX, cam_of, proj
    from analysis.realtime_r2 import offline_map, img_points
    from analysis.field_export import ground
    from analysis.board_export import load_chunks
    from analysis.realtime_r2 import P as LP
    world = np.array(json.loads((D / 'labels-q4.json').read_text(encoding='utf-8'))['kp_world'])
    m = offline_map(q)
    oa = {int(k): v['cam'] for k, v in m['anchors'].items() if 'cam' in v}
    of = {int(k): v for k, v in m['frames'].items() if v.get('a') is not None and v['a'] in oa}
    persons = {f['index']: [c['bbox_px'] for c in f['modes']['full']['candidates'] if c['raw_class'] == 'person' and c['score'] >= .5]
               for f in load_chunks(ROOT / f'analysis/work/full/q{q}/persons')}
    per, prev = [], None
    for r in rows:
        i = r['i']
        t0 = time.perf_counter()
        rec = {'i': i, 'sus': r['sus']}
        if prev and i - prev[0] <= LOST:
            x0, rec['init'] = prev[1], 'prev'
        else:
            s = solve(*observations(world, peaks[i], 'para', KP_THR))
            x0, rec['init'] = (s[0], 'kp') if s and s[2] <= REP_MAX else (None, 'none')
        dt = dt_of(mk[(q, i)])
        ok = False
        if x0 is not None and dt is not None:
            x, med, n = align(x0, dt)
            rec['res'], rec['n'] = round(med, 2), n
            ok = n >= MIN_PTS and med <= thr_px
        rec['ms'] = round((time.perf_counter() - t0) * 1000, 1)
        rec['ok'] = ok
        if ok:
            prev = (i, x)
            fr = of.get(i)
            if fr:
                cam = cam_of(x)
                d = []
                for b in persons.get(i, []):
                    pt = ((b[0] + b[2]) / 2, b[3])
                    gc, go = ground(cam, np.eye(3).tolist(), pt), ground(oa[fr['a']], fr['T'], pt)
                    if gc is not None and go is not None:
                        d.append(round(math.dist(gc, go), 3))
                rec['feet'] = d
                po, oko = img_points(oa[fr['a']], fr['T'])
                pc, okc = proj(x, LP)
                ins = oko & okc & (po[:, 0] >= 0) & (po[:, 0] < 1280) & (po[:, 1] >= 0) & (po[:, 1] < 720)
                rec['line'] = round(float(np.median(np.hypot(*(pc[ins] - po[ins]).T))), 2) if ins.any() else None
        per.append(rec)
    return per, set(of)


def summary(per, of):
    judged = [p for p in per if not p['sus'] and p['i'] in of]
    acc = [p for p in judged if p['ok'] and p.get('feet')]
    pct = lambda v, pc: round(float(np.percentile(v, pc)), 3) if len(v) else None
    return {'frames': len(per), 'judged': len(judged), 'accepted': sum(p['ok'] for p in judged),
            'K1_foot_m_median': pct([d for p in acc for d in p['feet']], 50),
            'K2_accepted': round(sum(p['ok'] for p in judged) / max(1, len(judged)), 4),
            'K4_over3m': round(sum(1 for p in acc if np.median(p['feet']) > 3) / max(1, len(acc)), 4),
            'over5m': round(sum(1 for p in acc if np.median(p['feet']) > 5) / max(1, len(acc)), 4),
            'line_px_median': pct([p['line'] for p in judged if p['ok'] and p.get('line') is not None], 50),
            'init': {k: sum(p['init'] == k for p in judged) for k in ('prev', 'kp', 'none')},
            'align_ms_median': pct([p['ms'] for p in per], 50), 'align_ms_p90': pct([p['ms'] for p in per], 90)}


def entry_cmd():
    """10.5: 4Q 검증(1,652장, 5판 9.3절과 같은 프레임). 받아들인 프레임 > 727 그리고 발 차이 중앙값 ≤ 2 m"""
    rows = set_rows('val')
    pk = {int(k): v for k, v in json.loads((D / 'peaks-q4-val-run5.json').read_text(encoding='utf-8')).items()}
    per, of = run_seq(4, rows, load_masks('val'), pk, params()['thr_px'])
    s = summary(per, of)
    s['accepted_all'] = sum(p['ok'] for p in per)
    s['pass_count'] = s['accepted_all'] > V5_VAL_SOLVED
    s['pass_foot'] = s['K1_foot_m_median'] is not None and s['K1_foot_m_median'] <= 2.0
    s['enter_2q'] = s['pass_count'] and s['pass_foot']
    (D / 'line6-entry-q4.json').write_text(json.dumps({'summary': s, 'per': per}), encoding='utf-8')
    print(json.dumps(s))


def g2_cmd():
    """10.6: 2Q 판정 프레임에서 정답 기준점 풀이(5판 풀이, 직전 값 시작) 성공 비율 G. 모델은 쓰지 않는다."""
    ent = json.loads((D / 'line6-entry-q4.json').read_text(encoding='utf-8'))['summary']
    if not ent['enter_2q']:
        raise SystemExit('10.5 진입 조건 미달: 2Q를 열지 않는다')
    from analysis.fieldkp61_cam import gt_obs, solve, REP_MAX, LOST as KLOST
    from analysis.realtime_r2 import offline_map
    world = np.array(json.loads((D / 'labels-q4.json').read_text(encoding='utf-8'))['kp_world'])
    rows = set_rows('eval')
    m = offline_map(2)
    oa = {int(k) for k, v in m['anchors'].items() if 'cam' in v}
    of = {int(k) for k, v in m['frames'].items() if v.get('a') is not None and v['a'] in oa}
    ok_n = n = 0
    prev = None
    for r in rows:
        o = gt_obs(world, r['kp'])
        s = solve(*o, x0=prev[1]) if prev and r['i'] - prev[0] <= KLOST else None
        if s is None or s[2] > REP_MAX:
            s = solve(*o)
        ok = s is not None and s[2] <= REP_MAX
        if ok:
            prev = (r['i'], s[0])
        if not r['sus'] and r['i'] in of:
            n += 1
            ok_n += ok
    out = {'judged': n, 'gt_solved': ok_n, 'G': round(ok_n / n, 4), 'K2_threshold': round(0.9 * ok_n / n, 4)}
    (D / 'line6-g2.json').write_text(json.dumps(out), encoding='utf-8')
    print(json.dumps(out))


def eval_cmd():
    """10.6: 2Q 판정 1회. g2를 먼저 돌려야 한다."""
    g = json.loads((D / 'line6-g2.json').read_text(encoding='utf-8'))
    rows = set_rows('eval')
    pk = {int(k): v for k, v in json.loads((D / 'peaks-q2-eval-run5.json').read_text(encoding='utf-8')).items()}
    per, of = run_seq(2, rows, load_masks('eval'), pk, params()['thr_px'])
    s = summary(per, of)
    s.update(G=g['G'], K2_threshold=g['K2_threshold'],
             pass_K1=s['K1_foot_m_median'] is not None and s['K1_foot_m_median'] <= 1.5,
             pass_K2=s['K2_accepted'] >= g['K2_threshold'], pass_K4=s['K4_over3m'] <= 0.10)
    (D / 'line6-eval-q2.json').write_text(json.dumps({'summary': s, 'per': per}), encoding='utf-8')
    print(json.dumps(s))


if __name__ == '__main__':
    cmd = sys.argv[1]
    arg = lambda k, d: sys.argv[sys.argv.index(k) + 1] if k in sys.argv else d
    if cmd == 'cams':
        cams_cmd()
    elif cmd == 'train':
        train_cmd(arg('--run', 'run6'), int(arg('--epochs', 8)))
    elif cmd == 'masks':
        masks_cmd(arg('--run', 'run6'), arg('--set', 'val'))
    elif cmd == 'thr':
        thr_cmd()
    elif cmd == 'entry':
        entry_cmd()
    elif cmd == 'g2':
        g2_cmd()
    elif cmd == 'eval':
        eval_cmd()
    else:
        raise SystemExit(__doc__)
