# 최소 검출 실험 승인안 (단일안: RF-DETR Base + ONNX Runtime Web)

- 작성: `dev-developer@lollolfc`, 2026-11-15. 작업 `qitem-20261115053718-fd7737246b5e6018`(0c). 이전 판: 0b `qitem-20261115053207-b0e8f2d9`
- 근거 보고: [영상 분석 0단계 보고](vision-developer-report.md)
- 상태: **승인 요청안이다. 아래 파일은 아직 하나도 내려받거나 설치하지 않았다.** 값은 2026-11-15 공식 페이지·API를 읽기만 해서 확인했고, 확인하지 못한 값은 [미확인]으로 둔다.
- 이 실험이 답하는 질문: 사전학습 공개 모델이 이 영상에서 사람과 공을 **영상 좌표(px)**로 얼마나 찾고 놓치는가. 경기장 좌표, 발 접점, 팀 구분, 정확도 달성은 범위가 아니다.

## 1. 사용자에게 묻는 것

**승인 또는 거절 하나.**
- 내용: 아래 2절의 파일 6개, 합계 **137,468,018 바이트**(약 131MiB)를 프로젝트의 `analysis/models/`에 내려받아, 이미 설치된 Chrome에서 외부 네트워크를 막고 실행한다.
- 시스템 설치, pip/npm install, 계정, 결제, 외부 업로드는 없다.
- 거절하면 검출 실험은 하지 않는다. 0단계 무설치 도구(프레임·PTS·스키마·보정 수학)만 유지한다.

### 승인이 필요한 근거 (현행 지침 인용)
- `CLAUDE.md` 5행: "기존 사용자 변경/다른 프로젝트를 보존하며 설치·계정/권한 변경·배포·과금·Git 변경은 하지 않는다."
- `AGENTS.md` 5행: "새 설치·계정/권한 변경·외부 배포·과금·Git 변경은 승인 범위에 포함되지 않는다." 13행: "Git 초기화·커밋·push, 추가 도구 설치, 계정·인증 변경, 외부 배포·과금은 현재 구성 작업에 포함되지 않는다."
- `docs/project-brief.md` 10행: "새 설치·계정/권한·배포·과금·Git 변경은 하지 않는다."
- `docs/vision-first-implementation-plan.md` 33행: "설치와 모델 다운로드는 승인 범위 밖이다. … **사용자가 설치를 승인해야** 검출 단계를 진행할 수 있다."

외부 파일을 받아 실행하는 것은 위 조항의 설치·외부 다운로드에 해당하므로 사용자 승인 없이 진행하지 않는다.

## 2. 자산 명세 (합계 137,468,018 B)

| # | 자산 | 고정점 | 공식 출처 | 파일 | 크기(B) | SHA-256 | 라이선스 |
|---|---|---|---|---|---:|---|---|
| 1 | ONNX Runtime Web, WebGPU 진입 모듈 | npm `onnxruntime-web` **1.31.1** | https://registry.npmjs.org/onnxruntime-web/-/onnxruntime-web-1.31.1.tgz 안 `package/dist/` | `ort.webgpu.bundle.min.mjs` | 122,491 | `c90275ffcd0e74e8929f527840ce9339399bfd45f11a74887e4b81a893907b70` | MIT (npm 메타데이터, github.com/microsoft/onnxruntime LICENSE) |
| 2 | 〃 WebGPU용 WASM 본체 | 1.31.1 | 〃 | `ort-wasm-simd-threaded.jsep.wasm` | 29,520,971 | `5ab8361783822d02a57d1e97cf2514bceb451a628f2b29ae0d7b6e618201ff8f` | MIT |
| 3 | 〃 WASM 로더 | 1.31.1 | 〃 | `ort-wasm-simd-threaded.jsep.mjs` | 47,250 | `7838b4b2e77d6f1a739cd0de800e7f18a089328b365e6af4d416a88a94fd7fd3` | MIT |
| 4 | RF-DETR Base (COCO) ONNX fp32 | HF `onnx-community/rfdetr_base-ONNX` commit `7b18fa82ba7b1d6bc9446518cf2cc1d991097a3f` | https://huggingface.co/onnx-community/rfdetr_base-ONNX/resolve/7b18fa82ba7b1d6bc9446518cf2cc1d991097a3f/onnx/model.onnx | `model.onnx` | 107,773,649 | `48b9502c04be895713efc0579c8904e69a97b3e03413a2f5aab1bdecda7e36ff` | Apache-2.0 (변환 저장소 README·API 표기, 원 코드 github.com/roboflow/rf-detr LICENSE) |
| 5 | 〃 모델 설정 | 같은 commit | …/resolve/7b18fa8…/config.json | `config.json` | 3,213 | [미확인: LFS 아님, 공식 SHA-256 미제공] | 〃 |
| 6 | 〃 전처리 설정 | 같은 commit | …/resolve/7b18fa8…/preprocessor_config.json | `preprocessor_config.json` | 444 | [미확인: 〃] | 〃 |

- 런타임 3개 = 29,690,712 B, 모델·설정 3개 = 107,777,306 B.
- 1–3번 크기와 SHA-256은 jsDelivr의 npm 1.31.1 파일 목록에서 읽었다(base64를 16진수로 변환).
- npm 패키지 전체: 압축 해제 시 150,622,959 B, 511개 파일, `integrity` sha512 `5GeH+bWQ+HxM10z7erGlsWqryrwMbSvm/1tkIsKTT48g0fI19VXVVC435t4t7VsPdSQeS7NmuZPXrQ73k82URw==`. tgz 압축 크기는 [미확인].
- ~~WebGPU 실행 공급자는 `ort-wasm-simd-threaded.jsep.wasm`을 쓴다(onnxruntime.ai 배포 문서).~~ **정정(2단계 실행 결과)**: 1.31.1 `ort.webgpu.bundle`은 실제로 `ort-wasm-simd-threaded.asyncify.mjs/.wasm`을 요구한다. jsep 파일로는 WebGPU가 동작하지 않았다(`webgpuInit is not a function`). asyncify 2개는 사용자 추가 승인(05:51Z) 후 받았다. 상세는 [실험 1](vision-detection-experiment-1.md) 5절.

### RF-DETR 설정 (공식 파일 읽음, commit 7b18fa8)
- `preprocessor_config.json`:
  - `RTDetrImageProcessor`, `do_resize`: true, 크기 **560x560**(높이·너비 고정, `do_pad`: false → 1280x720을 비율 무시하고 늘려 맞춤), `resample`: 2
  - `do_rescale`: true, 1/255
  - `do_normalize`: **false**. `image_mean` [0.485,0.456,0.406]과 `image_std` [0.229,0.224,0.225] 값은 적혀 있지만 적용 안 함으로 설정돼 있다. 정규화가 ONNX 그래프 안에 들어 있는지는 [미확인]이며, 로드 후 같은 프레임으로 두 방식을 비교해 확인한다.
- `config.json`:
  - `model_type` `rf_detr`, `id2label` 80개, COCO 1..90 번호 체계(빈 번호 12, 26, 29, 30, 45, 66, 68, 69, 71, 83; 0번 없음)
  - **person = 1, sports ball = 37**
  - 입력 크기·쿼리 수·출력 필드는 설정에 없다.
- 출력 형식(로짓·박스 텐서 이름, 박스 좌표계, 로짓 차원 수): **[미확인]**. 파일을 받은 뒤 `session.inputNames/outputNames`와 텐서 모양으로 확인하고 결과 보고에 적는다.

### 검토 후 제외
- D-FINE Small (`onnx-community/dfine_s_coco-ONNX`): 원 모델은 Apache-2.0이지만, ONNX 변환 저장소 자체에 라이선스 표기가 없어 제외했다.
- Ultralytics YOLO: AGPL-3.0.
- transformers.js: 실행 중 모델을 자동으로 받을 수 있어 제외. 전처리·후처리는 직접 작성한다.

## 3. 저장, 받는 방법, 추가 다운로드, 실행, 제거

- **저장 위치**: `analysis/models/onnxruntime-web-1.31.1/`(1–3번), `analysis/models/rfdetr_base-7b18fa8/`(4–6번). 원본 `video/`와 분리한다. 폴더마다 URL·크기·SHA-256을 적은 `SOURCE.json`을 둔다.
- **받는 방법(승인 후)**:
  - 고정 URL에서 `curl`로 받고 크기·SHA-256을 대조한다. 다르면 즉시 삭제하고 중단한다.
  - 런타임은 npm tgz를 받아 sha512 integrity를 검증한 뒤 3개 파일만 꺼내고 tgz는 지운다(npm install 아님).
- **추가로 받는 것**:
  - wasm은 `env.wasm.wasmPaths`를 로컬 폴더로 지정해 CDN 호출을 없앤다.
  - 모델에 외부 데이터 파일(.onnx_data)은 저장소 목록에 없다. 로드 시 다시 확인한다.
  - 실행 중에는 Chrome을 `--host-resolver-rules="MAP * ~NOTFOUND, EXCLUDE 127.0.0.1"`로 띄워 외부 호스트를 차단하고, CDP Network 로그에서 외부 요청 0건을 기록한다.
- **실행(승인 후 구현)**:
  - 기존 `scripts/analysis_probe.py` 방식을 그대로 쓴다(고유 임시 프로필, 127.0.0.1, 평가 구간 거부).
  - 분석 전용 정적 경로(`/analysis/models/`)를 읽기 전용으로 추가한다. 앱 서버는 건드리지 않는다.
  - 결과는 `analysis/work/detect/`에 저장한다.
- **제거**: 위 두 폴더를 삭제한다. 시스템·레지스트리·기본 브라우저 프로필 변경은 없다.

## 4. 실험의 한계 (성공 보장 아님)
- **런타임 호환 미실측**: RF-DETR ONNX의 연산자가 ORT WebGPU에서 모두 돌아가는지 [미확인]이다. 일부가 CPU(wasm)로 넘어가거나 실패할 수 있다. 실패하면 정확한 오류와 함께 보고하고, 다른 경로는 별도 승인으로 올린다.
- **정확도 미실측**: 이 영상에서의 검출률을 보장하지 않는다.
- **축소 배율**: 입력은 560x560이고, 1280x720을 늘려 맞추므로 가로 x0.4375, 세로 x0.778가 된다(0단계 실측 크기 기준).

  | 대상 (원본 실측) | 전체 프레임 → 560x560 | 2x2 타일(640x360 → 560x560: 가로 x0.875, 세로 x1.556) |
  |---|---|---|
  | 먼 공 약 4–5px | 가로 약 1.8–2.2px, 세로 약 3.1–3.9px | 가로 약 3.5–4.4px, 세로 약 6.2–7.8px |
  | 중거리 공 약 9–10px | 가로 약 3.9–4.4px, 세로 약 7.0–7.8px | 가로 약 7.9–8.8px, 세로 약 14–16px |
  | 먼 선수 키 약 30px | 키 약 23px | 키 약 47px |
  | 가까운 선수 키 약 170px | 키 약 132px | 키 약 265px(타일 경계에서 잘릴 수 있음) |

  전체 프레임 입력에서 먼 공은 2px 안팎이라 놓칠 가능성이 높다. 타일 입력은 가로세로 비율 왜곡이 커지고 타일 경계에서 대상이 잘린다. 둘 다 측정한다.
- **역할 구분은 사람이 지정**: 모델은 person/sports ball 후보만 낸다. 선수·골키퍼·심판·기타 구분은 사람이 기준 프레임에서 지정하고 추적으로 유지한다.
- 경기장 좌표, 발 접점, 공의 지면/공중 판정은 이 실험에서 나오지 않는다(null/uncertain).

## 5. baseline 계획: 검출 후보와 경기 참가자·확정 공 분리

| 단계 | 내용 | 기록 필드 | 주장하지 않는 것 |
|---|---|---|---|
| D1 모델 후보 | 출력 중 person(1), sports ball(37)만, 임계값 적용 전 원값 포함 | `candidates[]`: `raw_class`, `score`, `bbox_px`(원본 1280x720로 역변환), `model_id`, `input_mode`(full/tile) | 경기 참가자 여부, 공 확정 |
| D2 화면 고정 요소 | 촬영 시계·워터마크 영역을 무시 영역으로 표시(제거 아님) | `in_ignore_region` | — |
| R1 역할 지정 | 사람이 기준 프레임에서 player / goalkeeper / referee / other(벤치·관중·대기)를 지정하고 추적으로 유지. 미지정은 `unknown`. baseline에서는 자동 분류 없음 | `role`, `role_source`(human/propagated/none) | 자동 역할 분류 성능 |
| B1 공 후보 | sports ball 후보 전부 | `ball_candidates[]` | 진짜 공 여부 |
| B2 공 선택 | 프레임당 최대 1개를 점수와 앞뒤 연속성으로 선택, `auto-unverified` | `ball_selected`, `selection_rule` | 지면/공중(`support_state`=uncertain) |

- `analysis/predictions.py` 형식으로 낼 때는 R1에서 역할을 지정한 객체만 `class=player/referee`로 낸다.
- `footpoint_px`는 null로 둔다. bbox 하단으로 채우지 않는다.
- **평가(정답은 reviewer 소유, 같은 디코드 PTS, 개발은 사전 열람 안 함)**:
  - 사람 검출: 분모는 visible/partial 사람 GT 전체이고 역할별로도 나눠 센다. bbox IoU ≥0.5 또는 reviewer 관문으로 맞춘다. TP/FN/FP, recall, precision, 임계값별 곡선을 낸다. GT에 없는 실제 사람(펜스 밖 등) FP는 따로 센다.
  - 선수 지표: GT player의 visible/partial만 분모로 쓴다. 역할 지정 오류는 검출 실패와 따로 센다.
  - 공: B1 후보 recall/FP와 B2 선택 결과를 따로 낸다. 매칭 관문은 12px(계약 초안), 분모는 중심이 확실한 visible/partial 공이다.
  - 분할: 사람 bbox 높이 <40 / 40–120 / >120px, 빠른 팬(≥40px/0.2s, 표본 쌍의 11–18%), 흐린 프레임, 컷 인접 프레임.
  - 시간: 디코드·전처리·추론·후처리·저장을 프레임당 단계별로 잰다. 첫 실행(컴파일·워밍업)은 따로 기록한다. RX 9070 XT, Chrome 157 WebGPU, 입력 방식도 함께 적는다.
- **구간**: 1Q [40,50)초(250프레임, 튜닝 범위, 0.2초 표본에서 컷 없음), 또는 reviewer가 공개한 튜닝 프레임. validation/holdout은 열지 않는다.

## 6. 이번에 하지 않은 것
- 다운로드, 설치, pip/npm install, 외부 업로드를 하지 않았다. 코드 변경도 없다.
- 공식 페이지·API(npm registry, jsDelivr 목록, Hugging Face API·raw 설정 파일, GitHub license API, onnxruntime.ai 문서)를 읽기만 했다.
