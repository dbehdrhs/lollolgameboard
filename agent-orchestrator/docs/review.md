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

---

## 역할 라벨 라우팅 검증 (2026-11-25, row `qitem-20261125100547-2359a4b3`) — **통과. 다만 운영 `bin/pm`은 옛 빌드라 다시 빌드해야 한다**

- 증거(`docs/review-evidence/`):
  - `run-3.txt`: 테스트
  - `role7/`
    - `run7.sh`, `out-src.txt`, `out-deployed.txt`: 라우팅 e2e
    - `cfgdiff.txt`: 설정 검증 비교
    - `pmdiff*.txt`: pm 비교
- 운영 프로세스, 그 환경(/proc environ), `config.json`(라벨 키 이름만 읽음), state, logs는 건드리지 않았다. 실제 GitHub와 큐에도 쓰지 않았다.
- 시험은 모두 임시 폴더, 가짜 GitHub(127.0.0.1), 가짜 rig로 했다. 운영 바이너리는 **복사본**으로 실행했다.

### 1. 테스트
- gofmt 깨끗, vet ok
- 루트 8개 패키지 ok, `--- PASS` 58
- cmd/pm vet ok, PASS 21

### 2. 라우팅 순서(e2e 14건, 현재 소스 빌드와 운영 바이너리 복사본 둘 다)

| # | 라벨 / 담당 | 결과 |
|---|---|---|
| 1 | READY, agent:dev | dev 배정 |
| 2 | + 담당 gh-dev(같은 좌석) | dev 배정 |
| 3 | agent:reviewer + 담당 gh-dev(다른 좌석) | unrouted: role/assignee conflict |
| 4 | agent:pm + 매핑 없는 담당 | pm 배정(무시, PM 결정 2) |
| 5 | agent:dev + agent:pm | unrouted: multiple role labels |
| 6 | **needs-user** + 역할 충돌 | **held:needs-user**(충돌보다 먼저, PM 결정 3) |
| 7 | READY 없음 | unrouted |
| 8 | 역할 없음 + 매핑 담당 | rev 배정(기존 엄격 규칙) |
| 9 | 역할 없음 + 매핑 없는 담당 | unrouted |
| 10 | ` ready `, `AGENT:Reviewer `, `p1` | rev 배정, urgent(공백·대소문자 무시) |
| 11 | `agent: dev`(가운데 공백) | 역할로 보지 않음 → unrouted |
| 12 | P0 + P1 | unrouted: multiple priority labels |
| 13 | agent:dev + Agent:Dev | 같은 역할 1개 → dev 배정 |
| 14 | `Needs-User` | held |

- **그다음 회차:**
  - #14의 needs-user를 떼자 **create가 1번** 일어났다(pm 배정). 한 번 더 돌려도 create가 늘지 않았다.
  - 이미 배정된 #1에 역할 변경과 needs-user를, #2에 역할 2개를 붙였다. 둘 다 **새 create 0**이고 원래 row를 유지했다.
- 운영 바이너리 복사본과 현재 소스 빌드의 출력이 **완전히 같다**(diff 0).

### 3. 라벨 비교 규칙
- orchestrator `core.LabelEq`와 cmd/pm `sameLabel`은 같은 식이다: `strings.EqualFold(TrimSpace(a), TrimSpace(b))`.
  - READY, 역할, 우선순위, needs-user 모두 이 함수를 거친다(코드 확인 + e2e #10·#11·#13·#14).
- 차이 하나: orchestrator는 우선순위·역할 라벨을 설정에서 읽고, cmd/pm은 P0–P2와 agent:dev/reviewer/pm을 코드에 고정한다. 운영 설정이 같은 값(아래)이라 지금은 일치한다. 설정을 바꾸면 pm도 함께 바꿔야 한다.
- cmd/pm은 READY에 우선순위 라벨 '정확히 1개'를 요구한다. orchestrator는 없으면 routine으로 둔다. pm이 더 엄격할 뿐 충돌은 아니다.

### 4. 운영 바이너리
- **실행 중 PID 414955**(19:03:14 시작)의 실행 파일 = 디스크의 `bin/orchestrator`(sha256 앞 16자 `8a49a62da375a246`, `/proc/414955/exe`와 같음). SPEC에 적힌 PID 401655는 이미 없다.
- `bin/orchestrator.new`는 없다. dev EVIDENCE에 따르면 bin/ 밖으로 옮겼다.
- **현재 소스와의 차이(orchestrator):**
  - 같은 플래그로 다시 빌드했다(`-trimpath`, `CGO_ENABLED=0`). sha가 `80008382…`로 달라 바이트는 다르다.
  - 19:02:46 빌드 뒤에 바뀐 소스는 `internal/config/config.go`(19:02:51)와 테스트뿐이다.
  - 읽을 수 있는 문자열 차이는 0이다.
  - **동작 차이는 설정 검증 1곳뿐임을 확인했다**(`cfgdiff.txt`): 역할 라벨 키가 우선순위 라벨과 대소문자·공백만 다를 때(`p1`, ` P1 `), 새 소스는 거부하고 운영 바이너리는 통과시킨다.
    - 정확히 같은 경우(`P1`)와 대소문자 중복 역할 키는 둘 다 거부한다.
    - 운영 config의 키는 `agent:dev`, `agent:reviewer`, `agent:pm`, 우선순위는 `P0`, `P1`, `P2`다. 둘 다 정상으로 읽는다. **영향 없음.**
  - 라우팅 e2e 14건의 동작도 같다.
- **`bin/pm`(19:02:46)은 최신 소스와 다르다.** 소스가 19:05:32에 바뀌었다. 동작 차이(`pmdiff2.txt`):

  | 이슈 라벨 | 운영 bin/pm | 현재 소스 pm | orchestrator가 실제로 하는 일 |
  |---|---|---|---|
  | ` agent:DEV `, `agent:pm`, P1 | READY 됨 | 안 됨(역할 2개) | unrouted(역할 2개) |
  | `Agent:Dev `, `p2` + 담당 | 안 됨(우선순위 0개) | 됨 | 배정 |
  | ` p0 `, `P1`, agent:dev | READY 됨 | 안 됨(우선순위 2개) | unrouted(우선순위 2개) |
  | `Needs-User ` | 경고 없음 | 'orchestrator가 보류한다' 안내 | held |

  - 운영 `bin/pm`은 옛 라벨 비교(대소문자·공백 구분)를 쓴다. 그래서 orchestrator와 판단이 엇갈린다.
  - 결과는 안전한 쪽이다. 잘못 배정되지는 않고, unrouted나 held로 멈춘다. 하지만 PM이 'READY 됨'을 보고도 배정이 안 되는 경우가 생긴다.
  - **권고:** 현재 소스로 `bin/pm`을 다시 빌드한다(외부 조정자 소유). `bin/orchestrator`는 다시 빌드하지 않아도 운영에 영향이 없다. 다음 교체 때 함께 맞추면 된다.

### 남은 것
- race는 여전히 미실행이다.
- 실제 GitHub 라벨 응답 형식은 가짜 서버로만 확인했다.

## pm handoff(인계 댓글 + 역할 교체) 검증 (2026-11-25, row `qitem-20261125124028-f13e5449`) — **통과. 결함 없음, 사소한 권고 3개**

- 증거는 `docs/review-evidence/handoff/`에 있다.
  - `run_pm.sh`, `out-pm.txt`: pm e2e 23건.
  - `run_orch.sh`, `out-orch.txt`: orchestrator 흐름.
  - `fake_gh_h.py`: 상태가 있는 가짜 GitHub. 고장을 주입할 수 있다.
  - `foreign.py`: 다른 호스트 역할을 하는 서버.
  - `tests.txt`: 테스트와 재빌드 결과.
  - `w-*/`: 요청 기록과 최종 상태.
- 운영 `bin/pm`과 `bin/orchestrator`는 **복사본**으로 돌렸다. 가짜 GitHub(127.0.0.1)와 가짜 rig, 임시 state를 썼다.
- 운영 프로세스, config, state, logs, 실제 GitHub, 실제 큐는 건드리지 않았다.

### 1. 중복 방지와 복구 (운영 bin/pm 922065d8 → 가짜 GitHub)

| # | 상황 | 1회차 | 다시 실행 |
|---|---|---|---|
| 1 | 정상 인계 dev→reviewer | 쓰기 3(댓글, 라벨 추가, 라벨 제거), exit 0 | 쓰기 0. 앞뒤 공백만 다른 내용도 쓰기 0 |
| 2 | 댓글은 저장됐는데 응답이 502 | exit 1, 라벨 그대로, '결과 불명일 수 있다' 안내 | 댓글 **1개 유지**, 라벨 교체 완료 |
| 3 | 댓글은 저장됐는데 응답 없이 연결 끊김(EOF) | exit 1, 라벨 그대로 | 댓글 1개, 라벨 교체 완료 |
| 4 | 라벨 추가 500 | exit 1, 댓글 1개, 라벨 그대로 | 댓글 1개, 라벨 교체 완료 |
| 5 | 옛 라벨 제거 500 | exit 1, **역할 2개 중간 상태** | 남은 쓰기 1(제거)로 완료 |
| 6 | 다른 내용으로 두 번 / 같은 내용인데 대상이 다름 | 댓글 2개 / 3개(다른 인계로 본다, 명세대로) | — |
| 7 | 댓글 150개 뒤에 인계 | 표식이 2쪽에 놓인다 | `page=2`까지 읽고 **쓰기 0** |
| 8 | 다음 쪽 링크가 다른 호스트 | exit 1, **쓰기 0**. 그 호스트로 요청 0 | — |
| 11 | 댓글 목록 500 | exit 1, 쓰기 0('아무것도 바꾸지 않았다') | — |
| 12 | 댓글 2001개(20쪽 초과) | exit 1, 쓰기 0(추측하지 않고 멈춤) | — |
| 10 | DRY-RUN(토큰 있음/없음) | 쓰기 0, 댓글 본문 미리 보기 출력 | — |
| 13 | `--to Reviewer`, `--to qa`, note 없음, note가 8000바이트 초과, 토큰 없이 `--apply` | 모두 exit 2, 쓰기 0 | — |

- 순서는 명세대로다: 댓글 → 새 라벨 추가 → 옛 라벨 제거. 표식은 (repo, 이슈, 대상 역할, 앞뒤 공백을 뺀 내용)의 해시다. 이전 역할은 표식에 들어가지 않아서 중간 상태에서 다시 실행해도 같은 표식이 된다.
- 댓글 본문에는 '이전 → 새 역할', 사유와 남은 일, 다음 단계(redispatch), 숨은 표식이 들어간다.

### 2. 중간 상태(역할 2개)를 orchestrator는 배정하지 않는다 (운영 bin/orchestrator 8a49a62d 복사본)
- 처음부터 agent:dev와 agent:reviewer가 함께 붙은 #2: `unrouted: multiple role labels`, create 0.
- dev에 배정된 #1에서 라벨 제거를 실패시켜 역할 2개로 멈췄다. 이때 run의 새 create는 0이다. 원래 row를 유지한다.
- redispatch 뒤 다음 run 전에 다시 역할 2개가 되면: `unrouted`, create 0. 역할을 하나로 고친 다음 run에서 create가 1번 일어났다.

### 3. 인계 뒤 흐름
- **이전 row가 열려 있으면 거부한다.** pending, in-progress, parked, blocked 모두 `redispatch` exit 1이고 '열린 row를 먼저 닫으라'고 안내한다. 라벨이 바뀌어도 run은 자동으로 다시 배정하지 않는다(create 0).
- **terminal(done)이면** `redispatch`가 `-r1` 예약을 한다. 그 뒤 run 3회에서 create는 **정확히 1번**, 좌석은 **rev@rig**(새 역할)였다. 다시 redispatch하면 새 row가 열려 있어 거부한다.
- 한 번 더(reviewer→pm, r1 done) 인계하자 `-r2`가 **pm@rig**에 1번 배정됐다.
- 가짜 rig 호출 23회 모두 좌석 환경변수와 토큰 환경변수가 없었다.

### 4. 토큰과 다른 호스트
- 모든 pm 출력(47줄)에 토큰 문자열은 0회 나왔다.
- 가짜 GitHub는 토큰 요청 109회를 받았다. 토큰 없는 2회는 토큰 없는 DRY-RUN이다.
- 다음 쪽 링크가 다른 호스트를 가리키면 따라가지 않고 오류로 멈춘다(#8).
- 이슈 조회가 다른 호스트로 307 리다이렉트되면(#9) Go가 따라가지만 **Authorization은 떼고 보낸다**(foreign.log: `auth_present:false`).

### 5. 바이너리
- `bin/pm` sha256은 `922065d8b9339f76…`이다. 현재 소스를 같은 플래그(`CGO_ENABLED=0 -trimpath`)로 다시 빌드한 결과와 **바이트까지 같다**. 즉 운영 pm이 최신 소스다(앞 검증의 '옛 빌드' 문제는 해결됐다).
- `--help`에 handoff가 나온다.
- cmd/pm: gofmt 깨끗, vet ok, `--- PASS` 25/25.

### 권고(모두 사소함, 결함 아님)
1. **다른 호스트로 리다이렉트된 응답을 그대로 쓴다(#9).** 토큰은 새지 않는다. 하지만 다른 호스트가 준 이슈 내용으로 '이전 역할'을 적었다(이 시험에서는 '(역할 없음)'). 댓글 목록 조회가 리다이렉트되면 표식을 못 찾아 댓글이 중복될 수도 있다. 페이지 링크처럼 `http.Client.CheckRedirect`에서 다른 호스트를 거부하면 일관된다. 실제 api.github.com에서는 일어날 가능성이 낮다.
2. **이미 끝난 인계를 다시 실행하면 출력이 혼란스럽다.** 'agent:reviewer → agent:reviewer'라고 찍힌다. 쓰기가 0이니 동작은 맞다. 다만 '이미 agent:reviewer다'처럼 출력하는 편이 낫다. 같은 역할로 다른 내용을 넘기면 'X → X' 댓글이 달리는데, 추가 설명으로 쓸 수 있으니 막을 필요는 없다.
3. **'8000자 이하'는 실제로 바이트 기준이다**(`len(text)`). 한글은 약 2666자에서 거부된다. 문구를 '8000바이트'로 고치거나 `utf8.RuneCountInString`으로 세면 된다.
4. 그대로 남은 것: race는 미실행이다(cgo 없음). 실제 GitHub의 댓글 페이지 응답과 리다이렉트 동작은 가짜 서버로만 확인했다.
