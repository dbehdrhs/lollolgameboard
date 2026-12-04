# #56 실시간 R1: 링크 재생 탭 화면 공유 → 실시간 검출 가능성 (2026-12-05)

결론: 사람은 지금 모델(RF-DETR Base 560)로 실시간이 된다. 공이 병목이다.
- 사람: 처리 53 ms, 최대 18.8 fps, 지연 약 0.09초. 같은 장면의 오프라인 검출과 비교하면 재현율·정밀도 89–98%, 발 위치 차이 중앙값 0.1 m다.
- 공: 오프라인과 같은 12칸(sq420)은 610 ms(1.6 fps)다. 4칸(tile2x2)은 204 ms다.
- 화면 공유는 앱 탭이 자기 탭을 받아 YouTube 재생기 iframe만 잘라 1280×720, 30 fps로 받았다. 버린 프레임은 실행 전체 누계 6,605개 중 2개다.
- 약관: 화면 캡처를 직접 다룬 조항은 없다. 가장 가까운 조항(Developer Policies III.I 14)에 해당하는지는 모호하다(4절). 판단은 사용자가 한다.

## 1. 방법

| 항목 | 내용 |
|---|---|
| 영상 | YouTube `laD1_TPChw8`(1Q, 오프라인 분석과 같은 경기). 앱 링크 재생(#40) 1Q 자동 맞춤 |
| 화면 공유 | 앱 탭이 `getDisplayMedia({preferCurrentTab: true, 1280×720, 30 fps})`로 자기 탭을 받는다. `CropTarget.fromElement(재생기 iframe)` + `track.cropTo`로 재생기만 남긴다 |
| 프레임 | `MediaStreamTrackProcessor`로 받는다. 최신 프레임 하나만 들고 있다가 검출에 쓰고 바로 닫는다. 디스크에 쓰지 않는다 |
| 검출 | 오프라인과 같은 RF-DETR Base ONNX, ORT-web 1.31.1 WebGPU, 같은 후처리(`detect_core`). 사람 점수 ≥ 0.5, 공 ≥ 0.3 |
| 실행 | 헤드리스 Chrome, 새 임시 프로필(끝나면 삭제), YouTube 재생 도메인만 이름 풀이 허용. GPU를 쓰는 다른 작업은 없었다 |
| 비교 기준 | 오프라인 1Q 원검출(`analysis/work/full/q1`): 사람 full 매 프레임, 공 sq420 5프레임마다. 같은 모델이다. 정답이 아니다 |
| 재생 시각 | 앱 `#video` 시각(링크 재생 맞춤값: YouTube 재생기 시각 + 쿼터 맞춤). 이슈가 말한 `getCurrentTime`을 직접 읽지 않고 이 값을 쓴다(#56 reviewer 지적) |
| 내용 시각 | 캡처 프레임의 내용 = 재생 시각 + δ. δ는 사람 상자 F1이 가장 큰 값으로 찾았다. 두 실행 모두 **δ = −0.04초**다(재생기 시각보다 0.04초 늦은 화면) |
| 지연 | 결과가 나온 순간의 재생 시각 − 분석한 화면의 내용 시각 = 처리 시간 − δ |

코드
- `analysis/browser/realtime_r1.mjs`(측정)
- `analysis/realtime_r1_compare.py`(비교)
- `scripts/realtime_serve.py`: 앱과 모델을 같은 출처로 내주는 개발 서버. COEP가 없어 YouTube iframe이 열린다.
- `scripts/tab_capture_spike.py`: `--serve realtime --allow-youtube`를 더했다.
- `analysis/realtime_r1_steps.py`: 측정 단계 파일을 만든다(재생 진행 확인 뒤 공유, 스크린샷 없음).

결과: `analysis/work/tab-capture/r1-full1`(1Q 20초부터), `r1-full3`(150초부터)의 `r1.json`, `compare.json`. 상자 좌표와 시각만 있다.

## 2. 측정 (두 실행, 각 단계 30초)

| 단계 | 처리 시간 중앙값 / 90% | 검출 fps | 지연 중앙값 / 90% | 오프라인 대비 |
|---|---|---|---|---|
| 캡처만 | — | — | — | 1280×720, 29.9–30 fps, 간격 중앙값 33–34 ms, 최대 50–58 ms |
| 사람 560 | 53.5 / 57.5 ms, 52.7 / 55.9 ms | 18.5, 18.8 | 0.093 / 0.098초 | 재현율 93.8%, 96.3% / 정밀도 94.7%, 96.8% / 인원 차이 중앙값 0 / 발 위치 0.11, 0.12 m(90% 0.48 m) |
| 사람 560, 5 fps 고정 | 54 ms | 5.0 | 0.093초 | 재현율 96.6%, 88.6% / 정밀도 96.8%, 89.2% / 발 0.13, 0.15 m |
| 사람 448 | 41 ms | 24.0 | 0.081초 | **재현율 1.5%**: 쓸 수 없다 |
| 사람 392 | 37.5 ms | 26.1 | 0.077초 | **재현율 0%** |
| 사람 384 | — | — | — | 실행 오류(모델 안 Concat 크기 불일치) |
| 공 sq420(12칸, 오프라인과 같음) | 613, 610 ms | 1.6 | 0.65초 | 있음·없음 일치 77.6%, 70.0% / 중심 차이 중앙값 9.9, 2.8 px |
| 공 sq560(6칸) | 304, 302 ms | 3.3 | 0.34초 | 일치 87.9%, 75.0% / 7.1, 9.1 px |
| 공 tile2x2(4칸) | 206, 204 ms | 4.8, 4.9 | 0.25초 | 일치 54.5%, 73.5% / 5.9, 5.7 px |
| 사람 560 + 공 4칸(3번에 1번) | 56 / 261 ms | 8.2 | 0.095 / 0.30초 | 사람 재현율 94.8%, 97.2% |

- 놓친 프레임(`track.stats`, 30초가 아니라 실행 전체 누계): 6,605프레임 가운데 버림 2. 캡처 간격이 중앙값의 2.5배를 넘은 경우는 0이다.
- 검출이 쓰지 않은 캡처 프레임은 일부러 건너뛴 것이다(최신 프레임만 처리).
- 사람 입력 크기는 560만 쓸 수 있다. 줄이면 빨라지지만 검출이 거의 없어진다. 모델이 560으로 학습됐기 때문으로 보인다(미검증).
- 공 '일치'는 오프라인 sq420 결과와의 일치다. 정답과의 일치가 아니다. 장면마다 크게 흔들린다(4칸 54.5% ↔ 73.5%).
- 오프라인 원본은 25 fps 파일이다. YouTube 판은 다시 인코딩된 판이다. 시각은 0.04초 단위로만 맞췄다.

## 3. 측정 중 발견

- **공유 전에 재생이 진행 중이어야 한다.** 재생이 멈춘 채 공유를 시작한 두 실행(900초, 150초 시작)은 재생이 진행돼도 프레임이 1–2개만 왔다. 재생을 확인하고 공유한 실행은 6,601–6,857개가 왔다. 헤드리스에서 본 현상이고, 실제 창에서도 그런지는 확인하지 않았다. 앱 기능(R5)에서는 '재생 중일 때 공유 시작'으로 막는다.
- **화면 밖 일반 창(headed) 자동 측정은 재생 단계에서 멈췄다**(500초 시간 초과, 11-17 spike와 같음). 실제 Chrome 창 측정은 사람이 해야 한다(6절 절차). 아직 하지 않았다(미검증).
- WebGPU 실행에는 cross-origin 격리가 필요 없었다(`crossOriginIsolated: false`에서 모델 준비 1.8–2.0초).
- 헤드리스 YouTube 재생은 4분 동안 멈추지 않았다. 11-17 spike에서는 13.7–46초 뒤 오류로 멈췄었다.

## 4. 약관 (원문 직접 확인, 판단은 사용자)

확인한 문서
- YouTube 이용약관: https://www.youtube.com/t/terms (Permissions and Restrictions)
- API Services 약관: https://developers.google.com/youtube/terms/api-services-terms-of-service
- 개발자 정책: https://developers.google.com/youtube/terms/developer-policies
- 필수 최소 기능(RMF): https://developers.google.com/youtube/terms/required-minimum-functionality

네 문서 모두 '화면 캡처, 녹화, 프레임 추출'을 직접 말하는 조항은 없다.

| 조항 | 원문(요약 인용) | 이 구조에 대해 |
|---|---|---|
| 개발자 정책 III.I 14 | "use any technology other than YouTube API Services to access or retrieve API Data ... including to access any portion of any YouTube audiovisual content" | 뒷부분 "including to access …"는 reviewer가 원문 그대로 확인하지 못했다(미검증). **가장 큰 쟁점, 모호.** API 약관 정의에서 API Data는 audiovisual content를 포함한다. 화면 공유로 받은 프레임이 'API 아닌 기술로 audiovisual content에 접근'인지 문서만으로는 정해지지 않는다 |
| 개발자 정책 III.E.4 8번 (ii) | "access or use API Data to create new or derived data or metrics" | 위가 해당한다면 선수·공 위치가 '파생 데이터'인지도 쟁점이다. 모호 |
| 개발자 정책 III.I 7 | "separate, isolate, or modify the audio or video components" | 예시는 다른 오디오 입히기다. 프레임만 쓰는 것이 해당하는지 모호 |
| 개발자 정책 III.E.1 1번 | "download, import, backup, cache, or store copies of YouTube audiovisual content" 금지 | 명확한 금지. 이 구조는 저장하지 않는다(메모리에서 바로 닫음). 메모리 처리가 'cache'인지는 모호 |
| 이용약관 1·3 | 복제·다운로드·변경 금지, "automated means (such as robots ... scrapers)" 금지 | 사용자가 자기 브라우저에서 재생하고 공유한다. 해당 여부 모호 |
| RMF Overlays | "must not display overlays ... in front of any part of a YouTube embedded player" | 지금도 지킨다(#40). 실시간 결과도 재생기 옆에만 보인다 |
| 개발자 정책 III.I 9 | 화면에 안 보이는 background player 금지 | 재생기는 늘 보여야 한다 |
| 개발자 정책 III.A.1·2 | API Client는 YouTube 약관 링크 표시, 개인정보 처리방침 동의 필요 | 개인 로컬 사용 예외 문구는 없다. 공개 배포 때 필요 |
| 이용약관 서두 | "You may view ... for your personal, non-commercial use", 임베드 재생기로 보여 주기 허용 | 개인·비상업 시청과 임베드 재생은 허용 근거가 있다 |

- 정리: 저장하지 않기, 재생기 가리지 않기, 재배포하지 않기는 지킨다. 화면 공유 프레임 분석 자체는 허용도 금지도 명시돼 있지 않다.
- 서면 승인을 요청하는 양식은 https://support.google.com/youtube/contact/yt_api_form 에 있다(읽지 않음).
- 법률 판단이 아니라 문서를 읽은 결과다.

## 5. 실시간 예산안과 다음 단계 제안

**예산안(이 PC, WebGPU)**

| 대상 | 설정 | GPU 시간 | 지연 |
|---|---|---|---|
| 사람 | 560, 5 fps | 초당 약 270 ms(27%) | 약 0.1초 |
| 공 | 4칸, 2 fps | 초당 약 410 ms | 약 0.25초 |
| 합 | | 초당 약 680 ms(68%) | 표시까지 ≤ 1초 목표(보정·추적 포함) |

- 공을 오프라인처럼 12칸으로 하면 1 fps도 겨우 된다(610 ms). 공 품질을 올리려면 칸 수를 줄이는 방법이 필요하다.

**R2–R5 제안**
1. **R2 인과 경기장 보정**(#54와 함께): 실시간 위치(m)의 바탕이다. 지금은 일괄 처리다. 프레임당 비용부터 잰다.
2. **R3 인과 추적:** 지금 추적기를 과거만 보게 돌리고 일괄 결과와 비교한다. 사람 5 fps 입력이 전제다.
3. **R4 공:** 작은 모델 증류보다 먼저 **예측 위치 주변 칸만 검출**(1–2칸, #25 방식)을 권한다. 칸 하나는 약 50 ms라 5 fps가 된다. 사람 모델은 지금 속도로 충분해 증류가 필요 없다.
4. **R5 앱 실시간 모드:** 링크 재생 중 [실시간 분석] → 이 탭 공유 → 작전판 갱신. 재생 중일 때만 공유를 시작한다(3절). 처음에는 기능 스위치 실험 상태다. 약관 판단(4절)은 그 전에 받는다.

## 6. 실제 Chrome 창에서 재기 (사람이 할 일, 아직 안 함)

1. `python3 scripts/realtime_serve.py`를 실행한다.
2. Chrome에서 http://127.0.0.1:8768/?dev=1 을 열고, 파일 메뉴에서 링크 `https://youtu.be/laD1_TPChw8?t=150`로 재생한다(재생 중인지 확인).
3. 개발자 도구 콘솔에 아래를 붙여 넣고 화면 왼쪽 위 [R1 측정] 단추를 누른 뒤, 공유 창에서 '이 탭'을 고른다.
   ```js
   const b = Object.assign(document.createElement('button'), {textContent: 'R1 측정', style: 'position:fixed;left:8px;top:8px;z-index:99'});
   b.onclick = async () => {
     self.__r1stream = await navigator.mediaDevices.getDisplayMedia({video: {frameRate: 30, width: {ideal: 1280}, height: {ideal: 720}}, audio: false, preferCurrentTab: true});
     const m = await import('/analysis/browser/realtime_r1.mjs');
     const r = await m.run({phases: [{name: 'capture', seconds: 15}, {name: 'p560', seconds: 30, person: 560}, {name: 'mix', seconds: 30, person: 560, ball: 'tile2x2', ballEvery: 3}]});
     console.log(JSON.stringify(r.phases.map(p => ({name: p.name, fps: p.detectFps, ms: p.msMedian, capture: p.capture}))));
   };
   document.body.append(b);
   ```
4. 콘솔에 찍힌 한 줄을 이슈에 붙인다.
