"""#61 기준점 열지도 학습(0.2절). GPU 한 프로세스(.gpu.lock).

  analysis/train/.venv/Scripts/python.exe -u -m analysis.fieldkp61_train [--epochs 40] [--limit N]
  analysis/train/.venv/Scripts/python.exe -u -m analysis.fieldkp61_train --v5 --run run5 --epochs 12   (5판, 문서 8.3절)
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


class FrozenBN(nn.Module):
    """사전학습 BatchNorm을 곱·더하기로 고정한다. 이 PC의 Windows ROCm에서 MIOpen BatchNorm이 멈춘다(위 block 주석)."""
    def __init__(self, bn):
        super().__init__()
        sc = bn.weight.detach() / torch.sqrt(bn.running_var + bn.eps)
        self.register_buffer('scale', sc.view(1, -1, 1, 1).clone())
        self.register_buffer('shift', (bn.bias.detach() - bn.running_mean * sc).view(1, -1, 1, 1).clone())

    def forward(self, x):
        return x * self.scale + self.shift


def freeze_bn(m):
    for n, c in m.named_children():
        if isinstance(c, nn.BatchNorm2d):
            setattr(m, n, FrozenBN(c))
        else:
            freeze_bn(c)


PRETRAINED = ROOT / 'analysis/models/pretrained/resnet18-f37072fd.pth'   # 8.2절, 사용자 승인 12-05


class KPNet5(nn.Module):
    """5판(8.3절): ResNet18 인코더(사전학습, BN 고정) + U-Net식 디코더, 열지도 1/2(stride 2) 또는 1/4. 입력 0–1 RGB."""
    def __init__(self, k=K, stride=2, pretrained=False):
        super().__init__()
        import torchvision
        r = torchvision.models.resnet18(weights=None)
        if pretrained:
            r.load_state_dict(torch.load(PRETRAINED, map_location='cpu'))
        freeze_bn(r)
        self.stride = stride
        self.enc = nn.ModuleDict({'stem': nn.Sequential(r.conv1, r.bn1, r.relu), 'l1': nn.Sequential(r.maxpool, r.layer1),
                                  'l2': r.layer2, 'l3': r.layer3, 'l4': r.layer4})
        self.d3, self.d2, self.d1 = block(512 + 256, 256), block(256 + 128, 128), block(128 + 64, 64)
        if stride == 2:
            self.d0 = block(64 + 64, 32)
        self.head = nn.Conv2d(32 if stride == 2 else 64, k, 1)
        self.register_buffer('mean', torch.tensor([0.485, 0.456, 0.406]).view(1, 3, 1, 1))
        self.register_buffer('std', torch.tensor([0.229, 0.224, 0.225]).view(1, 3, 1, 1))

    def forward(self, x):
        up = lambda a, b: torch.cat([F.interpolate(a, size=b.shape[2:], mode='bilinear', align_corners=False), b], 1)
        s0 = self.enc['stem']((x - self.mean) / self.std)
        e1 = self.enc['l1'](s0)
        e2 = self.enc['l2'](e1)
        e3 = self.enc['l3'](e2)
        e4 = self.enc['l4'](e3)
        d = self.d1(up(self.d2(up(self.d3(up(e4, e3)), e2)), e1))
        if self.stride == 2:
            d = self.d0(up(d, s0))
        return self.head(d)


def load_net(ck, dev='cpu'):
    """best.pt → 모델(1–3판 KPNet, 5판 KPNet5, 6판 선 분할 KPNet5 k=1)"""
    net = KPNet5(k=ck.get('k', K), stride=ck['stride']) if ck.get('arch') == 'r18' else KPNet(stride=ck.get('stride', 4))
    net.load_state_dict(ck['state'])
    return net.to(dev).eval()


def rows5(split):
    """5판 8.1절: 1·4Q는 3판 자료(labels3), 3Q는 labels5. 2Q(평가)는 넣지 않는다. 문서의 프레임 목록과 맞는지 본다."""
    out = []
    for q, pre in ((1, 'labels3'), (3, 'labels5'), (4, 'labels3')):
        out += [r for r in json.loads((D / f'{pre}-q{q}.json').read_text(encoding='utf-8'))['rows']]
    want = [tuple(x) for x in json.loads((ROOT / 'docs/research/field-keypoints-61-train5-frames.json').read_text(encoding='utf-8')) if x[2] != 'eval']
    assert sorted((r['q'], r['i'], r['split']) for r in out) == sorted(want), 'frame list differs from docs/research/field-keypoints-61-train5-frames.json'
    return [r for r in out if r['split'] == split]


def rows(split, prefix='labels'):
    out = []
    for q in (1, 2, 3, 4):
        p = D / f'{prefix}-q{q}.json'
        if p.exists():
            out += [r for r in json.loads(p.read_text(encoding='utf-8'))['rows'] if r['split'] == split]
    return out


def heatmaps(kp, s=S, sigma=SIGMA):
    hh, hw = H // s, W // s
    yy, xx = np.mgrid[0:hh, 0:hw].astype(np.float32)
    hm = np.zeros((K, hh, hw), np.float32)
    for k, (x, y, v) in enumerate(kp):
        if v:
            cx, cy = (x - (s - 1) / 2) / s, (y - (s - 1) / 2) / s
            hm[k] = np.exp(-((xx - cx) ** 2 + (yy - cy) ** 2) / (2 * sigma ** 2))
    return hm


class DS(torch.utils.data.Dataset):
    def __init__(self, rs, aug, s=S, aug3=False, sigma=SIGMA):
        self.rs, self.aug, self.s, self.aug3, self.sigma = rs, aug, s, aug3, sigma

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
        return x, torch.from_numpy(heatmaps(kp, self.s, self.sigma))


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
    ap.add_argument('--v5', action='store_true', help='5판: ResNet18 사전학습 인코더, 1·3·4Q, σ = 8 px / stride, 3판 증강')
    a = ap.parse_args()
    random.seed(61)
    torch.manual_seed(61)
    if a.v5:
        a.aug3, a.stride = True, a.stride if a.stride != 4 or '--stride' in sys.argv else 2
    sigma = 8.0 / a.stride if a.v5 else SIGMA
    tr, va = (rows5('train'), rows5('val')) if a.v5 else (rows('train', a.labels), rows('val', a.labels))
    if a.limit:
        tr, va = tr[:a.limit], va[:max(16, a.limit // 5)]
    gpu_lock()
    dev = torch.device('cuda')
    net = (KPNet5(stride=a.stride, pretrained=True) if a.v5 else KPNet(stride=a.stride)).to(dev)
    if a.v5:   # 8.3절: 인코더 1e-4, 디코더 1e-3
        enc = set(id(p) for p in net.enc.parameters())
        opt = torch.optim.AdamW([{'params': [p for p in net.parameters() if id(p) in enc], 'lr': 1e-4},
                                 {'params': [p for p in net.parameters() if id(p) not in enc], 'lr': 1e-3}], weight_decay=1e-4)
    else:
        opt = torch.optim.AdamW(net.parameters(), lr=1e-3, weight_decay=1e-4)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, a.epochs)
    dl = torch.utils.data.DataLoader(DS(tr, True, a.stride, a.aug3, sigma), batch_size=16, shuffle=True, num_workers=0, drop_last=True)
    dv = torch.utils.data.DataLoader(DS(va, False, a.stride, sigma=sigma), batch_size=16, shuffle=False, num_workers=0)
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
            torch.save({'state': net.state_dict(), 'epoch': ep, 'val_loss': v, 'stride': a.stride, 'sigma': sigma, **({'arch': 'r18'} if a.v5 else {})}, out / 'best.pt')
            rec['best'] = True
        with (out / 'log.jsonl').open('a', encoding='utf-8') as f:
            f.write(json.dumps(rec) + '\n')
        print(json.dumps(rec), flush=True)


if __name__ == '__main__':
    main()
