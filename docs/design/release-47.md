# #47 라이브(main)·개발(develop) 분리: 기능 스위치와 라이브 폴더 (dev, 2026-12-04)

- 사용자 결정(12-04 '1 예, 2 가, 3 올림'): 라이브에는 사용자가 '라이브 적용'을 지정한 기능만 보인다.
- 흐름과 서버 띄우는 법은 README '라이브와 개발'에 있다. 이 문서는 정한 것, 만드는 법, 점검 결과를 적는다.

## 1. 기능 스위치 `app/release.json`

### 1.1 상태의 뜻 (dev가 정함, PM·사용자가 바꿀 수 있음)

이슈는 live/experimental/hidden 세 상태만 정했다. 기능의 종류에 따라 아래처럼 해석했다.

| 종류 | live | experimental | hidden |
|---|---|---|---|
| **ui**(늘 보이던 화면 기능: A–B, 코치 지시, 전체 화면, 링크 재생, 가져오기 안내, 3D) | 지금처럼 보인다 | 숨긴다. '실험 기능' 묶음에 켜기 칸(기본 꺼짐)을 새로 둔다. 켜면 보이고 단축키가 살아난다 | 화면 요소, 단축키, 자료 받기가 모두 꺼진다 |
| **toggle**(켜고 끄는 칸이 있는 기능: 공 추적, 선수 표시, 이벤트, 속도, 팀 추정) | 칸이 '표시 레이어' 일반 줄로 옮겨진다. '실험' 표시와 실험 안내 줄은 없다. 기본 꺼짐 | 지금처럼 실험 묶음 안, 기본 꺼짐 | 칸이 보이지 않는다. 켜져 있었으면 끈다(자료 받기 없음) |
| **fixed**(#27·#32·#33·#36 화면 구조) | 늘 live다. 스위치가 없다 | — | — |

- **개발 모드(`?dev=1`)** 에서는 hidden 기능도 보인다. ui는 live처럼, toggle은 실험 묶음에 놓인다. #36과 같은 원칙이다.
- **개발 설정(`release.local.json {"apply": false}` 또는 `?release=dev`)** 에서는 hidden을 experimental로 본다. 그래서 사용자가 8790에서 라이브에 없는 기능도 켜 볼 수 있다.
- **`ball-track-ft`(#25)** 는 개발 패널 항목이다. hidden만 쓸 수 있다.
- **#33 타임라인** 은 영상 이동의 주 수단이라 숨기지 않는다(fixed). 그 위의 기능은 각자 스위치를 따른다.
  - A–B 손잡이·띠·저장 구간 줄은 `ab-repeat`.
  - 체크포인트 줄은 `coach-notes`.
  - 이벤트 줄은 `game-events`.
  - 자료 품질 줄은 `ball-track`.
- **처음 값은 지금 화면과 같다.** `tests/release.test.mjs`가 release.json과 코드 기본값이 같은지 확인한다.

### 1.2 구현
- `app/release.mjs`
  - 기능 목록(`FEATURES`: id·이슈·이름·종류·기본값), 파일 읽기, 검사, 덮어쓰기, `createFeatureGate().on(id)`.
  - 파일이 없거나 깨지면 모두 기본값이다. 항목이 틀리면 그 항목만 기본값이고, 콘솔에 `[#47 release]`로 알린다.
- `app/main.mjs`
  - 다른 모듈을 만들기 전에 스위치를 읽는다(최상위 await).
  - `applyFeatures()`: `data-feature` 요소에 `data-feat-off`를 달고, toggle 칸을 옮기거나 숨기고, 실험 켜기 칸을 만든다.
  - 기능별로 막은 곳:
    - `[` `]` 단축키, 타임라인 A–B 상태(`get()`이 빈 구간과 빈 저장 구간을 준다), `onRange`
    - `F` 키, 영상 두 번 누르기(`minimap.mjs enabled`)
    - 코치 지시 `getNotes`
    - `playYouTube`
    - 3D 단추와 저장된 3D 보기
  - 실행 중에 실험 켜기 칸을 끄면 그 기능의 상태(A–B 구간, 3D, 링크 재생, 전체 화면)를 정리한다.
- `app/timeline.mjs`: `canRange`. A–B가 꺼지면 막대를 끌어도 구간을 만들지 않고, 누른 자리로 이동만 한다.
- `app/index.html`
  - `data-feature`: 링크 재생 칸, 안내, 영상 아래 링크 안내, 체크포인트 줄, 지시 그리기, 지시 요약, A–B 정보 줄, 저장 구간, 전체 화면 단추, 단축키 안내의 `[ ]`·`F/M` 부분, 3D 단추와 3D 도구.
- `app/styles.css`: `[data-feat-off]{display:none!important}`.
- 프로브: `appcheck --release live|dev`, `--rel 기능=상태`(여러 번). 앱 주소 `?release=…&rel_기능=상태`로 넘긴다.

## 2. 라이브 폴더와 두 서버

- **라이브 폴더:** `C:\Users\user\Documents\project\lollolfc-live`
  - `lollolgameboard` 저장소의 git worktree이고, `origin/main`의 detached HEAD다.
  - 로컬 `main`은 원래 checkout이 쓰고 있어서 같은 브랜치를 두 번 쓸 수 없다.
  - 처음 만든 명령: `git worktree add --detach ../lollolfc-live origin/main`
- **연결(junction, 복사 아님):** `video`, `app\auto`, `app\auto-v5` → 이 프로젝트 폴더. PowerShell(UTF-8 BOM 스크립트)로 만들었다.

```powershell
$src='C:\Users\user\Documents\project\lollolfcGameBoard(축구 영상 분석)'; $dst='C:\Users\user\Documents\project\lollolfc-live'
foreach($d in 'video','app\auto','app\auto-v5'){ New-Item -ItemType Junction -Path (Join-Path $dst $d) -Target (Join-Path $src $d) }
```

- WSL git에서는 연결이 심링크로 보여 `.gitignore`의 `app/auto/`에 걸리지 않는다. 그래서 저장소 공통 `info/exclude`에 `/video`, `/app/auto`, `/app/auto-v5`를 더했다.
- **serve_local:** 165행 밖을 최소한으로 고쳤다. 예전 165행 `except ConnectionError:pass`는 내용이 같고, 위에 두 줄이 생겨 167행으로 옮겨졌다.
  1. `/app/auto/`, `/app/auto-v5/` 요청은 그 연결 폴더 기준으로 경로를 확인한다. 원래는 `APP` 기준이라 연결 대상이 밖으로 풀려 404였다.
  2. `--read-only`: POST(영상 저장·채점 저장)를 403으로 거부한다. 라이브 서버는 이것으로 뜬다.
  - 포트는 기존 `--port`를 쓴다.
- **서버 띄우기:** 라이브는 `start-live.cmd`(8765, `--read-only`), 개발은 `start-dev.cmd`(8790)다. 둘 다 ASCII 전용 cmd다.

## 3. 점검 결과

- **단위:** `tests/release.test.mjs` 6개
  - 처음 값 = 기본값
  - 틀린 항목·모르는 기능·고정 기능
  - 파일 없음·깨짐·빈 파일
  - 개발 설정·라이브 설정
  - `?dev=1`
  - 덮어쓰기
  - node 전체 166 통과.
- **기능 스위치** (`tests/app_issue47_check.js`, `--release live`): #26 코치 지시, #39 이벤트, #40 링크 재생 × live/experimental/hidden × 1440·390, 18회 모두 통과.
  - **hidden**
    - 요소가 모두 꺼진다.
    - #39는 `events-q*.json`을 받지 않는다.
    - #40은 링크 재생 칸이 사라지고 #41 안내는 남는다.
    - 실험 켜기 칸은 없다.
  - **experimental**
    - ui 기능(#26·#40)은 실험 묶음 안의 켜기 칸(기본 꺼짐)으로 나타난다. 켜면 보이고, 끄면 다시 숨는다.
    - #39는 지금처럼 실험 묶음 안에 있다.
  - **live**
    - #26·#40은 지금 그대로다.
    - #39는 '표시 레이어' 일반 줄로 옮겨지고 '실험' 표시가 없다. 켜면 이벤트 줄이 나오고 자료를 받는다.
  - 모든 경우 가로 넘침 0, 외부 요청 0이다. 기본 Tab 정지는 21이고, 지시 그리기가 꺼지면 20이다.
  - 추가 4회도 통과했다.
    - A–B hidden: `[` `]`를 눌러도 구간이 생기지 않는다.
    - A–B live: 구간이 생긴다.
    - 전체 화면 hidden: 단추와 `F/M` 안내가 숨는다.
    - 개발 설정(`--release dev`)에서 hidden인 코치 지시: 실험 켜기 칸이 생긴다.
- **실제 파일 바꾸기**
  - 프로젝트 폴더 `app/release.json`에서 #39와 #26을 hidden으로 바꾸고 주소 덮어쓰기 없이 열었다. 둘 다 사라졌다.
  - 파일을 깨진 JSON으로 바꾸면 모두 기본값으로 돌아갔다(#26 live).
  - 원래 파일로 되돌렸다.
- **처음 값 회귀** (44회, #44 회귀와 비교)
  - 차이는 재생 시각 ±0.02초, 무작위 id, 표본 수 같은 측정 잡음뿐이다.
  - 불리언 차이는 0이다. y40은 YouTube 헤드리스 흔들림이다.
  - python 179 통과.
- **두 서버**
  - 라이브 폴더 serve_local(8766에서 시험, `--read-only`): `/`, `/app/auto-v5/index.json`, `/api/videos`, 영상 Range 요청 → 200/206. POST → 403.
  - 라이브 폴더 안에서 #41 점검(통과, Tab 21)과 #34 점검(선수 자료 표시)을 돌렸다. 영상과 자료가 연결로 보인다.
  - 개발 serve_local 8790: 같은 자료와 `release.json`, `release.local.json`이 보인다.
  - 시험 뒤 두 서버를 내리고 라이브 폴더를 깨끗한 상태로 되돌렸다.
- **자료 md5** `82ba91ed…` 그대로다. 라이브 폴더에서 자료를 쓰지 않았다.

## 4. 남은 것 (사용자·PM)

1. **8765를 라이브로 바꾸기(사용자):** 지금 8765는 12-01부터 프로젝트 폴더에서 `start-local.cmd`로 뜬 서버다. dev는 사용자가 쓰는 서버를 멈추지 않았다.
   1. 그 창을 Ctrl+C로 닫는다.
   2. `lollolfc-live\start-live.cmd`를 연다.
   3. 개발 확인용으로 프로젝트 폴더의 `start-dev.cmd`를 연다.
   - 주의: 라이브 폴더의 `start-live.cmd`와 serve_local 수정은 이 커밋이 `main`에 간 뒤에 생긴다. 그 전까지는 라이브 폴더에서 다음 명령으로 띄울 수 있다(영상은 보이지만 `app/auto*` 자료는 404).
     `wsl.exe -d Ubuntu -u userh --cd C:\Users\user\Documents\project\lollolfc-live --exec python3 -u scripts/serve_local.py`
     그래서 **라이브 적용 한 번(develop → main)이 있어야 라이브가 완성된다.**
2. **브라우저 기록:** 지금까지의 기록은 8765 주소에 있으므로 라이브(8765)에 그대로 남는다. 8790은 빈 상태에서 시작한다. 옮기려면 JSON 내보내기/불러오기를 쓴다.
3. **PM:** 기능별 live/experimental/hidden 목록을 사용자에게 받는다. 이 문서 1.1의 상태 해석이 맞는지도 함께 확인한다.
