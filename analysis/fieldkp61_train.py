"""#61 기준점 열지도 학습(0.2절). GPU 한 프로세스(.gpu.lock).

  analysis/train/.venv/Scripts/python.exe -u -m analysis.fieldkp61_train [--epochs 40] [--limit N]
→ analysis/work/issue61/run/{best.pt, log.jsonl}
"""
import argparse
import json
import math
import random
import sys
import time
from pathlib import Path

import numpy as np
import cv2
import torch
import torch.nn as nn
import torch.nn.functional as F

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'analysis/work/train'))
from eval_ball25 import gpu_lock  # noqa: E402

D = ROOT / 'analysis/work/issue61'
W, H, S = 640, 360, 4          # 입력, 열지도 기본 1/4(--stride 2면 1/2)
SIGMA = 2.0
K = 120


def block(i, o, stride=1):
    # BatchNorm 대신 GroupNorm: 이 PC의 Windows ROCm에서 MIOpen BatchNorm 커널 컴파일이 실패하고 멈춘다(type_traits 없음)
    return nn.Sequential(nn.Conv2d(i, o, 3, stride, 1, bias=False), nn.GroupNorm(8, o), nn.ReLU(inplace=True),
                         nn.Conv2d(o, o, 3, 1, 1, bias=False), nn.GroupNorm(8, o), nn.ReLU(inplace=True))


class KPNet(nn.Module):
    """작은 U-Net: 1/2·1/4·1/8·1/16로 내려갔다가 1/4까지(stride 4) 또는 1/2까지(stride 2, #61 2판) 올린다"""
    def __init__(self, k=K, stride=4):
        super().__init__()
        self.stride = stride
        self.e1, self.e2, self.e3, self.e4 = block(3, 32, 2), block(32, 64, 2), block(64, 128, 2), block(128, 256, 2)
        self.d3, self.d2 = block(256 + 128, 128), block(128 + 64, 64)
        if stride == 2:
            self.d1 = block(64 + 32, 32)
        self.head = nn.Conv2d(32 if stride == 2 else 64, k, 1)

    def forward(self, x):
        e1 = self.e1(x)
        e2 = self.e2(e1)
        e3 = self.e3(e2)
        e4 = self.e4(e3)
        d3 = self.d3(torch.cat([F.interpolate(e4, size=e3.shape[2:], mode='bilinear', align_corners=False), e3], 1))
        d2 = self.d2(torch.cat([F.interpolate(d3, size=e2.shape[2:], mode='bilinear', align_corners=False), e2], 1))
        if self.stride == 2:
            d2 = self.d1(torch.cat([F.interpolate(d2, size=e1.shape[2:], mode='bilinear', align_corners=False), e1], 1))
        return self.head(d2)


def rows(split, prefix='labels'):
    out = []
    for q in (1, 2, 3, 4):
        p = D / f'{prefix}-q{q}.json'
        if p.exists():
            out += [r for r in json.loads(p.read_text(encoding='utf-8'))['rows'] if r['split'] == split]
    return out


def heatmaps(kp, s=S):
    hh, hw = H // s, W // s
    yy, xx = np.mgrid[0:hh, 0:hw].astype(np.float32)
    hm = np.zeros((K, hh, hw), np.float32)
    for k, (x, y, v) in enumerate(kp):
        if v:
            cx, cy = (x - (s - 1) / 2) / s, (y - (s - 1) / 2) / s
            hm[k] = np.exp(-((xx - cx) ** 2 + (yy - cy) ** 2) / (2 * SIGMA ** 2))
    return hm


class DS(torch.utils.data.Dataset):
    def __init__(self, rs, aug, s=S, aug3=False):
        self.rs, self.aug, self.s, self.aug3 = rs, aug, s, aug3

    def __len__(self):
        return len(self.rs)

    def __getitem__(self, n):
        r = self.rs[n]
        img = cv2.imdecode(np.fromfile(str(D / 'img' / f"q{r['q']}-{r['i']}.jpg"), np.uint8), cv2.IMREAD_COLOR)   # 한글 경로(imread 불가)
        kp = np.array(r['kp'], np.float32)
        if self.aug:   # 0.2절 증강: 크기 0.9–1.1, 이동 ±5%, 밝기·대비·채도 ±20%
            s = random.uniform(0.8, 1.25) if self.aug3 else random.uniform(0.9, 1.1)   # 3판: 확대·축소 넓힘
            tx, ty = random.uniform(-.05, .05) * W, random.uniform(-.05, .05) * H
            M = np.array([[s, 0, (1 - s) * W / 2 + tx], [0, s, (1 - s) * H / 2 + ty]], np.float32)
            img = cv2.warpAffine(img, M, (W, H), borderMode=cv2.BORDER_CONSTANT)
            kp[:, :2] = kp[:, :2] @ M[:, :2].T + M[:, 2]
            kp[:, 2] *= (kp[:, 0] >= 0) & (kp[:, 0] < W) & (kp[:, 1] >= 0) & (kp[:, 1] < H)
            hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV).astype(np.float32)
            hsv[..., 1] *= random.uniform(.8, 1.2)
            img = cv2.cvtColor(np.clip(hsv, 0, 255).astype(np.uint8), cv2.COLOR_HSV2BGR).astype(np.float32)
            img = np.clip((img - 128) * random.uniform(.8, 1.2) + 128 * random.uniform(.8, 1.2), 0, 255)
            if self.aug3 and random.random() < 0.3:   # 3판: 흐림(움직임·초점)
                img = cv2.GaussianBlur(img, (0, 0), random.uniform(0.5, 1.5))
        x = torch.from_numpy(np.ascontiguousarray(img[..., ::-1].transpose(2, 0, 1)).astype(np.float32) / 255.)
        return x, torch.from_numpy(heatmaps(kp, self.s))


def loss_fn(p, t):
    w = 1 + 9 * (t > 0.1).float()   # 정답 칸 가중 10(0.2절)
    return (w * (p - t) ** 2).mean()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--epochs', type=int, default=40)
    ap.add_argument('--limit', type=int, default=0)
    ap.add_argument('--stride', type=int, default=4, choices=(2, 4))
    ap.add_argument('--run', default='run')
    ap.add_argument('--labels', default='labels', help='3판: labels3')
    ap.add_argument('--aug3', action='store_true')
    a = ap.parse_args()
    random.seed(61)
    torch.manual_seed(61)
    tr, va = rows('train', a.labels), rows('val', a.labels)
    if a.limit:
        tr, va = tr[:a.limit], va[:max(16, a.limit // 5)]
    gpu_lock()
    dev = torch.device('cuda')
    net = KPNet(stride=a.stride).to(dev)
    opt = torch.optim.AdamW(net.parameters(), lr=1e-3, weight_decay=1e-4)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, a.epochs)
    dl = torch.utils.data.DataLoader(DS(tr, True, a.stride, a.aug3), batch_size=16, shuffle=True, num_workers=0, drop_last=True)
    dv = torch.utils.data.DataLoader(DS(va, False, a.stride), batch_size=16, shuffle=False, num_workers=0)
    out = D / a.run
    out.mkdir(parents=True, exist_ok=True)
    best = math.inf
    params = sum(p.numel() for p in net.parameters())
    print(json.dumps({'train': len(tr), 'val': len(va), 'params': params, 'device': torch.cuda.get_device_name(0)}), flush=True)
    for ep in range(a.epochs):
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
        vl = []
        with torch.no_grad():
            for x, t in dv:
                vl.append(loss_fn(net(x.to(dev)), t.to(dev)).item())
        v = float(np.mean(vl))
        rec = {'epoch': ep, 'train_loss': round(float(np.mean(tl)), 6), 'val_loss': round(v, 6), 'seconds': round(time.time() - t0, 1)}
        if v < best:
            best = v
            torch.save({'state': net.state_dict(), 'epoch': ep, 'val_loss': v, 'stride': a.stride}, out / 'best.pt')
            rec['best'] = True
        with (out / 'log.jsonl').open('a', encoding='utf-8') as f:
            f.write(json.dumps(rec) + '\n')
        print(json.dumps(rec), flush=True)


if __name__ == '__main__':
    main()
