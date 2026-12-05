# #49 코드 정리 점검 보고 (2026-12-04, 코드 변경 없음)

결론: 동작을 바꾸지 않고 바로 할 수 있는 정리는 네 가지다.
- 쓰이지 않는 코드 약 55줄
- 중복 함수 5종
- 점검 스크립트 공통 부분 약 170줄
- 긴 줄 `main.mjs` 20줄(400자 초과)

시각 표기 함수 4벌은 반올림 방식이 서로 달라서, 합치면 출력이 바뀐다. 그래서 정리 대상에서 뺀다(아래 '버그 후보' 참고). 문서와 `analysis/`는 PM이 범위를 정할 대상으로 적는다.

측정 기준은 작업 폴더(12-04 12:30Z)다. `#44` 2회차가 들어가 있고 origin/develop f8da3eb보다 앞선다. `app/design-01*`, `app/review-studio.*`는 다른 담당 파일이라 뺐다.

## 1. 측정값 (정리 전)

| 항목 | 값 |
|---|---|
| 줄 수 | `app/*.mjs` 3,813줄(19파일), `app/dev/*.mjs` 415줄 |
| 큰 파일 | field_view 552, timeline 390, player_overlay 382, main 367, auto_overlay 308 |
| 400자 넘는 줄 | main 20, field_view 2, player_overlay 1, yt_media 1 (모두 24) |
| 200자 넘는 줄 | main 94, player_overlay 20, field_view 17, timeline 13, coach_overlay 8, model 7 (모두 175) |
| 한 줄 문장 수 최대 | main.mjs:91 31문장, main.mjs:153 26문장, main.mjs:79 23문장(1,217자) |
| 앱에서 안 쓰는 export | 2개(시험도 안 씀), 6개(시험만 씀) |
| 중복 함수 | 5종 (3절) |
| `?.` / `try {` | 189 / 39 |
| 점검 스크립트 `tests/app_*check*.js` | 34개, 2,571줄 |
| 그중 5개 이상 파일에 똑같이 있는 줄 | 18종, 203번 등장 |
| node 단위 시험 / python 시험 | `tests/*.test.mjs` 14 / `tests/*.py` 1 |
| `analysis/*.py` | 45개, 8,841줄, 400자 넘는 줄 1 |
| 문서(저장소 추적분) | `docs` 15 MB 중 `docs/previews` 10 MB(126파일). 작업 폴더의 `docs`는 44 MB(추적 안 되는 캡처 포함) |

정리 뒤에도 같은 명령으로 잰다.
- 줄 수: `wc -l app/*.mjs`
- 긴 줄: `awk 'length>400' 파일 | wc -l`
- 중복 줄: 점검 스크립트별로 25자 넘는 줄 집합을 모아, 5개 이상 파일에 나온 줄을 센다.

## 2. 쓰이지 않는 코드

| 위치 | 근거 | 제안 | 위험 | 줄 |
|---|---|---|---|---|
| `app/coach_core.mjs:141` `noteLabel` | app·tests·scripts 어디서도 부르지 않음 | 지움 | 낮음 | −2 |
| `app/model.mjs:86` `cameraAt` | 부르는 곳 없음. 저장 자료의 `cameraFrames` 검증(model.mjs:191)은 그대로 둠(저장 형식 호환) | 지움 | 낮음 | −5 |
| `app/ab_loop.mjs:46` `loopLabel` | 시험(`ab_loop.test.mjs`)만 부름. 화면 문구는 main.mjs가 따로 만듦 | 함수와 해당 시험 지움 | 낮음 | −8 |
| `app/auto_overlay.mjs:76` `viewBoxes` | 시험만 부름. 화면 기준 사각형은 11-18 사용자 정정으로 그리지 않음(auto_overlay.mjs:261) | 함수와 시험 지움 | 낮음 | −10 |
| `app/field_view.mjs:132` `heldObjects` | 시험만 부름. 앱은 `motionObjects` 사용 | 함수와 시험 지움 | 낮음 | −23 |
| `app/topview_core.mjs:83` `fromBoard`, `:25` `boardY` | 시험만 부름(역변환 확인용) | 시험 파일 안으로 옮김 | 낮음 | −8 |

`app/label.html`(3줄)은 옛 책갈피 이동 안내(#36)라 남긴다. `app/drafts/dashboard-01`(524줄)은 #37 시안 참고용이다. 지울지는 PM이 정한다.

## 3. 중복 함수

| 내용 | 위치 | 제안 | 위험 | 줄 |
|---|---|---|---|---|
| 호모그래피 적용 3벌 | `player_core.mjs:89 applyH(h,X,Y)`, `topview_core.mjs:32 applyH(H,x,y)`, `field_view.mjs:551 applyH(H,p)` | 하나로(인자 (H,x,y)). field_view 호출부 맞춤 | 낮음 | −2 |
| 판 Y → 지면 Y 2벌 | `player_core.mjs:158 boardToGroundY`(#44에서 추가)와 `topview_core.mjs:17 groundY` — 식이 같음 | player_core가 topview_core.groundY를 가져다 씀 | 낮음 | −8 |
| `boardScale`, 판 크기 105×68 2벌 | `field_view.mjs:9,14`, `topview_core.mjs:4,82` | topview_core가 field_view 것을 가져다 씀 | 낮음 | −2 |
| `FPS = 25` 2벌, 시각→프레임 식 2벌 | `auto_overlay.mjs:5,13 frameIndexAt`, `player_core.mjs:3`, `topview.mjs:64`(같은 식을 줄 안에 다시 씀) | 상수 하나, topview는 `frameIndexAt` 사용 | 낮음 | −2 |
| 셰이더 안의 y_map 되돌림 | `topview.mjs:10 gy()` | GLSL이라 JS 함수를 못 씀. 그대로 두고 주석에 `groundY`와 같은 식이라고만 적음 | — | 0 |

시각 표기 함수 4벌(`main.mjs:30 format`, `player_core.mjs:124 fmt`, `events_core.mjs:13 mmss`, `timeline_core.mjs:136 mmss`)은 소수 자릿수(2, 2, 1, 0)와 반올림이 달라 합치지 않는다.

## 4. 주석

| 종류 | 위치(예) | 제안 | 위험 | 줄 |
|---|---|---|---|---|
| 지금 코드와 맞지 않음 | `topview.mjs:1` '실험, 기본 꺼짐'(지금은 개발 도구 #46), `topview.mjs:50` '44 px'(코드는 64) | 고침 | 없음 | 0 |
| 이슈 대화를 옮긴 주석(사용자·PM·reviewer·날짜) | auto_overlay 6곳, field_view 6곳, main 6곳, model 4곳, coach_overlay 2곳, player_core 1곳(`grep -nE '//.*(사용자\|reviewer\|PM \|지적\|요청)'` 32줄) | '왜' 한 줄 + 이슈 번호로 줄임 | 없음 | −10, 글자 수 절반 |
| 줄 끝에 붙은 긴 설명 | main.mjs:59, :237, :264, :278, :323, :324 | 위와 같음 | 없음 | 0 |

## 5. 긴 줄

`main.mjs` 400자 초과 20줄은 모두 문장을 `;`로 몰아 쓴 것이다(문장 3–31개). 줄을 나누면 main.mjs는 약 367줄에서 약 700줄로 늘어난다. 목표는 줄 수가 아니라 200자 넘는 줄 0이다. 다른 파일의 400자 초과 4줄(field_view.mjs:413,414, player_overlay.mjs:294, yt_media.mjs:65)도 같이 나눈다.

- 위험: 낮음(기계적). 다만 바뀌는 줄이 많아 진행 중인 기능 가지(issue-44)와 충돌한다. 그래서 마지막에 한다.
- 이름: 줄을 나누면서 한 글자 이름(`s`, `p`, `c`)이 여러 줄에 걸쳐 쓰이는 곳만 뜻 있는 이름으로 바꾼다.

## 6. 과잉 방어

`?.` 189곳, `try` 39곳을 모두 보지는 않았다(미검증). 지금 본 것만 적는다.

- `localStorage` 읽기·쓰기의 `try`(main 4곳, player_overlay 4곳, auto_overlay 2곳)는 둔다. 사생활 보호 모드나 저장소 차단에서 실제로 예외가 난다.
- `main.mjs:269,274` 기능 생성의 `try`는 한 기능이 실패해도 나머지 화면이 뜨게 하는 것이라 둔다.
- `index.html`에 늘 있는 요소에 붙은 `$('…')?.`는 지울 수 있다. 다만 기능 스위치가 요소를 숨기기만 하는지 지우기도 하는지 곳마다 확인해야 한다. 그래서 위험은 중간이고, 하나씩 확인한다.

## 7. 점검 스크립트

33개 파일이 `sleep`을, 34개가 `wait`를 각자 정의한다(`wait`는 세 가지 변형: 횟수 400/600, 예외 삼킴 여부). 13개는 `seek`, 11개는 `vis`, 7개는 쿼터 고르기를 복사했다.

- 제안: 공통 도우미 `tests/check_lib.js`를 둔다. `analysis_probe.py appcheck`가 점검 식 앞에 붙여 넣는다.
- 담을 것: `sleep`, `wait(p,label,{n,swallow})`, `$`, `ok/fails`, `seek`, `vis`, `pickQuarter`, `tabStops`
- 각 스크립트는 그 부분을 지운다. 약 −170줄.
- 위험은 중간이다. 변형별 기본값을 그대로 넘겨야 결과가 같다. 정리 전후로 34개 점검의 통과 여부를 모두 비교한다.
- `analysis_probe.py`는 `scripts/serve_local.py`가 아니므로 이슈의 금지 범위 밖이다.

## 8. 문서와 analysis (PM 범위 결정)

- `docs/previews` 추적분 10 MB(126파일)는 리뷰 증거 캡처다. 지우면 리뷰 문서 링크가 깨진다. 남길 기준(예: 마지막 회차만)은 PM이 정한다.
- `docs/research` 18편 사이에 같은 결론이 되풀이되는지는 읽어 보지 않았다(미검증).
- `analysis/*.py`(8,841줄)는 결과가 바이트 단위로 같아야 해서 확인 비용이 크다. 이번 정리에서 빼기를 제안한다.

## 9. 버그 후보 (정리에서 고치지 않음, 따로 이슈)

- `events_core.mmss(59.97)` → `00:60.0`, `mmss(119.96)` → `01:60.0`. 반올림 전에 분을 나눠서 생긴다.
  - 앱 화면은 main.mjs `format`(센티초로 먼저 반올림)을 넘겨 받으므로 영향이 없다.
  - 기본값을 쓰는 곳은 `app/dev/events-check.mjs`와 시험뿐이다.
- `player_core.fmt`는 정수 프레임만 받으므로 같은 문제가 생기지 않는다.
- `main.mjs` `renderLoop`의 `$('ab-status').classList.toggle('on',ab.on)`이 `//` 주석 뒤에 붙어 실행되지 않는다(5단계 뒤 `main.mjs:353`).
  - #26 1단계(eff5ed6)에서 앞에 주석이 붙었다. 그 전(eff5ed6~1)에는 실행됐다.
  - 반복 재생을 켜도 `#ab-status.on` 색(`#a9e5da`)이 붙지 않는다. 다른 문장은 영향 없음.
  - 고침(2026-12-05, reviewer 권고·PM 지시): 문장을 주석 뒤 새 줄로 옮겼다. `tests/app_issue33_check.js`의 ac6·ac7.afterB에 `statusOn`을 넣었다. 고치기 전 false, 고친 뒤 true(반복 켬 상태 두 곳).

## 10. 진행 제안

커밋 순서와 예상 줄 변화:

| 순서 | 커밋 | 예상 줄 |
|---|---|---|
| 1 | 쓰이지 않는 코드 | −56 |
| 2 | 주석 | −10 |
| 3 | 중복 함수 | −14 |
| 4 | 점검 공통 도우미 | −170 |
| 5 | 긴 줄 나누기 | +330 |

- 커밋마다 node 시험, python 시험, 점검 34개(서비스·개발·라이브 설정)를 돌리고 통과 여부 차이 0을 확인한다. 자료 md5 `82ba91ed…`도 같아야 한다.
- 가지: `issue-49`를 origin/develop에서 만든다. #44(main.mjs·player_core·styles.css 수정)가 develop에 들어간 뒤 시작해야 충돌이 없다.
  - 1·2·4는 #44와 겹치는 줄이 적어서 먼저 할 수 있다.
  - 3·5는 #44가 develop에 들어간 뒤에 한다.

## 11. 결과 (2026-12-05, PM 범위 1·2·4 + mmss)

| 커밋 | 내용 | 줄 변화 |
|---|---|---|
| 1 | 쓰이지 않는 함수 7개 삭제 | 2.1절 |
| 2 | 주석을 '왜' + 이슈 번호로 | 2.2절 |
| mmss | `events_core.mmss`를 0.1초로 먼저 반올림 + 시험 | 9절 버그 |
| 4 | 점검 34개의 같은 도우미를 `tests/check_lib.js` 하나로. `analysis_probe`가 `__CHECK_LIB__` 자리에 넣는다 | 점검 2,608 → 2,566줄(−42), 10절 예상 −170은 틀렸다(같은 줄로 바꿀 수 있는 것만 바꿈) |
| #44 점검 | AC3·AC4 글자 기대값을 사양 9.4 식으로 직접 계산(그림 너비 기준). 가림 훑기를 `tests/app_issue44_scan_check.js`로 남김 | reviewer 지적 |
| 팀 점검 | 추적 번호별 팀 지정 단추가 개발 패널로 옮겨져 `app_team_check`가 예외로 끝나던 것 | 아래 |

- 4단계 회귀: main 7651610 worktree를 기준으로 34개 × 서비스·개발·라이브(208회)를 돌렸다. 불리언 차이 0, node 174 통과.
- **회귀 묶음 결함(이번에 찾음):** 점검 34개 가운데 두 개는 기준과 변경 후 모두 예외로 끝났다. 비교할 값이 없어 '차이 0'으로 나왔다.
  - `44-fs`: 회귀 실행 스크립트가 `scenes` 인자를 넘기지 않았다. 스크립트를 고쳤고(작업 공간 밖), 1920 fs·1440 모두 통과한다.
  - `team`: 위 팀 점검 고침으로 끝까지 돈다.
  - #48 P1–P3, #49 4단계, #60 회귀의 '차이 0'에는 이 두 점검이 빠져 있었다.
- 3(중복 함수)·5(긴 줄)는 PM 범위 밖이라 하지 않았다.

## 12. 3단계 결과 (2026-12-05, 중복 함수)

| 합친 것 | 남은 한 벌 | 가져다 쓰는 곳 |
|---|---|---|
| 호모그래피 적용 3벌 | `topview_core.applyH(H, x, y)` → `[x, y]` | player_core(다시 내보냄), field_view, main, realtime_core |
| 판 Y → 지면 Y 2벌 | `topview_core.groundY` | player_core `ballPixel` (`boardToGroundY` 삭제) |
| `realtime_core.boardY` | `topview_core.boardY`로 옮김 | realtime |
| `boardScale`, 판 크기 105×68 | `topview_core` | field_view |
| `FPS = 25`, 시각→프레임 식 | `player_core.FPS`, `auto_overlay.frameIndexAt` | auto_overlay(다시 내보냄), topview |

- 줄 변화: app −3줄(+31 −34), 시험 포함 −11줄(+43 −54). 10절 예상 −14보다 작다. 다시 내보내는 줄과 셰이더 `gy`가 `groundY`와 같은 식이라는 주석이 늘었다.
- 동작 차이 없음: `topview.mjs`가 줄 안에 다시 쓰던 `Math.floor(t * 25 + 1e-6)`은 `frameIndexAt`과 글자까지 같은 식이다.
- 회귀: 5314a05 worktree 기준, 점검 × 서비스·개발·라이브에서 불리언 차이 0. node 154 통과. 앱 모듈 이름 가져오기가 모두 내보내기와 맞는지 따로 훑었다.
- **회귀 묶음 결함(이번에 찾음, 고치지 않음):** 기준과 변경 후 모두 예외로 끝나 '차이 0'에 빠진 점검이 두 개 더 있다. 4단계·#60 회귀 기록에서도 같았다.
  - `i21`: 세 설정 모두 `$('ab-set-a')`가 null. `index.html`에 `ab-set-a`·`ab-set-b`가 없다(AB 구간 UI가 바뀜). 점검을 새 UI에 맞춰야 한다.
  - `46`: 서비스·라이브 설정에서 `getBoundingClientRect` of null. 개발 설정에서는 통과하고, 서비스 설정은 `46svc`가 따로 본다. 설정에 따른 예외로 보이나 확인하지 않았다.

## 13. 5단계 결과 (2026-12-05, 긴 줄 나누기)

가지에서 잰 값(`app` 아래 .mjs·.js 25파일, design-01·review-studio·vendor 뺌):

| 커밋 | 줄 수 | 200자 초과 | 400자 초과 | main.mjs 줄 |
|---|---|---|---|---|
| 5314a05 (develop) | 4,666 | 188 | 25 | 369 |
| 3단계 | 4,663 | 188 | 25 | 370 |
| 5단계 | 5,768 | 21 | 1 | 1,164 |

- 방법: 스크립트로 공백(줄바꿈·들여쓰기)만 넣었다. 파일마다 공백을 뺀 글자가 그대로인지 확인했고, 다르면 그 파일을 건너뛴다.
  - 나누는 곳: 한 줄 안 `;` 뒤(문장 블록 높이만), 문장을 품은 `{` 뒤와 짝 `}` 앞, 그래도 길면 코드 쉼표 뒤(가장 얕은 괄호 깊이, 160자에서 채움).
  - 객체 글자 `{`·문자열·템플릿 글자·정규식·주석은 나누지 않는다.
- 줄 수 +1,102. 10절 예상 +330보다 크다. main.mjs 문장을 한 줄에 하나씩 놓았기 때문이다.
- 남은 200자 초과 21줄: 20줄은 템플릿·문자열 글자(나누면 값이 바뀜), 1줄은 쉼표 없는 식 하나(`player_overlay.mjs:239`).
  - auto_overlay 150·234, coach_overlay 19·24·138, dev/label 92, field_view 9·124·358·404·409·438–441·475, main 914, minimap 55, player_overlay 239·337·342.
- 하지 않은 것: 5절의 한 글자 이름 바꾸기. 공백 밖 글자가 바뀌어 같은 검사로 확인할 수 없다.
- 회귀: 3단계 기준 실행과 비교, 서비스·개발·라이브 불리언 차이 0. node 154 통과, 25파일 `node --check` 통과.
  - 서비스 `y40`(YouTube): 기준 '재생 시작 안 됨' → 변경 후 통과. 들쭉날쭉한 점검으로 알려져 있다.
  - 라이브 `36-1440`: 첫 실행이 영상 불러오기 시간 초과로 끝났다. 같은 설정으로 두 번 다시 돌려 둘 다 기준과 차이 0.
