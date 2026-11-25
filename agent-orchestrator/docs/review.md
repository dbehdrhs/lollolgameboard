# agent-orchestrator 독립 검증 (reviewer)

- row: `qitem-20261124093433-3d945a73dabfec07`. 명세는 `SPEC.md`(PM), 구현은 dev `qitem-20261124095300-6901f6f4`, `cmd/pm`은 PM이 만들었다.
- 검증일: 2026-11-24
- 컴파일러: PM이 승인한 `/tmp/lollolfc-go.p17Zsyk5/go/bin/go`(go1.27.4 linux/amd64). 환경은 `GOTOOLCHAIN=local GOPROXY=off`이고, 캐시는 `.gocache/` 아래에 두었다.
- **실제 GitHub나 실제 rig 큐에는 접근하지 않았다.**
  - 모든 실행은 `rig_bin`을 가짜 rig로 두고, `github_api`와 `--api`를 127.0.0.1의 가짜 서버로 두었다.
  - 설치와 다운로드는 하지 않았다.
- 증거: `docs/review-evidence/`
  - `run-1.txt`: build·vet·test·gofmt 출력
  - `flocktest/`: drvfs flock 시험
  - `e2e/`: 가짜 서버, 시나리오 스크립트, 출력

## 판정: **조건부 통과** — 결함 1건(redispatch가 막힘)은 dev에 배정했다. 나머지는 권고다

## 1. 빌드와 테스트(실제 실행)

| 명령 | 결과 |
|---|---|
| `go build ./...`, `go vet ./...` | 0 · 0 |
| `go test -count=1 ./...` | 8개 패키지 ok |
| `cmd/pm`(별도 모듈): build, vet, test | ok |
| `gofmt -l .` | 출력 없음 |
| `go test -race` | **불가**: `-race requires cgo`. gcc가 없고 설치는 금지다. dev EVIDENCE와 같다 |

## 2. rig 인터페이스(읽기 전용, 0.7.7)

| 항목 | 관찰 |
|---|---|
| `queue create --id` | help 문구는 'Retry identity: reuse for the same create after an unknown outcome'뿐이다. 같은 ID 재전송의 응답은 dev가 daemon 소스로 조사했다(미실측) |
| `queue show <없는 ID> --json` | exit 1, `{"error":"qitem_not_found",…}`(실측) |
| `queue show <있는 ID> --json` | 최상위 객체, `state`·`closureReason` 키(실측) |
| state 값 | `docs/rig-interface.md` 목록에 없는 `parked`, `working`, `needs-input`이 실제 CLI 출력에 나왔다(이 세션의 claim·block 응답). 비종료로 추적하므로 동작에는 영향이 없다. 문서만 보완하면 된다 |

## 3. 실패 경로 — 실제 바이너리 + 가짜 서버(`e2e/run.sh`, `e2e/out.txt`)

| # | 시나리오 | 기대 | 결과 |
|---|---|---|---|
| S1 | 이슈 5개: 정상, 담당 없음, PR, 담당 둘(하나만 매핑), P0+P1 | row 1개, 나머지 unrouted, PR 제외 | ✅ row 1개(urgent, dev@rig, source orch-src@rig), unrouted 3, PR은 조회 수에서 빠짐 |
| S2 | 다시 실행 + 이슈 편집(updated_at·제목) | 새 create 0 | ✅ 0 |
| S3 | 상태 폴더 삭제 후 실행 | 같은 `--id`로만 재전송, row 수 그대로 | ✅ create 1회(같은 ID), row 1 |
| S4 | 응답 유실(commit 후 깨진 출력, exit 1) | show로 확인 후 dispatched, row 1 | ✅ create 1회 → reconcile |
| S5 | commit 후 30초 멈춤(rig_timeout 2s) | 시간 초과 → show → dispatched | ✅ 3초 안에 끝남, row 1 |
| S6 | 데몬 다운(create·show 모두 실패) | max_attempts(3) 뒤 failed → `retry` → 같은 ID | ✅ failed → retry → 같은 ID로 dispatched |
| S7 | 동시 실행 2개(첫 실행을 붙잡아 둠) | 하나는 건너뜀 | ✅ 두 번째는 `lock_busy`, exit 3. 첫 실행이 배정 |
| S8 | 관리 좌석 셸(`OPENRIG_SESSION_NAME`)이 source_session과 다름 | 거절 | ✅ exit 4, 문구가 명확함 |
| S9 | redispatch: row가 pending일 때, done일 때 | pending이면 거부, done이면 `-r1` | ✅ |
| S10 | 상태 파일 깨짐 | 멈추고 덮어쓰지 않음 | ✅ exit 4, md5 같음 |
| S11 | 토큰 누출 | logs·state에 없음, rig 자식 환경에도 없음 | ✅ 0 파일, 자식 환경 0회 |
| S12 | 다음 페이지 Link가 다른 출처(포트) | 토큰을 보내지 않음 | ✅ 따라가지 않고 오류. 다른 서버 요청 0 |
| S13 | **row가 `canceled`(또는 denied·failed)인 이슈를 redispatch** | 다시 배정할 길이 있어야 함 | ❌ **막힌다**(아래 결함 1) |

- **drvfs 잠금:** 기본 state_dir는 프로젝트 안(`/mnt/c`, 9p drvfs)이다. 단위 테스트는 /tmp에서 돈다. 그래서 drvfs에서 따로 시험했다(`flocktest/`). 두 프로세스 사이에서 flock 배타가 /mnt/c와 /tmp 모두 동작했다(자식 프로세스는 `lock held by another orchestrator`).

### `cmd/pm`(가짜 서버, `e2e/pm-out.txt`, `pm.log`)
- 기본 DRY-RUN에서는 쓰기 요청(POST·PATCH·DELETE)을 서버에 하나도 보내지 않았다. 출력만 했다.
- `--apply`인데 토큰이 없으면 exit 2로 멈춘다. 토큰 값은 출력하지 않는다.
- `--apply`에 토큰을 주면 가짜 서버에 쓴다(`priority --set P0`: DELETE P1 → POST P0). 출력에 토큰은 0회다.
- 다른 출처 Link는 따라가지 않는다(코드 확인). 다만 오류를 내지 않고 목록을 조용히 끝낸다.

## 4. 결함과 권고

**결함 1(dev 배정) — 닫힌 row를 다시 배정할 수 없다.**
- `rigq.Terminal`은 `done`과 `handed-off`만 종료로 본다. 그런데 rig에는 `canceled`, `denied`, `failed`도 닫힌 상태로 있다.
- 실측: row를 `canceled`로 바꾸고 `redispatch 6`을 했다. 결과는 'row … is canceled (not terminal); close it in the queue first'와 exit 1이다. 이미 닫혀 있으니 운영자가 할 수 있는 일이 없다.
  - 상태 파일을 지워도 같은 ID로 다시 보내면 canceled row가 돌아오므로 다시 dispatched가 된다.
- 이 row들은 영원히 추적되고, 72시간 뒤 overdue로 표시된다.
- 제안: redispatch 허용 상태에 `canceled`, `denied`, `failed`를 넣는다(또는 `--allow-closed`). 추적과 status에서도 '닫힘(완료 아님)'으로 구분한다. 테스트를 추가한다.

**권고(작음):**
1. **`pm priority`의 순서:** 지금은 기존 P 라벨을 먼저 떼고 새 라벨을 붙인다(DELETE → POST).
   - READY 이슈라면 그 사이에 orchestrator가 돌 때 '우선순위 라벨 없음 = routine'으로 한 번만 배정되고, 이후 바뀌지 않는다.
   - **붙이고 나서 떼면**, 그 사이에는 P 라벨이 둘이라 unrouted가 되어 안전하다.
2. **`pm`의 다른 출처 Link:** 지금은 목록을 조용히 자른다. 중복 확인에 쓰는 목록이 잘릴 수 있으니 오류로 알리는 편이 낫다. orchestrator는 이미 오류로 처리한다.
3. **실행 파일:** `bin/pm`이 없다(SPEC '실행 파일' 절은 `bin/orchestrator`와 `bin/pm`). `bin/`은 외부 조정자 소유다.
   - `bin/orchestrator`가 현재 소스와 같은 빌드인지는 확인하지 않았다. 나는 소스로 따로 빌드해 시험했다.
4. `docs/rig-interface.md` state 목록에 `parked`, `working`, `needs-input`을 덧붙인다.
5. 한 이슈의 JSON 파싱이 실패하면(예: 날짜 형식) 그 저장소 전체 목록이 실패한다. 실제 GitHub에서는 드문 일이라 기록만 남긴다.

## 5. 미확인(정직하게)
- 실제 rig daemon에서 같은 `--id`를 재전송했을 때의 동작(지시에 따라 실제 row를 만들지 않음). e2e에서는 가짜 rig가 dev 문서의 소스 근거대로 동작하게 했다. 그래서 이 부분은 문서가 맞다는 전제 위의 확인이다.
- race detector
- 실제 GitHub 응답 형식. 가짜 서버는 필요한 필드만 낸다.

---

## 재확인 (2026-11-24 10:1xZ, row `qitem-20261124100942-7d4ef5af`) — **결함 1 해결, pm 권고 2건 반영 확인 → 통과**

- 증거(`docs/review-evidence/`):
  - `run-2.txt`, `pm-run-2.txt`
  - `e2e/s13-after-fix.txt`, `e2e/s13-open-states.txt`, `e2e/pm-out-2.txt`
- `bin/`은 다시 빌드되지 않았다. 그래서 **현재 소스로 직접 빌드해** 시험했다.

**orchestrator(결함 1)**
- vet ok, 8개 패키지 test ok, gofmt 깨끗. 새 테스트 `TestRedispatchAfterClosedRow`(canceled·denied·failed)와 `TestRedispatchRefusedWhileRowOpen`(6개 열린 상태)가 통과했다.
- **e2e S13(실제 바이너리 + 가짜 rig):**
  - 닫힌 row에서는 redispatch가 허용된다. canceled, denied, failed 모두 → `-r1`이 만들어졌다.
  - 열린 row에서는 계속 거절된다. parked, working, needs-input, pending, in-progress, blocked 모두 'still open; close it in the queue first'로 거절됐다. 직접 실행했을 때 exit 1이다.
  - canceled row는 status에 `closed:canceled (not completed)`로 보인다. overdue 로그는 0이다.
  - redispatch 뒤 새 row(`…-9-r1`)는 pending으로 추적된다.

**cmd/pm(권고 2건)**
- vet ok, 테스트 15/15, gofmt 깨끗.
- **priority 순서:** `priority --set P0 --apply`의 요청 순서가 **POST P0 → DELETE P1**이다. 바뀌는 동안에는 라벨이 둘이라 orchestrator가 unrouted로 둔다. 안전하다.
- **다른 호스트 Link:** `create --apply`에서 목록의 다음 페이지가 다른 호스트를 가리키면 '중복 확인 실패(만들지 않았다): … refusing to follow'로 exit 1이다.
  - POST는 0이고, 다른 호스트 요청도 0이다.
- 출력에 토큰은 0회다.

**남은 것(변함 없음):**
- race 미실행
- 실제 daemon의 같은 `--id` 재전송 미실측
- `bin/pm`이 없고, `bin/orchestrator`는 수정 전 빌드다. 외부 조정자가 다시 빌드해야 한다.
