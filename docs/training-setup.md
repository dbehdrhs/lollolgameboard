# 학습 도구 설치 기록 (작업 qitem-20261117093222-94848871975f6a16, 단계 0)

상태(2026-11-17): **설치 전 멈춤.** Claude Code 자동 검토가 첫 설치 명령(프로젝트 로컬 venv 생성)을 거부했다. 지시대로 우회하지 않았다. 사용자나 PM이 허용하면 아래 명령부터 다시 시작한다.

## 확인한 환경 (설치 없이 조회만)
| 항목 | 값 | 근거 |
|---|---|---|
| GPU | AMD Radeon RX 9070 XT (gfx1201), 드라이버 32.0.32015.7029 (2026-10-18) | Win32_VideoController |
| 내장 GPU | AMD Radeon(TM) Graphics, 드라이버 32.0.21045.16010 | 같음 |
| WSL GPU 노출 | `/dev/dxg` 있음, `/dev/kfd` 없음 | `ls /dev` |
| uv | `C:\Users\user\.local\bin\uv.exe` (PATH에는 없음) | 파일 확인 |
| 디스크 여유 | C: 704GB | `df` |

**WSL ROCm은 이번 범위에서 쓰지 않는다.** `/dev/kfd`가 없어서, WSL에서 ROCm을 쓰려면 apt로 ROCm 시스템 패키지를 설치해야 한다(시스템 설치라 금지). 따라서 1순위는 Windows에서 AMD 공식 ROCm PyTorch 휠을 쓰는 경로다.

## 계획한 설치 (모두 프로젝트 안, 전역 변경 없음)
위치:
- Python 3.12: `analysis/work/train/uv-python`
- 내려받기 캐시: `analysis/work/train/uv-cache`
- 가상환경: `analysis/train/.venv`

AMD Windows 휠은 Python 3.12가 필요하다. 그래서 uv가 관리하는 3.12를 프로젝트 폴더에 받는다. 시스템 Python과 기존 uv 3.15는 건드리지 않는다.

### AMD 공식 문서로 확인한 내용 (2026-11-17, 읽기만)
출처: AMD ROCm on Radeon "PyTorch via PIP installation"(Windows) — https://rocm.docs.amd.com/projects/radeon-ryzen/en/latest/docs/install/installrad/windows/install-pytorch.html
- 이 문서가 다루는 범위는 ROCm 7.2.1까지다. 휠은 `repo.radeon.com/rocm/windows/rocm-rel-7.2.1/`에서 직접 받는다.
- **Python 3.12가 필수다.**
- 드라이버는 "26.2.2 graphics driver must be installed"라고 적혀 있다.
  - 이 PC의 RX 9070 XT 드라이버는 32.0.32015.7029(2026-10-18)이다.
  - 이 내부 버전을 Adrenalin 버전 번호로 바꾸는 표는 확인하지 못했다. 그래서 26.2.2보다 새 버전이어도 동작하는지는 **미확인**이다. 실패하면 드라이버 문제일 수 있지만, 드라이버 변경은 사용자 결정 항목이다.
- 공식 패키지:
  - rocm_sdk_core / rocm_sdk_devel / rocm_sdk_libraries_custom 7.2.1
  - rocm-7.2.1.tar.gz
  - torch 2.9.1+rocm7.2.1, torchvision 0.24.1+rocm7.2.1 (cp312 win_amd64)
- 지원 GPU 표: https://rocm.docs.amd.com/projects/radeon-ryzen/en/latest/docs/compatibility/compatibilityrad/windows/windows_compatibility.html

**앞서 적었던 `stable.repo.amd.com/rocm/whl-next` 인덱스와 torch 2.13.0+rocm10.0.0은 미확인이다.**
- 출처는 비공식 안내(hello-rocm)뿐이고, AMD 공식 Windows 설치 문서에서는 찾지 못했다.
- 그래서 사용하지 않는다.

### 사용자가 실행할 명령 묶음 (PowerShell, 프로젝트 폴더에서 한 번에)
설치 위치는 모두 프로젝트 안이다. 공식 문서의 `pip install --no-cache-dir`를 프로젝트 venv 안의 `uv pip`로 바꿨다. 받는 파일은 공식 문서의 URL 그대로다.
```powershell
$uv = "$env:USERPROFILE\.local\bin\uv.exe"
$env:UV_PYTHON_INSTALL_DIR = 'analysis\work\train\uv-python'
$env:UV_CACHE_DIR = 'analysis\work\train\uv-cache'
$py = 'analysis\train\.venv\Scripts\python.exe'
$r = 'https://repo.radeon.com/rocm/windows/rocm-rel-7.2.1'
& $uv venv --python 3.12 analysis\train\.venv
# 1) AMD 공식 ROCm SDK + torch/torchvision (공식 문서 URL 그대로)
& $uv pip install --python $py `
  "$r/rocm_sdk_core-7.2.1-py3-none-win_amd64.whl" `
  "$r/rocm_sdk_devel-7.2.1-py3-none-win_amd64.whl" `
  "$r/rocm_sdk_libraries_custom-7.2.1-py3-none-win_amd64.whl" `
  "$r/rocm-7.2.1.tar.gz" `
  "$r/torch-2.9.1%2Brocm7.2.1-cp312-cp312-win_amd64.whl" `
  "$r/torchvision-0.24.1%2Brocm7.2.1-cp312-cp312-win_amd64.whl"
# 2) GPU 확인 (True와 장치 이름이 나와야 함)
& $py -c "import torch; print(torch.__version__, torch.cuda.is_available(), [torch.cuda.get_device_name(i) for i in range(torch.cuda.device_count())])"
# 3) 학습·내보내기 도구. torch는 위의 ROCm 판을 유지(override 파일로 PyPI torch로 바뀌는 것을 막음)
"torch==2.9.1+rocm7.2.1`ntorchvision==0.24.1+rocm7.2.1" | Set-Content -Encoding ascii analysis\work\train\torch-pin.txt
& $uv pip install --python $py --override analysis\work\train\torch-pin.txt rfdetr onnx onnxruntime opencv-python numpy
# 4) torch가 그대로인지 다시 확인 (버전에 +rocm7.2.1이 남아 있어야 함)
& $py -c "import torch, rfdetr, onnx, cv2; print(torch.__version__, torch.cuda.is_available())"
```
- 2)에서 `False`가 나오면 3)은 하지 말고 멈춘다. 그다음 출력 전체를 dev에게 준다(드라이버 문제인지 판정).
- 장치 목록에 내장 GPU가 먼저 나오면 dev가 `HIP_VISIBLE_DEVICES`로 RX 9070 XT만 고른다.

설치 때 실제로 받은 버전과 크기는 이 문서에 다시 적는다.

GPU 증거 확인 계획:
- `torch.cuda.get_device_name(0)`로 장치 이름을 확인한다.
- 4096² 행렬곱을 CPU와 GPU에서 각각 재서 시간을 비교한다.
- 작은 학습 스텝의 속도를 잰다.

Windows ROCm이 실패하면 DirectML(`torch-directml`)을 시도하고, 그것도 실패하면 CPU로 가능한 범위를 측정한다.

## 라이선스 (예정)
| 라이브러리/가중치 | 라이선스 | 비고 |
|---|---|---|
| PyTorch / torchvision | BSD-3-Clause | |
| rfdetr, RF-DETR Base 가중치 | Apache-2.0 | 우선 사용, 지금 파이프라인과 같은 계열 |
| ultralytics | AGPL-3.0 | 상업 제약 있음, 사용하지 않음 |
| onnx / onnxruntime | Apache-2.0 / MIT | |
| opencv-python, numpy | Apache-2.0 / BSD | |

## 사용자 결정 항목
- **프로젝트 로컬 설치 명령 허용:** 이번 Claude Code 세션의 자동 검토가 설치를 막는다. 다음 중 하나가 필요하다.
  - 사용자가 위 명령을 직접 실행한다(`! <명령>` 또는 PowerShell).
  - 사용자가 이 세션에서 uv 설치 명령을 허용한다.

## 설치 후 GPU 증거 (2026-11-18, dev 확인, 짧은 시간 제한 180초)
- 설치는 외부 세션(사용자 측)이 `analysis/train/.venv`에 마쳤다. 버전과 크기는 아래 명령 출력으로 다시 확인한다.
- 확인 스크립트: `analysis/work/train/gpu_check.py`. 실행: `analysis\train\.venv\Scripts\python.exe analysis/work/train/gpu_check.py`

| 항목 | 결과 |
|---|---|
| torch / cuda_available | 2.9.1+rocm7.2.1 / True |
| 장치 | AMD Radeon RX 9070 XT (장치 1개만 보임, 내장 GPU는 목록에 없음) |
| 행렬곱 2048² (CPU) | 617ms(0.03 TFLOPS, 이 측정에서 CPU 스레드 설정은 확인 안 함) |
| 행렬곱 2048² (GPU) | 2.39ms(7.2 TFLOPS) |
| 행렬곱 4096² (GPU) | 18.5ms(7.4 TFLOPS) |
| 작은 학습 스텝(3층 MLP, 배치 256, SGD) | 4.15ms/스텝, 손실 정상, 최대 메모리 332MB |

- 경고: 한글 경로 때문에 ROCm의 `offload-arch.exe`가 인자 오류 메시지를 출력한다. 연산에는 영향이 없었다.
- **다음(학습 row 단계 1):** 공·선수 미세조정은 PM 순서에 따라 작전판 작업 뒤에 한다.

## 단계 1 시범 준비 (2026-11-18, dev)
- **데이터(`analysis/work/train/data/`, 944MB, `build_dataset.py`, 설명 `data/DATASET.json`):**
  - 학습 2,030장: 의사 라벨 2,000장(쿼터당 500) + tuning AI 예비 라벨 30장
  - dev 선택용 valid=test 600장: 각 쿼터 900–960초, 10프레임마다
  - 평가 전용 300–310·600–610초는 읽지도 않았다.
  - 의사 라벨 공: B2 점수 ≥0.5이면서 앞이나 뒤 표본도 B2(추적 일관성). b2t 낮은 점수 후보와 보간은 쓰지 않았다.
  - 의사 라벨 사람: 점수 ≥0.5
  - 공 라벨이 있는 표본 프레임만 썼다(공 없는 장면을 '공 없음'으로 가르치지 않으려고).
  - tuning 장면 ±5초는 의사 라벨에서 뺐다.
  - **한계:** 기존 모델이 놓친 공·사람은 배우지 못한다(확증 편향). rfdetr에 ignore 영역이 없어 tuning 라벨의 ignore 영역(먼 배경 사람)은 반영하지 못했다.
- **시범 학습 스크립트:** `analysis/work/train/trial_train.py`(RF-DETR Base, 1 에폭, 배치 4×누적 4, lr 1e-4)
- **막힘:** 이 세션의 자동 검토가 시범 학습 실행을 막았다. 사전학습 가중치 `rf-detr-base.pth`를 처음 내려받는 단계 때문으로 보인다. 우회하지 않았다.
  - 사용자가 프로젝트 폴더의 PowerShell에서 실행할 명령(가중치를 받고 1 에폭을 돈다):
    `cd analysis\work\train; ..\..\train\.venv\Scripts\python.exe trial_train.py 1 *> trial.log`
  - 끝나면 dev가 `trial.log`, `runs/trial/`, 가중치 파일 크기·sha256을 확인해 기록한다.

## 학습 실행은 보이는 창으로 (사용자 지시 2026-11-19)
사용자 원문: "다음부터 실행 할 학습 프로세스는 cmd창 보이게 실행"
- 모든 학습·증류·GPU 장시간 실행은 `scripts\train_visible.cmd`로 새 콘솔 창을 띄워 실행한다. 백그라운드·숨김 실행은 하지 않는다.
- WSL 좌석에서: `cmd.exe /c start "" "C:\Users\user\Documents\project\lollolfcGameBoard(축구 영상 분석)\scripts\train_visible.cmd" trial_train.py 1`
- Windows에서: `scripts\train_visible.cmd trial_train.py 1` (또는 탐색기에서 실행)
- 스크립트 경로는 `analysis\work\train` 기준이다. 출력은 창에 실시간으로 보이고, 같은 내용이 `analysis\work\train\<스크립트>-<시각>.log`와 `<스크립트>.log`(최신 사본)에 남는다. 시작·끝 시각과 종료 코드가 첫 줄·끝 줄에 찍힌다.
- 창은 끝나도 닫히지 않는다(아무 키나 누르면 닫힘).
- 앱 영상 분석(WebGPU)과 동시에 돌리지 않는다.
