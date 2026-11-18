# 1Q 검증 구간 [300,310)초 정답 고정 (AI 예비, dev 미노출)

- 작성: `product-reviewer@lollolfc`, 2026-11-16 / row `qitem-20261116134214-579e3b01672ccecc`
- 고정 시각: **2026-11-16T13:45:49Z**. 기록 `qa/vision-accuracy/evidence/validation-1q-freeze.json`(sha256 `d6f1af97…6eb3`)
- 표기: `split=validation`, `annotator_kind=ai_visual_review`, `human_verified=false`, `evaluation_ready=false`, dev 미노출

## 라벨 수

| 항목 | 값 |
|---|---|
| 프레임 | 10장(1Q 300–309초, 1초 간격). 300/302/304/306/308은 기존 PNG를 재사용했고, 301/303/305/307/309는 새로 추출했다 |
| 사람 | 112개(전체 보임 105, 일부 7). 프레임당 7–15명. 역할·팀 `unknown` |
| 공 | 보임 5장(300–304초, 중심·지름) / **불명 5장**(305–309초, `uncertain-not-negative`) |
| ignore ROI | 14개(펜스 너머 배경 띠, 펜스 뒤 사람 4곳) |
| 발 접점 | 0개(확실한 것 없음). 공 지지 상태는 전부 `uncertain`(단일 프레임으로 지면·공중을 확정하지 않음) |

## 만든 방법

- **추출**: 기존 무설치 경로(`extract-http.mjs`)의 복사본 `qa/vision-accuracy/extract-validation-1q.mjs`를 썼다. Windows Chrome에서 영상을 디코드했고, PTS는 요청 시각과 정확히 같다(301–309). 원본 sha256은 `evidence/extraction-validation-1q.json`에 있다. 임시 프로필은 `%TEMP%`에 만들고 삭제했다(남은 프로세스 0).
- **표시**: 100px 격자를 겹친 원본 화면을 보고 상자를 적었다(`annotations/validation-1q/manual-boxes-source.json`). 상자를 다시 원본에 겹쳐 10장을 렌더링하고, 밀집한 3장(304, 305, 308)은 눈으로 맞는지 다시 확인했다. 렌더 파일은 삭제했다.
- **직렬화**: `qa/vision-accuracy/build_validation_1q.py`. tuning-full과 같은 규칙이다. 스키마는 원본을 바꾸지 않았고, `split` 상수만 `validation`으로 바꾼 사본으로 메모리에서 검증했다. 프레임 sha256, 해상도, PTS를 확인한다.

## 고정 전 열람 확인 (정직 기록)

- 이 구간(1Q 300–310초)의 dev 출력은 **열지 않았다**. `analysis/work/**`, `app/auto/**` 모두 해당한다. 고정 전에 이 구간 결과가 있는지도 확인하지 않았다.
- 다만 앞선 다른 점검에서 **다른 구간**의 dev 출력은 열었다. app/auto와 exp4 trace의 1Q 29–50초, 2Q–4Q 29–39초다. 이 구간과 시간이 겹치지 않는다.
- holdout [600,610)은 열지 않았고 라벨도 없다. 기존 tuning 고정 라벨 31개는 sha256이 모두 그대로다.

## 한계

- AI 예비 표시라 사람 정답이 아니다. 상자는 거친 시각 추정으로, 경계 오차가 수 px에서 10px 정도다. 겹친 사람(305초 흰 재킷 뒤, 308초 왼쪽 두 명)은 `partial`로 두었다.
- 공이 안 보이는 305–309초는 공 FP/FN 채점에서 제외해야 한다. 카메라가 303초와 307–308초에 크게 팬한다(구도 변화 포함).
- 단일 프레임 표본이라 가림·흐림의 연속성은 확인하지 않았다.
- 이 프레임 이미지와 좌표를 dev에 주지 않는다. 분석 서버는 tuning 프레임만 제공한다. 같은 파일시스템이라 접근을 운영체제로 막지는 못하므로 팀 규칙에 의존한다.
