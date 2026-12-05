"""#61 ONNX 내보내기(0.4절 처리 시간용): analysis/work/issue61/<run>/best.pt → analysis/models/fieldkp61/model[-<run>].onnx(입력 1×3×360×640). CPU로 한다.

  analysis/train/.venv/Scripts/python.exe -m analysis.fieldkp61_export [run]
  analysis/train/.venv/Scripts/python.exe -m analysis.fieldkp61_export r18s2-random 2   → 5판 학습 전 시간 재기(8.3절, 무작위 가중치, 열지도 stride 2 또는 4)
"""
import sys

import torch

from analysis.fieldkp61_train import KPNet5, D, ROOT, W, H, load_net

RUN = sys.argv[1] if len(sys.argv) > 1 else 'run'
OUT = ROOT / ('analysis/models/fieldkp61/model.onnx' if RUN == 'run' else f'analysis/models/fieldkp61/model-{RUN}.onnx')

if __name__ == '__main__':
    if RUN.endswith('-random'):
        torch.manual_seed(61)
        net = KPNet5(stride=int(sys.argv[2])).eval()
    else:
        net = load_net(torch.load(D / RUN / 'best.pt', map_location='cpu'))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    torch.onnx.export(net, torch.zeros(1, 3, H, W), str(OUT), input_names=['image'], output_names=['heatmaps'], opset_version=17, dynamo=False)
    print(OUT, OUT.stat().st_size)
