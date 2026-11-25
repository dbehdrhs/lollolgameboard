# rig 0.7.7 큐 인터페이스 조사 (dev, 2026-11-24)

조사 방법: `rig --version`, `rig queue create --help`, `rig queue show --help`, 존재하지 않는 ID에 대한 `rig queue show`(읽기 전용), 이미 있는 내 row에 대한 `rig queue show --json`, 설치된 CLI·daemon 소스(`~/.local/lib/node_modules/@openrig/cli`)의 읽기.
**실제 row는 만들지 않았다.** 아래 "같은 --id 재전송" 동작은 소스 근거이고 실측이 아니다.

## 버전
`rig --version` → `0.7.7 (f3d8bac4)`

## create
```
rig queue create --id <qitemId> --source <s> --destination <seat> --priority routine|urgent|critical \
  --summary <text> --body-file - [--tags a,b] [--mission m] --full --json   # 본문은 stdin
```
- `--id`: help 원문 "Retry identity: reuse for the same create after an unknown outcome; otherwise generated and printed before sending".
- `--source`: "Declared source outside a managed seat (recorded as claimed:v1); **the managed seat env takes precedence**". CLI 소스: `OPENRIG_SESSION_NAME`(또는 `RIGGED_SESSION_NAME`)가 있으면 `--source`를 보내지 않고 그 좌석이 source가 된다(`dist/commands/queue.js` 803·866행).
- `--body-file -`: 여러 줄 본문을 stdin으로 넘긴다(셸 백틱 깨짐 방지, help 원문).
- `--full --json`: 압축 receipt 대신 row 전체를 한 줄 JSON으로 출력한다. orchestrator는 이 출력의 `qitemId`, `state`, `closureReason`, `closureRequiredAt`, `destinationSession`만 읽는다.
- 종료 코드(`printResult`): HTTP 400대 → 1, 500대 → 2, 성공 → 0. 오류 본문은 `{"error":"<code>", ...}`.

### 같은 --id로 다시 보냈을 때 (소스 근거, 미실측)
daemon `domain/queue-repository.js` 1315–1352행:
- 같은 ID의 row가 이미 있고 **destination과 source가 같으면**: 새 row를 만들지 않고 기존 row를 그대로 돌려준다(성공, exit 0). 두 번째 이벤트·nudge도 없다.
  - 본문이 다르면 기존 row를 바꾸지 않고 `createWarning: qitem_body_not_saved`를 붙여 돌려준다(CLI가 stderr에 경고).
- destination 또는 source가 다르면: `qitem_id_reuse` 오류, HTTP 409 → CLI exit 1. 덮어쓰지 않는다.
- CLI는 응답 유실(timeout/연결 끊김/해석 불가) 때 같은 ID로 한 번 `show`해서 확인하고, 없으면 "같은 --id와 같은 필드로 다시 보내라"고 안내한다(`queue.js` 849–858행). "없음이 커밋 안 됨을 뜻하지 않는다"고 명시한다.
- 허용 ID 형식: CLI·daemon 소스에서 qitemId 형식 검사(정규식·길이)를 **찾지 못했다(미확인)**. 기본 생성 ID는 `qitem-YYYYMMDDHHMMSS-<16hex>`. orchestrator는 보수적으로 `[a-z0-9-]`, 96자 이하만 쓴다.

**orchestrator에 주는 의미**
1. 같은 이슈는 항상 같은 ID로 보내므로, 상태 파일이 사라지거나 응답이 유실돼도 row는 1개다.
2. 단, **source가 매번 같아야 한다.** 관리 좌석 셸에서 돌리면 그 좌석이 source가 되어 `qitem_id_reuse`가 난다. 그래서 orchestrator는 좌석 환경변수를 지우지 않고(출처 위장 금지), 그 좌석이 `source_session`과 다르면 배정을 거절한다(exit 4).
3. 재시도 때 본문이 달라지면 저장되지 않으므로, 첫 전송 전에 payload 전체를 상태 파일에 저장하고 재시도에 그대로 쓴다.

## show
```
rig queue show <qitemId> --json
```
- 있으면 exit 0, row JSON(필드: `qitemId, state, destinationSession, sourceSession, priority, closureReason, closureRequiredAt, claimedAt, ...`, 본문은 미리보기). 실측: 내 row `qitem-20261124093207-5fa03dda`.
- 없으면 exit 1, `{"error":"qitem_not_found","hint":"..."}` (실측: `qitem-does-not-exist-xyz`).

## 큐 상태 값
daemon `QUEUE_STATES`: `pending, in-progress, done, blocked, failed, denied, canceled, handed-off`.
`TERMINAL_QUEUE_STATES = ["done", "handed-off"]`.
- 실제 CLI 출력(claim·block 응답)에서는 `parked`, `working`, `needs-input`도 보였다(reviewer 확인, docs/review.md §4). 열린 상태로 추적한다.

orchestrator의 분류(10:10Z 정정, reviewer 결함 1):
| 분류 | 상태 | 추적 | overdue | redispatch |
|---|---|---|---|---|
| 완료 | done, handed-off | 멈춤 | 아님 | 허용 |
| 닫힘(완료 아님) | canceled, denied, failed | 멈춤 | 아님 | 허용 |
| 열림 | 그 밖의 모든 값(pending, in-progress, blocked, parked, working, needs-input, 알 수 없는 값) | 계속 | 계산 | 거부 |

status에는 닫힌 row가 `closed:<state> (not completed)`로 보여 done과 구분된다.

## 미확인
- 같은 `--id` 재전송의 실제 응답·종료 코드(실제 row를 만들지 않으라는 지시로 실측하지 않음).
- qitemId 허용 문자·최대 길이에 대한 daemon 측 검사 유무.
- `--source` 없는 외부 셸에서 source가 `claimed:v1` 형태로 어떻게 저장되는지의 정확한 문자열. orchestrator는 같은 값을 매번 보내므로 결과에 영향이 없다.
