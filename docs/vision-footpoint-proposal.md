# 발 접점 모델 승인안 (단일안: DWPose-l 384 ONNX)

- 작성: `dev-developer@lollolfc`, 2026-11-15. 작업 `qitem-20261115094314-97cfc8ae`(A)
- 상태: **승인 요청안이다. 아무것도 내려받거나 설치하지 않았다.** 값은 2026-11-15 공식 페이지·API를 읽기만 해서 확인했다. 확인하지 못한 값은 [미확인]이다.
- 목적: 평가 계약의 선수 위치는 "지면에 닿은 발 접점"이다. bbox 하단으로 대체하지 않는다. 발 키포인트(발목, 엄지·새끼발가락, 뒤꿈치)로 발 위치 후보를 만들고 "양발 뜸" 판정의 근거를 얻는다.

## 1. 사용자에게 묻는 것

**승인 또는 거절 하나.**
- 내용: 아래 파일 1개(**134,399,116 바이트**, 약 128MiB)를 `analysis/models/dwpose-l384-1a71441/`에 받는다. 이미 승인·설치된 onnxruntime-web 1.31.1(WebGPU)과 Chrome으로, 외부 네트워크를 막고 로컬에서 실행한다.
- 추가 런타임 파일, 설치, 계정, 결제, 외부 업로드는 없다. 사람 검출은 기존 RF-DETR 결과를 쓰므로 DWPose의 검출기(yolox_l.onnx)는 받지 않는다.
- **함께 판단할 것(라이선스)**: 모델 저장소·코드는 Apache-2.0이다. 그러나 학습 데이터인 COCO-WholeBody 주석은 CC BY-NC 4.0(비상업)이고 이미지는 Flickr 이용 약관을 따른다. 이 가중치를 상업 서비스에 쓸 때의 영향은 개발 담당이 판단할 수 없다. 이번 실험은 로컬 시험이다. 서비스 배포 전 별도 확인이 필요하다.
- 거절하면 발 접점은 계속 null이다. 선수 위치는 영상상 bbox 후보까지만 낸다.

### 승인이 필요한 근거 (현행 지침)
- `CLAUDE.md` 5행: "…설치·계정/권한 변경·배포·과금·Git 변경은 하지 않는다."
- `AGENTS.md` 5행: "새 설치·계정/권한 변경·외부 배포·과금·Git 변경은 승인 범위에 포함되지 않는다." 13행: "…추가 도구 설치, 계정·인증 변경, 외부 배포·과금은 현재 구성 작업에 포함되지 않는다."
- `docs/project-brief.md` 10행: "새 설치·계정/권한·배포·과금·Git 변경은 하지 않는다."
- `docs/vision-first-implementation-plan.md` 33행: "설치와 모델 다운로드는 승인 범위 밖이다."
- 이전 승인은 RF-DETR Base와 ORT-web 파일 8개에 한정됐다. 새 모델 파일은 별도 승인이 필요하다.

## 2. 자산 명세

| 항목 | 값 |
|---|---|
| 모델 | DWPose-l (RTMPose-l 증류, COCO-WholeBody 133 키포인트), 입력 384 계열 |
| 저장소 | https://huggingface.co/yzd-v/DWPose. 공식 README가 직접 안내한다: "We upload all DWPose models to huggingface" → `huggingface.co/yzd-v/DWPose/tree/main` |
| 고정점 | commit `1a7144101628d69ee7a3768d1ee3a094070dc388` (최종 수정 2023-08-22) |
| URL | https://huggingface.co/yzd-v/DWPose/resolve/1a7144101628d69ee7a3768d1ee3a094070dc388/dw-ll_ucoco_384.onnx |
| 파일·크기 | `dw-ll_ucoco_384.onnx`, 134,399,116 B |
| SHA-256 | `724f4ff2439ed61afb86fb8a1951ec39c6220682803b4a8bd4f598cd913b1843` (HF LFS 메타데이터) |
| 라이선스 | Apache-2.0: HF 저장소 표기, github.com/IDEA-Research/DWPose. 학습 데이터 주석은 CC BY-NC 4.0(위 1절) |
| 저장 위치 | `analysis/models/dwpose-l384-1a71441/` + `SOURCE.json`(URL, 크기, SHA-256, 승인 큐). 원본 영상과 분리 |
| 추가 다운로드 | 없음. 런타임은 기존 `analysis/models/onnxruntime-web-1.31.1/`(asyncify)를 쓴다. 외부 데이터 파일(.onnx_data)은 저장소 목록에 없다. 실행 시 Chrome 외부 호스트 차단과 CDP 네트워크 기록을 유지한다 |
| 받지 않는 것 | 같은 저장소의 `yolox_l.onnx`(검출기), `.pth` 파일들 |

### 입력·전처리·출력 (공식 추론 코드 `ControlNet-v1-1-nightly/annotator/dwpose/onnxpose.py`, onnx 브랜치를 읽음)
- **입력 크기**: 코드는 모델 입력 텐서 모양에서 읽는다(`h, w = session.get_inputs()[0].shape[2:]`). README 표 표기는 "384x288"이다. mmpose 관례상 높이 384 x 너비 288로 보지만, 파일을 받은 뒤 입력 모양으로 확정한다 [미확인].
- **전처리**: 사람 bbox를 1.25배로 넓히고, 입력 비율(너비/높이)에 맞춰 짧은 쪽을 늘린 뒤 회전 없이 affine warp(쌍선형)한다. 채널별 mean `[123.675, 116.28, 103.53]`, std `[58.395, 57.12, 57.375]`를 적용하고 CHW로 바꾼다. 공식 코드는 BGR→RGB 변환이 없어 채널 순서가 모호하다. RGB로 넣고 두 순서를 같은 프레임에서 비교해 확인한다 [미확인].
- **출력**: `simcc_x`, `simcc_y` 두 텐서. 축별 argmax를 `simcc_split_ratio=2.0`으로 나누어 입력 좌표를 얻는다. 점수는 두 축 최대값 중 작은 값이다. 원본 좌표 역변환 식은 공식 코드를 따른다.
- **키포인트 번호** (mmpose `coco_wholebody.py` 원문): 15 left_ankle, 16 right_ankle, **17 left_big_toe, 18 left_small_toe, 19 left_heel, 20 right_big_toe, 21 right_small_toe, 22 right_heel**. 133개 중 이번에 쓰는 것은 15–22(발목+발 8점)이다.

## 3. 쓰는 방법 (승인 후 구현)
1. 프레임마다 RF-DETR full 사람 후보(점수 ≥0.3)를 crop 입력으로 쓴다. 역할 미지정이다.
2. DWPose로 사람마다 발목·발 8점과 점수를 얻는다.
3. 발 접점 후보 규칙(초안, 정답 비교 전 기본값 아님):
   - 발마다 뒤꿈치·발가락 점의 평균을 "발 위치"로 둔다.
   - 점수가 낮은 점은 제외하고, 기준값은 기록한다.
   - 양발이 다 보이면 두 발의 중간과 각 발 위치를 모두 기록한다.
   - **지면 접촉 여부는 한 장으로 판정하지 않는다.** 연속 프레임에서 카메라 움직임을 보정한 발의 영상상 움직임으로 판단한다(정지 = 지지발 후보). 그 전까지 `support_state`는 `uncertain`이다.
4. 출력은 기존 predictions 형식이다. `footpoint_px`는 지지 판정이 된 경우에만 채운다. 발 키포인트 원값은 별도 필드에 둔다.
5. 실행 명령 예: `python3 scripts/analysis_probe.py detect … --pose dwpose-l384-1a71441`. 같은 Chrome headless WebGPU를 쓰고, WebGPU가 실패하면 같은 파일로 wasm(CPU)을 쓴다.
6. 제거: `analysis/models/dwpose-l384-1a71441/` 폴더를 삭제한다.

## 4. 한계 (성공 보장 아님)
- **런타임 호환 미실측**: 이 ONNX가 ORT-web 1.31.1 WebGPU에서 도는지 [미확인]이다. 실패하면 오류와 함께 보고하고 CPU로 대체하거나 중단한다.
- **먼 선수**: 키 약 30–40px 선수는 1.25배로 넓힌 crop 높이가 약 37–50px이다. 입력 높이 384로 늘리면 약 8–10배 확대된다. 원본에서 발 부분은 2–5px 덩어리라(0단계 실측), 확대해도 새 정보가 생기지 않는다. 발가락·뒤꿈치 구분은 신뢰하기 어려울 가능성이 높다.
  - 계약 예비 경보선(선수 접점 중앙값 ≤5px)은 먼 선수에서 달성하지 못할 수 있다.
  - 거리 구간별로 따로 측정하고, 먼 선수는 `uncertain` 비율을 함께 보고한다.
- **처리 비용**: 사람마다 1회 추론이다(프레임당 15–20명). 1회 시간은 측정 전이다. 배치 입력 가능 여부도 [미확인]이다(입력 모양으로 확인).
- **가림·겹침**: 겹친 선수는 다른 사람의 발을 잡을 수 있다. 정답 비교로 확인해야 한다.
- **채널 순서·입력 크기**는 로드 후 확인 전까지 [미확인]이다.

## 5. 이번에 한 일
- 공식 페이지·API를 읽기만 했다: HF 모델 검색 API, `yzd-v/DWPose` 파일 목록·해시, IDEA-Research/DWPose README와 onnx 브랜치 추론 코드, mmpose `coco_wholebody.py`, COCO-WholeBody README.
- 다운로드·설치·코드 변경은 없다.
- 검토 후 제외:
  - ViTPose++ huge ONNX: 크고, 데이터셋별 전문가 구조라 브라우저 실행 부담이 크다.
  - 비공식 개인 변환본(RTMPose 계열 ONNX 다수): 출처가 저자가 아니다.
