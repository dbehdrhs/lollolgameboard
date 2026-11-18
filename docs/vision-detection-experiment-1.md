# 영상 분석 2단계: RF-DETR 최소 검출 실험 1

- 작성: `dev-developer@lollolfc`, 2026-11-15. 작업 `qitem-20261115054047-5747b36b`
- 승인 근거:
  - 사용자 승인 `qitem-20261115054008-fdcef536fe518dcf`: 파일 6개
  - 추가 승인 `qitem-20261115055117-88d77360dacc1fbf`: GPU용 파일 2개
  - 승인안: [최소 검출 실험 승인안](vision-minimal-detection-proposal.md)
- 결과 폴더: `analysis/work/detect/20261115T145923/`. 원결과는 `detections.json`(6.65MB), 그 밖에 predictions 10개(영상 1Q 2개 + reviewer tuning 4쿼터×2), `summary.json`, `run-meta.json`, 오버레이 18장이 있다.
- **정답 비교는 하지 않았다.** 아래 수치는 모델 후보 수·점수·시간이고 recall/precision이 아니다. 정확도는 reviewer의 독립 정답 비교 전까지 주장하지 않는다.
- [관찰] 표기는 AI 에이전트(개발 좌석)가 이미지를 시각 판독한 것이다. 사람 판독이나 정답이 아니다.

## 1. 요약

1. **GPU 실행 성공.** RX 9070 XT에서 headless Chrome 157 WebGPU, onnxruntime-web 1.31.1 asyncify 빌드로 돌렸다.
   - 560x560 1회 추론 중앙값 45.8ms(p95 54.3ms).
   - 2x2 타일 4회 합계 중앙값 181.4ms.
   - 1Q [40,50)초 250프레임과 reviewer tuning 20장을 두 입력 방식으로 처리하는 데 오버레이 포함 총 94.6초가 걸렸다.
2. **CPU 대비**: 같은 프레임에서 CPU(wasm 8스레드)는 1회 약 705–713ms, 단일 스레드는 약 3.4초였다. GPU가 8스레드 CPU보다 약 15배 빠르다.
   - 같은 입력의 상위 점수가 CPU와 GPU에서 소수점 넷째 자리까지 같다(0.89779 대 0.8978). GPU 계산이 CPU와 일치한다는 근거다.
3. **외부 요청 0건**:
   - CDP 네트워크 기록 기준 요청 37개가 모두 `http://127.0.0.1:8766`, `data:`, `blob:`이었다.
   - Chrome은 `--host-resolver-rules`로 외부 호스트를 차단한 상태였다.
4. **사람 후보 [관찰]**:
   - 프레임당 점수 ≥0.5 사람 후보 중앙값은 full 15개, tile 20개다.
   - tile에서 키 40px 미만 후보가 크게 늘었다(full 544개 → tile 1,552개, 250프레임 누적).
   - 오버레이를 보면 tile이 먼 쪽 선수와 왼쪽 골키퍼를 더 잡는다. 두 방식 모두 먼 쪽 일부를 놓치는 것으로 보인다.
5. **공 후보**:
   - 점수 ≥0.3 공 후보가 있는 프레임은 250장 중 full 39장, tile 87장이다.
   - 상위 후보 두 곳을 확대해 보니 실제 공으로 보였다 [관찰]. 지름 약 10–14px인 가까운·중거리 공이었다.
   - 공이 없는 프레임과 먼 공의 검출률은 정답 없이 알 수 없다.
6. **역할·경기장 좌표 없음**:
   - 사람 후보는 `class=person`, `role=unknown`이다.
   - `footpoint_px`는 null이고, 공은 `support_state=uncertain`, `field_xy` 없음이다.

## 2. 다운로드 기록 (승인 파일만)

| 파일 | 출처 | 바이트 | SHA-256 | 결과 |
|---|---|---:|---|---|
| ort.webgpu.bundle.min.mjs | npm tgz 1.31.1 | 122,491 | c90275ff…907b70 | 일치 |
| ort-wasm-simd-threaded.jsep.wasm | npm tgz 1.31.1 | 29,520,971 | 5ab83617…01ff8f | 일치 |
| ort-wasm-simd-threaded.jsep.mjs | npm tgz 1.31.1 | 47,250 | 7838b4b2…7fd7fd3 | 일치 |
| model.onnx (RF-DETR Base) | HF onnx-community/rfdetr_base-ONNX @7b18fa8 | 107,773,649 | 48b9502c…7e36ff | 일치 |
| config.json | 〃 | 3,213 | 246ba9f5…21faac (수신 후 기록, 공식값 없음) | 크기 일치 |
| preprocessor_config.json | 〃 | 444 | b3bc3a63…4c7adb (수신 후 기록) | 크기 일치 |
| ort-wasm-simd-threaded.asyncify.mjs (추가 승인) | jsDelivr npm 1.31.1 | 53,457 | 59cf7815…47c302 | 일치 |
| ort-wasm-simd-threaded.asyncify.wasm (추가 승인) | jsDelivr npm 1.31.1 | 28,747,738 | ca319e95…2944ec | 일치 |

- npm tgz(34,586,352 B)는 sha512 integrity 일치를 확인했다. 3개 파일만 꺼내고 tgz는 삭제했다. 패키지 안에 LICENSE 파일은 없었다(라이선스는 npm 메타데이터 MIT).
- asyncify 2개는 "두 개만" 승인 범위에 맞춰 tgz가 아니라 jsDelivr 개별 파일로 받았다.
- 전체 해시는 `analysis/models/*/SOURCE.json`에 있다. 저장 위치는 `analysis/models/onnxruntime-web-1.31.1/`(5개 파일), `analysis/models/rfdetr_base-7b18fa8/`(3개 파일)이다.
- 그 밖의 다운로드·설치·pip/npm install은 없었다.

## 3. 로드 결과

- 입력 `pixel_values` float32 [batch,3,height,width]. 출력 `pred_boxes` [batch,300,4], `logits` [batch,300,91].
  - 클래스 차원이 91이라 COCO id(person=1, sports ball=37)로 바로 인덱싱했다.
  - 박스는 정규화 cx,cy,w,h로 해석했다. 오버레이에서 박스가 사람 위치와 맞아 이 해석을 확인했다 [관찰].
- 세션 생성 1,788ms, 첫 추론(WebGPU 컴파일 포함) 2,370ms, 두 번째 53ms. `crossOriginIsolated`=true, wasm 스레드 8.
- **그래프 내 정규화 여부: 판별 불가.** 같은 프레임에 1/255만 적용한 입력과 ImageNet 정규화 입력을 넣었더니 사람 점수 ≥0.5 개수가 17/17로 같았고 상위 점수도 거의 같았다. 이 비교로는 구분되지 않는다. 설정 파일(`do_normalize=false`)대로 1/255만 적용했다.
- 전처리: canvas `drawImage`로 1280x720을 560x560으로 늘렸다(브라우저 기본 보간). 설정 파일의 resample=2(쌍선형)와 같은 계열이지만 구현이 동일한지는 [미확인]이다.

## 4. 측정 결과 (정답 없는 관찰)

1Q [40,50)초 = 프레임 1000–1249(250장, PTS 250/250 일치).

| 항목 | full (560 전체) | tile2x2 |
|---|---:|---:|
| 프레임당 사람 후보 ≥0.5 중앙값 (최소–최대) | 15 (9–18) | 20 (9–26) |
| 사람 ≥0.5 키 <40px / 40–120 / >120 (250장 누적) | 544 / 2,905 / 178 | 1,552 / 2,977 / 104 |
| 공 후보 ≥0.1 / ≥0.3 / ≥0.5 (누적) | 522 / 42 / 12 | 871 / 92 / 33 |
| 공 후보 ≥0.3이 있는 프레임 | 39 | 87 |
| 공 최고 점수 | 0.689 | 0.828 |
| 무시 영역 안 후보 수 | 41 | 72 |
| 전처리 / 추론 / 후처리 중앙값(ms, 프레임당) | 4.3 / 45.8 / 0.13 | 17.7 / 181.4 / 0.47 |
| 추론 p95(ms) | 54.3 | 220.1 |

- 디코드(탐색+PTS 확인) 중앙값 64.5ms/프레임. 저장 0.1초. 전체 94.6초(270프레임 x 2방식 + 오버레이 18장).
- 0단계에서 잰 탐색 방식 디코드는 125ms였다. 이번에는 연속 프레임이라 더 빨랐다.
- reviewer tuning 20장(각 쿼터 30–38초 5장, SHA-256 20/20 일치):
  - full: 사람 ≥0.5 중앙값 14.5, 공 ≥0.3이 있는 프레임 4장.
  - tile: 사람 ≥0.5 중앙값 18, 공 ≥0.3이 있는 프레임 7장.
  - 이미지와 PTS만 썼고 annotations는 읽지 않았다. validation/holdout 파일은 열지 않았다(서버가 경로 자체를 거부, 테스트 있음).

### 시각 확인 [관찰, 오버레이 10장과 확대 3장]
- 프레임 1100: full은 먼 쪽 선수 몇 명과 왼쪽 골문 골키퍼를 놓친 것으로 보인다. tile은 그중 골키퍼와 먼 쪽 일부를 더 잡는다.
- 공 상위 후보 확대:
  - 프레임 1225의 (225–235, 331–340)은 흐린 흰 공으로 보인다.
  - 프레임 1249의 (17–31, 402–417)은 화면 왼쪽 끝의 공으로 보인다.
- 무시 영역(워터마크) 안 사람 후보: 프레임 1202–1206, 점수 0.82–0.90. 확대해 보니 워터마크 뒤의 실제 선수였다. 무시 영역은 표시만 하고 지우지 않는 설계라 후보는 남아 있다. **사람 후보에는 무시 영역을 적용하면 안 된다.** 공 같은 작은 객체의 오검출 판단에만 쓴다.
- 0단계 근거와의 연결:
  - full 입력에서 먼 선수 키 약 30px는 약 23px로 줄어든다. tile에서 키 40px 미만 후보가 약 2.9배로 늘어난 것은 이와 맞는다.
  - 먼 공(4–5px)은 full에서 가로 약 2px가 된다. 이번에 확인한 공은 모두 지름 10px 이상 중거리 공이었다.
  - 이것만으로 먼 공을 놓친다고 단정하지는 않는다. 정답 비교가 필요하다.

## 5. 실패·사고와 처리 (있는 그대로)

1. **승인안의 wasm 파일 선택 오류(내 오류).**
   - 원인: onnxruntime.ai 배포 문서를 근거로 "WebGPU는 jsep.wasm 사용"이라 적었으나, 1.31.1 WebGPU 번들은 실제로 `ort-wasm-simd-threaded.asyncify.mjs`를 불러온다.
   - 첫 오류: `Failed to fetch dynamically imported module: …/ort-wasm-simd-threaded.asyncify.mjs`
   - jsep 파일을 명시 지정하자 `[webgpu] TypeError: $(...).webgpuInit is not a function`
   - 승인 밖 파일은 받지 않고 PM에 보고했고, 사용자 추가 승인(05:51Z) 후 2개만 받았다.
2. **CPU 대체 실행.** 추가 승인 전, 승인 파일만으로 wasm(CPU)을 실행했다.
   - 단일 스레드에서 1회 약 3.4초였다. 분석 서버에 COOP/COEP 헤더를 넣어 8스레드로 약 0.7초가 됐다.
   - CPU 본 실행(250프레임)은 PM 지시(05:53Z)에 따라 270초 경과 시점에 SIGINT로 취소했다. 러너의 정리 절차가 이번 실행 ID의 Chrome 9개 프로세스, 자기 서버, 고유 프로필·폴더만 정리했다.
   - 결과는 종료 시 일괄 반환 구조라 완료분은 저장되지 않았다. CPU 스모크 결과(`analysis/work/detect/20261115T144806`, `…144909`, 5프레임)는 보존했다.
3. **Chrome 페이지 이동 실패(ERR_CONNECTION_REFUSED).** reviewer 프레임을 포함한 실행에서 3회 연속 오류 페이지로 이동했다.
   - 같은 시점에 WSL에서 서버는 200을 응답했고, 서버만 따로 띄웠을 때 Windows에서도 200이었다.
   - Windows→WSL localhost 전달이 늦게 준비된 것으로 추정하며, 원인은 확정하지 않았다.
   - 처리: 러너가 이동 후 실제 `location.href`를 확인하고 최대 5회 다시 이동하며 횟수를 네트워크 기록에 남긴다(본 실행은 1회째 성공, 직전 스모크는 2회째 성공). WSL 쪽 준비 확인도 40회 실패 시 `server.poll()`과 함께 중단하도록 고쳤다.
4. **실행 기록 집계 오류.** `probe-runs.jsonl`의 `external_requests`가 navigation/loadingFailed 행까지 세어 2로 기록됐다. 원 네트워크 기록의 실제 요청 기준으로는 외부 0건이다. 집계식을 고치고 정정 기록을 남겼다.
5. **검증기 좌표 기준 불일치.** 점은 픽셀 중심 기준(≤w−0.5), 박스는 가장자리 기준(≤w)이라 프레임 끝에 잘린 tile 후보 4건이 거부됐다. 둘 다 연속 좌표 [0,w]x[0,h]로 통일하고 다시 변환해 10개 파일 모두 통과했다.
6. **첫 프레임 PTS 누락(CPU 실행).** 워밍업과 같은 프레임으로 다시 이동하면 프레임 콜백이 오지 않는다. 직전 검증 결과를 재사용하도록 고쳤다. GPU 본 실행에서는 250/250 일치했다.

## 6. 코드와 테스트

| 파일 | 내용 |
|---|---|
| `analysis/browser/detect_core.mjs` | 순수 함수: 입력 영역(full/2x2), NCHW 텐서, 출력 판별, 후보 디코드(원본 좌표 역변환), 자르기, IoU, 클래스별 NMS, 무시 영역, 공 선택(B2), 크기 구간 |
| `analysis/browser/detect_run.mjs` | 페이지 실행: 로컬 ORT·모델 로드, 정규화 비교, 프레임별 처리·단계별 시간, reviewer PNG 해시 확인, 오버레이 |
| `analysis/detect_export.py` | detections → predictions 10개 + summary.json. runtime은 run-meta.json의 실행 기록에서 만든다(정정 후) |
| `scripts/analysis_serve.py` | 분석 전용 127.0.0.1 서버. 영상은 serve_local 재사용, 모델·모듈·reviewer **tuning PNG만** 제공, COOP/COEP 헤더 |
| `scripts/analysis_probe.py` | detect 모드, 외부 호스트 차단, CDP 네트워크 기록, 이동 확인·재시도, 서버 준비 실패 처리 |
| `analysis/predictions.py` | `person`(역할 미지정) 클래스 추가, 연속 좌표 기준 통일 |
| `analysis/browser/frame_probe.js` | 디코드 canvas 접근 함수 추가(`getCanvas`) |

테스트(2026-11-15 06:0x Z, 실제 실행):
- `python3 -m unittest discover -s tests/analysis -p 'test_*.py'` → `Ran 29 tests … OK`
  - 보정 9, MP4 6, 스키마 11(person 2 추가), 분석 서버 허용 목록 3
- `node --test tests/analysis/detect_core.test.mjs tests/model.test.mjs tests/shortcuts.test.mjs` → pass 40, fail 0
  - 검출 후처리 10개 + 기존 앱 30개
- `python3 -m unittest discover -s tests -p 'test_*.py'` → OK(기존 3개)
- `analysis/detect_export.py`의 predictions 검증: 10/10 OK
- 처음 실행 때 detect_core 테스트 1개가 기대값 계산 실수로 실패했다(710.4→710인데 711로 적음). 고친 뒤 통과했다.

재현:
```
python3 scripts/analysis_probe.py detect --quarter 1 --start 40 --end 50 --overlay-every 50 --provider webgpu --wasm-files default --reviewer-tuning
python3 analysis/detect_export.py analysis/work/detect/<결과폴더>
```

## 7. 한계와 미확인
- 정확도(recall/precision, 위치 오차)는 미측정이다. reviewer 정답 비교가 필요하다.
- 역할 구분(선수/심판/기타)은 하지 않았다(R1 미실행, 사람 지정 필요). 펜스 밖 사람도 person 후보에 섞여 있다.
- 발 접점, 추적 ID, 공 지면/공중 판정, 경기장 좌표가 없다.
- 공 선택(B2)은 단순 규칙(점수 ≥0.3, 80px 연속성)이라 검증되지 않은 자동 선택이다.
- tile은 겹침이 없어 경계에 걸친 사람이 둘로 나뉘거나 잘릴 수 있다. NMS로 합치지 못한다.
- 측정 구간은 1Q 10초 하나와 tuning 20장뿐이다. 빠른 팬·흐림·컷 구간별 분할은 이 구간에 해당 조건이 적어 의미 있게 나누지 못했다.
- GPU 처리 시간은 headless Chrome 기준이다. 다른 작업과 동시 실행하면 달라질 수 있다.

## 8. 다음 제안
1. reviewer가 tuning 20장(또는 1Q [40,50)초)의 독립 정답으로 predictions 10개를 계약대로 비교한다: 사람 검출 분모 전체와 역할별, 크기 구간, 공 후보와 선택 분리. predictions 경로는 위 결과 폴더다.
2. 결과에 따라 판단할 것: tile 겹침(경계 처리), 공용 고해상도 타일(예: 3x2), 사람 지정 역할(R1)과 추적, 발 접점 모델(별도 승인 필요). 승인 밖 자산은 받지 않는다.

## 9. 정정 이력
- **2026-11-15 06:2x Z** (`qitem-20261115061924-3955d3c7c6e23b59`, reviewer 비교 중 발견, PM 확인):
  1. **파일 수.** predictions 파일은 10개(영상 1Q full/tile 2개 + reviewer tuning 4쿼터 x 2방식 8개)다. 이 문서와 2단계 보고 요약의 "12개", "12/12 OK"는 틀렸다. 10개, 10/10으로 고쳤다.
  2. **runtime 메타데이터.**
     - `analysis/detect_export.py`가 runtime을 상수 `onnxruntime-web 1.31.1 wasm EP (jsep build files)…`로 고정해, GPU 본 실행 결과 파일에 실제와 다른 값이 들어갔다.
     - `run-meta.json`의 load 기록(provider, wasmFiles, ORT 버전, 격리, 스레드)에서 만들도록 고쳤다.
     - 정정 값: `onnxruntime-web 1.31.1, executionProvider=webgpu, asyncify build files (bundle default), crossOriginIsolated=True, wasmThreads=8, Chrome headless (Windows), analysis_probe detect`.
     - 테스트 `tests/analysis/test_detect_export.py` 3개를 추가했다.
  3. **재생성과 비교.**
     - 같은 `detections.json`에서 10개를 다시 만들었다. 모델 재실행은 없다.
     - 원본 10개와 summary.json은 `analysis/work/detect/20261115T145923/_before_runtime_fix/`에 보존했다(SHA256SUMS 포함).
     - 파일별로 `runtime` 필드를 뺀 나머지(bbox, score, PTS, 모든 객체 필드)는 10/10 같다.
     - summary.json은 runtime·파일 수 필드 추가 외에는 같다. 검증은 10/10 OK다.
