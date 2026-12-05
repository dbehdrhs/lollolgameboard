# 롤롤FC 게임보드

축구 경기 영상과 2D 전술판을 연결하는 경기 리뷰·분석 서비스 프로젝트.

- Windows 작업 폴더: `C:\Users\user\Documents\project\lollolfcGameBoard(축구 영상 분석)`
- WSL 작업 폴더: `/mnt/c/Users/user/Documents/project/lollolfcGameBoard(축구 영상 분석)`
- 전용 OpenRig 이름: `lollolfc`

기획 맥락은 [프로젝트 인계서](docs/project-brief.md), 구성 요청은 [운영자 요청](docs/openrig-setup-request.md)을 참고한다. 구성 검증 결과는 `docs/openrig-setup-report.md`에 기록한다.

실제 제공 영상으로 동작하는 로컬 예제를 구현했다. Windows에서 **start-local.cmd를 더블클릭**하고 [http://127.0.0.1:8765](http://127.0.0.1:8765)를 연다. 창을 열어 둔 동안 실행되며 Ctrl+C로 종료한다. 기존 WSL Ubuntu의 userh 계정과 Python 표준 라이브러리를 이용한다. 새 패키지 설치는 필요 없다.

프로젝트 폴더에서 PowerShell로 실행해도 된다.

```powershell
.\start-local.cmd
```

기존 서버가 같은 포트를 사용 중이면 중복 실행하지 말고 위 주소를 연다. 영상 탐색을 위해 HTTP 서버가 필요하므로 app/index.html을 직접 여는 방식은 지원하지 않는다.

## 사용하는 방법

1. 1Q–4Q를 선택한다. 첫 진입은 1Q 00:30이며 실제 파일이 재생된다. 재생/일시정지·배속·타임라인·시각 입력으로 탐색한다.
2. 영상을 멈추고 등번호를 입력한다. **A팀 선수 / B팀 선수 / 공**을 누른 뒤 판을 클릭해 놓는다. 팀 소속은 아직 확정되지 않아 A/B로 표시한다.
3. 위치는 클릭한 영상 시각에 수동 기록되고 자동 저장된다. 선수는 드래그하거나 명단에서 선택한 뒤 이동 버튼 또는 판 위 선수에 초점을 둔 상태의 Shift+방향키로 이동한다. 영상 단축키(영상 분석 모드, 입력칸 밖): Space 재생/일시정지, ← 10초 뒤로, → 10초 앞으로. 실수는 실행취소/다시실행으로 복구한다.
4. 장면 이름·태그·메모를 입력해 저장한다. 목록에서 장면을 누르면 해당 시각으로 이동하며 메모도 수정할 수 있다.
5. **현재 배치로 작전 만들기**를 눌러 독립 가상안을 만든다. 선수 이동과 두 점 동선 그리기를 해도 분석 원본은 바뀌지 않는다. 영상 분석으로 돌아가 원본을 비교한다.
6. 새로고침해도 같은 브라우저의 자료가 복원된다. 다른 기기로 옮기거나 백업하려면 **JSON 내보내기 / 불러오기**를 사용한다.

기록하지 않은 시각에는 위치가 보이지 않는다. 이전 배치를 사용하려면 **이전 기록 복사**를 명시적으로 누르고 현재 영상에 맞춰 고친다. 쿼터 변경 시 실행취소 이력은 새로 시작하지만 저장된 장면/위치/작전은 유지된다. 분석판은 경기장 보정이나 자동 투영을 하지 않는 수동판이다.

## 저장과 제한

- 저장 위치는 이 주소의 브라우저 localStorage다. 시크릿 모드 종료·브라우저 자료 삭제·주소/포트 변경 시 접근할 수 없거나 삭제될 수 있으므로 JSON 백업을 권한다. 서버는 사용자가 만든 기록을 저장하지 않는다.
- 영상은 원본 video/에서 읽기만 하며 외부로 전송하지 않는다. JSON에는 위치·장면·작전만 들어가고 영상은 포함되지 않는다.
- 자동 추적, 실제 경기장 보정, 선수 식별, 정밀 거리/속도, 작전 애니메이션, 로그인·원격 공유, 공개 배포는 아직 없다.
- 0.04초는 이동 요청 간격이다. 프레임 단위 정확도를 보장하지 않는다.
- 현재 앱은 제공된 한 경기·4쿼터 전용이다. 임의 경기 파일을 관리하는 일반 제품이나 동시 편집 서비스는 아니다.

## 검증과 문서

[구현·자체 검증 기록](docs/mvp-independent-verification.md)에 실행 결과와 제한을 남겼다. OpenRig PM의 독립 검수 완료를 뜻하지 않는다. PM은 사용량 한도와 개발 배정 차단 상태여서 이번 코드는 현재 대화 담당이 직접 작성했다.

WSL 프로젝트 폴더에서 검증을 다시 실행할 수 있다.

```sh
node --test tests/model.test.mjs
python3 -m unittest discover -s tests -p 'test_*.py'
python3 qa/check_http.py
```

마지막 HTTP 검사는 앱 서버가 실행 중이어야 한다. 과거 [화면 기획](docs/screen-layout-plan.md)과 [기획 미리보기 검토](docs/screen-layout-verification.md)는 설계 자료이며 현재 구현 결과와 구분한다.

2026-11-14 [유사 서비스와 시장 조사](docs/research/market-research-2026-11-14.md)를 추가했다. 경쟁 서비스 11개 제품군의 기능·공개 가격·입력 조건과 국내 고객 검증 계획을 정리했다.

## 라이브와 개발 (#47, 2026-12-04)

사용자가 평소 쓰는 앱(라이브)과 개발 중인 앱을 나눈다.

### 흐름
1. **작업:** dev가 `develop`에서 `issue-NN` 브랜치를 만들어 작업한다.
2. **develop:** 리뷰 통과와 사용자 확인(이슈 닫음)이 끝나면 PM이 `develop`에 올린다. 사용자 확인은 개발 앱(8790)에서 한다.
3. **라이브 적용:** 사용자가 '라이브 적용'을 지정하면 PM이 `develop`을 통째로 `main`에 옮긴다. 기능을 골라 옮기지 않는다.
   - 라이브에 무엇이 보일지는 기능 스위치 `app/release.json`이 정한다.

### 두 서버
| | 폴더 | 주소 | 띄우기 |
|---|---|---|---|
| 라이브 | `C:\Users\user\Documents\project\lollolfc-live` (`main`만 담은 git worktree) | http://127.0.0.1:8765 | 그 폴더의 `start-live.cmd` |
| 개발 | 이 프로젝트 폴더 | http://127.0.0.1:8790 | 이 폴더의 `start-dev.cmd` |

- **두 서버를 동시에 띄울 수 있다.** 같은 포트로 두 번 띄우지는 않는다. 예전 `start-local.cmd`도 8765를 쓰니, 라이브로 바꾼 뒤에는 쓰지 않는다.
- **라이브 서버는 `--read-only`로 뜬다.** POST(영상 저장·채점 저장)를 거부하므로 라이브 폴더에서는 자료를 쓰지 않는다.
- **라이브 폴더의 자료는 복사본이 아니다.** `video\`, `app\auto\`, `app\auto-v5\`는 이 프로젝트 폴더를 가리키는 Windows 디렉터리 연결(junction)이다. 영상과 분석 자료가 양쪽에서 같다.
  - serve_local은 `/app/auto*/` 요청을 그 연결 폴더 기준으로 확인한다.
- **브라우저 저장(localStorage)은 주소마다 따로다.** 8765(라이브)의 기록은 8790(개발)에 보이지 않고, 반대도 같다. 옮길 때는 파일 › JSON 내보내기/불러오기를 쓴다.

**라이브 폴더 갱신** (`main`이 바뀐 뒤, PM)

```sh
cd /mnt/c/Users/user/Documents/project/lollolfc-live
git fetch origin && git checkout --detach origin/main
```

- 라이브 폴더를 처음 만드는 방법은 `docs/design/release-47.md`에 있다. 연결은 `New-Item -ItemType Junction`으로 만든다.

**git 밖 생성물 `tracklinks` (#53, `main` 갱신 때)**
- `app/auto-v5/tracklinks-q1..4.json`(추적 잇기 실험 자료)은 git에 없다. 라이브 폴더에는 `app\auto-v5` 연결로 보이며, 개발과 라이브가 같은 파일을 쓴다.
- `main`에 `analysis/track_relink.py`의 `export5` 변경이 들어오면 개발 폴더에서 다시 만든다(CPU만 쓴다).
  ```sh
  cd "/mnt/c/Users/user/Documents/project/lollolfcGameBoard(축구 영상 분석)"
  python3 -m analysis.track_relink export5   # 입력: analysis/work/issue53/links4-q*.json, one-q*.json, app/auto-v5/players-q*.json
  ```
- `one-q*.json`이 없으면 먼저 `analysis/train/.venv/Scripts/python.exe -m analysis.track_relink one5`를 돌린다(영상을 읽기만 한다).
- 다시 만들면 개발과 라이브가 함께 바뀐다. 6판 파일(`number_keys` 있음)은 5판 앱 코드도 읽지만, 5판 코드는 `number_keys`를 무시하고 묶음 전체에 번호를 붙인다. 그래서 `main`이 6판 코드가 된 뒤에 다시 만든다.

### 기능 스위치 `app/release.json`
| 상태 | 라이브 화면 |
|---|---|
| `live` | 모두에게 보인다. 켜고 끄는 칸이 있는 기능은 '실험' 표시 없이 '표시 레이어' 일반 칸에 둔다. 기본 꺼짐은 그대로다. |
| `experimental` | '실험 기능' 묶음 안에 있고 기본 꺼짐이다. 늘 보이던 화면 기능(A–B, 코치 지시, 링크 재생 등)은 묶음 안의 켜기 칸을 켜야 보인다. |
| `hidden` | 개발 모드(`?dev=1`)에서만 보인다. 화면 요소, 단축키, 자료 받기가 모두 꺼진다. |

- `fixed: true` 항목(#27·#32·#33·#36)은 화면 구조라 스위치가 없다. 늘 `live`다.
- **파일이 없거나 깨지면** 모든 기능이 지금 화면(각 기능의 기본값)으로 돌아간다. 틀린 항목만 기본값으로 돌아가고, 개발자 콘솔에 `[#47 release]`로 알린다.
- **개발 설정:** 개발 폴더에만 있는 `app/release.local.json`(`{"apply": false}`, git에 올리지 않음)이 있으면 `hidden` 기능도 실험 묶음에 보여 시험할 수 있다.
  - 라이브 설정 그대로 보려면 주소에 `?release=live`를 붙인다.
- **점검:** `python3 scripts/analysis_probe.py appcheck … --release live|dev [--rel 기능=상태 …]`
  - 리뷰는 개발 설정(`--release dev`)과 라이브 설정(`--release live`) 둘 다로 한다.
  - 기능 스위치 점검은 `tests/app_issue47_check.js`다.
- **새 기능을 만들 때:** `app/release.mjs`의 `FEATURES`와 `app/release.json`에 항목을 더한다. 화면 요소에는 `data-feature="기능"`을 단다. 단축키와 자료 받기는 `feat.on('기능')`으로 막는다.

### 실시간 분석을 라이브에 올릴 때 (#60)
`realtime-analysis`는 지금 `experimental`이다. 라이브 폴더에서 켜면 '검출 모델을 불러오지 못했습니다'가 뜬다. 모델이 git 밖(`.gitignore`의 `analysis/models/`)이라 라이브 폴더에 없기 때문이다.

| 파일 | git | 라이브 폴더 |
|---|---|---|
| `analysis/browser/realtime_r1.mjs`, `detect_core.mjs` | 있음 | `main` 갱신으로 들어온다 |
| `analysis/models/rfdetr_base-7b18fa8/model.onnx` (103 MB 폴더) | 없음 | 연결이 필요하다 |
| `analysis/models/onnxruntime-web-1.31.1/` (56 MB, `.wasm` 포함) | 없음 | 연결이 필요하다 |

- 연결은 다른 자료처럼 디렉터리 연결로 한다. 복사하지 않는다(PowerShell, 라이브 폴더에서).
  `New-Item -ItemType Junction -Path analysis\models -Target C:\Users\user\Documents\project\lollolfcGameBoard(축구 영상 분석)\analysis\models`
- `serve_local.py`는 `/analysis/models/`·`/analysis/browser/`를 읽기만으로 연다. `--read-only` 라이브 서버에서도 그대로 쓸 수 있다.
- 연결 뒤 라이브 설정(`?release=live`가 아닌 8765)에서 실시간 분석이 모델을 불러오는지 확인한다. 아직 확인하지 않았다.
