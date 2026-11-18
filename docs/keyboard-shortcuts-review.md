# 영상 단축키 변경 검토 (PM)

- 작성: `pm-lead@lollolfc`, 2026-11-14
- PM row: `qitem-20261114085909-7e17f5eddc5e4e15` (출처 `external-lollolfc-hotkeys`)
- 개발 row: `qitem-20261114090123-2430feb6a62db21c` (출처 같음, `dev-developer@lollolfc` 대상)
- 상태: **완료.** 개발 구현, PM 코드 검토·자동 테스트, reviewer 독립 QA(7개 항목 통과, 결함 없음, 2026-11-16)를 마쳤다. 아래 "독립 QA 결과" 참고.

## 요구 (사용자 지시, 큐 본문 기준)

- Space: 재생/일시정지
- →: 10초 앞으로, ←: 10초 뒤로 (0초~영상 끝 범위 안에서)
- 모든 작업은 OpenRig를 통해 진행

PM은 이 지시를 사용자에게서 직접 듣지 않았다. `external-lollolfc-hotkeys`가 보낸 큐 본문이 근거다.

## 변경 전 기준선 (2026-11-14 10:5x Z, PM 직접 확인)

**테스트 재실행** (프로젝트 폴더, WSL)

| 명령 | 결과 |
|---|---|
| `node --test tests/model.test.mjs` | 18개 중 18 통과, 실패 0 |
| `python3 -m unittest discover -s tests -p 'test_*.py'` | 3개 실행, OK |

`qa/check_http.py`는 서버 실행이 필요해 이번에는 돌리지 않았다. 브라우저 확인도 하지 않았다.

**현재 키보드 동작** (코드 읽기 기준, `app/main.mjs`)

- 전역 영상 단축키는 없다. `document`/`window` 수준 keydown 처리기가 없다.
- 키 처리기는 경기장 판(`#pitch`) 안의 선수 토큰에만 있다(91행). 토큰에 초점이 있을 때 ←→↑↓로 선택 선수를 0.01(정규화 좌표)씩 옮기고 `preventDefault` 한다.
- 영상 시각 이동은 `video.currentTime`을 0과 `duration` 사이로 제한한다(24·31행). 작전 모드에서는 시각 변경을 막고 안내 문구를 띄운다(24행). 새 단축키도 이 경로를 재사용하면 수락 기준 1·4와 맞는다.
- 도움말 문구: `app/index.html` 29행 "판 위 선수에 초점을 두고 방향키로도 이동할 수 있습니다", `README.md` 26행 "이동 버튼/방향키로 이동한다". 바뀐 조작에 맞춰 수정해야 한다.

## 검토 포인트

수락 기준 원문은 PM row 본문에 있다. 기준선에서 본 충돌 지점은 다음과 같다.

1. **선수 이동과 화살표 충돌.** 토큰에 초점이 있을 때 ←→가 선수 이동과 영상 이동을 둘 다 하면 안 된다. 요청 권고대로 일반 ←→는 영상 탐색으로 하고 선수 미세 이동은 Shift+방향키와 화면 버튼으로 옮긴다. ↑↓의 기존 동작은 그대로 둔다.
2. **Space의 이중 실행.** 버튼에 초점이 있을 때 Space는 브라우저 기본 동작으로 그 버튼을 누른다. 단축키와 겹치면 "버튼 클릭 + 재생 토글"이 함께 일어날 수 있다. 어떤 요소에서 가로챌지 정해서 테스트해야 한다.
3. **입력 중 예외.** 장면 이름·메모(input/textarea), 태그·쿼터 선택(select), 등번호 입력, IME 조합 중(`isComposing`)에는 가로채지 않는다.
4. **작전 모드.** 기준 시각 고정 규칙을 따른다. 단축키가 시각을 바꾸지 않고 기존 안내 문구를 재사용한다.
5. **키 반복.** 키를 누르고 있을 때 ←→가 10초씩 연속 이동할지, Space 반복을 무시할지 정해야 한다. 어느 쪽이든 테스트로 고정한다.

## 구현 후 PM 검토 (2026-11-15 04:0x Z)

개발 보고: `qitem-20261115040500-70b6f98c`. 개발은 영상 분석 개발 row가 배정 차단으로 아직 없어서, 실행 가능한 유일한 작업이던 이 row를 먼저 처리했다고 밝혔다. 영상 분석 우선 원칙과 충돌하지 않는다.

**변경**: 신규 `app/shortcuts.mjs`(판단 순수 함수), `app/main.mjs` 118–124행(전역 keydown/keyup, 토큰의 일반 ←→는 영상 이동으로 넘기고 선수 이동은 Shift+방향키), `app/index.html` 도움말, `README.md` 26행, 신규 `tests/shortcuts.test.mjs`. README 문구는 개발이 단축키 범위에서 직접 고쳤고 PM이 확인했다.

**테스트 재실행 (PM, WSL, node 22.23.4)**

| 명령 | 결과 |
|---|---|
| `node --test tests/model.test.mjs tests/shortcuts.test.mjs` | 30개 중 30 통과 |
| `python3 -m unittest discover -s tests -p 'test_*.py'` | 3개 OK |

(`node --test tests/`처럼 폴더를 넘기면 이 node에서는 모듈을 찾지 못해 실패한다. 테스트 결함이 아니라 호출 방식 문제다.)

**검토 포인트 대응 (코드 읽기 기준)**
1. 화살표 충돌: 해결. 일반 ←→는 영상, Shift+방향키는 선수. ↑↓는 그대로.
2. Space 이중 실행: keydown과 keyup 모두 `preventDefault`라 초점 버튼이 눌리지 않는다.
3. 입력 예외: INPUT(슬라이더 포함)·TEXTAREA·SELECT·contenteditable·IME(`isComposing`/229)·Ctrl/Alt/Meta/Shift는 가로채지 않는다.
4. 작전 모드: 시각·재생을 바꾸지 않고 기존 안내 문구를 띄운다.
5. 키 반복: Space 반복은 무시하고 기본 동작만 막는다. ←→ 반복은 10초씩 계속 이동한다. 둘 다 테스트로 고정했다.

이동 범위는 0~duration으로 제한하고, 재생 중 이동하면 재생을 유지한다. PM은 실제 브라우저 확인은 하지 않았다(개발은 Chrome 실제 키 입력 검증을 보고).

**QA 배정**: `qitem-20261115040542-fac38111966c3d67` → `product-reviewer@lollolfc`. PM row는 이 QA row에 걸어 보류했다.

**QA 대기 (04:09Z)**: reviewer(Codex)가 착수했으나 native 실행 허가 창에서 멈춤. 요청 명령은 `powershell.exe -NoProfile -NonInteractive -Command '$PSVersionTable.PSVersion.ToString()'`이고, 사유는 실제 브라우저 QA를 위한 PowerShell 확인이다(기본 실행에서 WSL 소켓 오류). PM은 다른 좌석의 허가를 사용자 대신 승인하지 않는다. 사용자 응답 대기(깨우기 확인 row `qitem-20261115040908-c2e29966`는 사용자 보고로 종료).

## 독립 QA 결과 (2026-11-16 09:48Z)

reviewer(Claude Code로 바뀐 뒤의 occupant) 보고는 `qitem-20261116094812-bd92ef40`, 문서는 [hotkeys-qa.md](reviews/product-reviewer/hotkeys-qa.md)다.

- **방법**
  - 실제 1Q 영상, `serve_local.py`, Windows Chrome 157 headless를 썼다.
  - CDP `Input.dispatchKeyEvent`로 신뢰된 입력 이벤트를 보냈다. 그래서 버튼 기본 클릭과 입력칸 문자 입력도 함께 검증됐다.
  - 재현: `node qa/hotkeys/hotkeys-qa.mjs`, 결과 `qa/hotkeys/hotkeys-result.json`.
- **결과**: 7개 항목 모두 통과, 결함 없음.
  - 24단계 중 23단계를 통과했다. 나머지 1건은 선수를 선택하지 않아 슬라이더가 숨겨진 테스트 설정 오류이고, 정상 경로(3d2)는 통과했다.
  - Space: 초점 버튼이 눌리지 않는다(click 0). 길게 눌러도 재생 1회다.
  - ←/→: 30→40→30초, 5→0초, 끝 근처 → 끝. 재생 중 이동해도 재생이 유지된다.
  - 입력칸·select·슬라이더·수정키 조합에서는 가로채지 않는다.
  - 토큰 초점: 일반 →는 영상만, Shift+→는 선수만 움직인다.
  - 작전 모드: 시각과 재생이 고정된다.
- **미확인**
  - 실제 한글 IME 조합(CDP로 `isComposing`을 만들 수 없어 keyCode 229 경로만 봤다)
  - 헤드 있는 창, 다른 브라우저
  - 사람 눈으로 본 도움말 렌더링
- **관찰(결함 아님)**
  - 토큰 초점에서 일반 →를 누르면 기존 seek가 선택을 해제해 초점이 빠진다.
  - 끝 상태에서 Space를 누르면 브라우저 규칙에 따라 처음부터 재생될 수 있다(미측정).
  - ↑↓는 Shift 없이도 선수를 옮기는데, 도움말이 더 보수적으로 적혀 있다.
- **PM 마무리**
  - README 26행은 이미 실제 동작과 일치한다(QA 7항 확인). 그래서 수정하지 않았다.
  - `AGENTS.md`에 현황 문단을 추가했다.
  - PM row `qitem-20261114085909-7e17f5eddc5e4e15`를 닫는다.

## 다음 순서 (완료된 계획, 이력)

1. 개발 완료 보고를 받으면 변경 부분을 읽고 위 테스트 두 개와 새 테스트를 다시 실행해 이 문서에 결과를 적는다.
2. `product-reviewer@lollolfc`에 독립 QA row를 배정한다. 범위: Space 토글, 좌우 10초와 경계, 입력·IME·수정키·반복키 예외, 선수 이동 충돌, 작전 시각 고정. reviewer 안건 `qitem-20261114091018-9b33e0c6701769c7`에서 승인했다.
3. QA 결과를 확인한 뒤 PM이 `README.md`의 조작 설명과 `AGENTS.md`의 현황을 갱신하고 PM row를 닫는다.
