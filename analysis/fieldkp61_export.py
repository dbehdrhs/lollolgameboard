"""#61 ONNX 내보내기(0.4절 처리 시간용): analysis/work/issue61/run/best.pt → analysis/models/fieldkp61/model.onnx(입력 1×3×360×640). CPU로 한다.

  analysis/train/.venv/Scripts/python.exe -m analysis.fieldkp61_export
"""
import torch

from analysis.fieldkp61_train import KPNet, D, ROOT, W, H

import sys
RUN = sys.argv[1] if len(sys.argv) > 1 else 'run'
OUT = ROOT / ('analysis/models/fieldkp61/model.onnx' if RUN == 'run' else f'analysis/models/fieldkp61/model-{RUN}.onnx')

if __name__ == '__main__':
    ck = torch.load(D / RUN / 'best.pt', map_location='cpu')
    net = KPNet(stride=ck.get('stride', 4))
    net.load_state_dict(ck['state'])
    net.eval()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    torch.onnx.export(net, torch.zeros(1, 3, H, W), str(OUT), input_names=['image'], output_names=['heatmaps'], opset_version=17, dynamo=False)
    print(OUT, OUT.stat().st_size)
