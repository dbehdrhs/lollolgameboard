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

## #19 회차별 자동 배정 + 착수 라벨 검증 (2026-11-25, row `qitem-gh-dbehdrhs-lollolgameboard-ae7340592f-19-r1`) — **조건부. 결함 1개(시계 차이로 중복 또는 누락), 나머지 통과 → dev로 되돌림**

- 증거는 `docs/review-evidence/rounds19/`에 있다.
  - `lib.sh`, `fake_gh19.py`: 상태가 있는 가짜 GitHub. 라벨 쓰기, 댓글, 시계 지연, 고장 주입을 지원한다.
  - `run_a`–`run_g.sh` → `out-*.txt`
  - `tests.txt`, `clock.txt`
- 운영 `bin/orchestrator` 9f2eeaf0과 `bin/pm` 499c0307을 **복사본**으로 돌렸다. 가짜 GitHub와 가짜 rig, 임시 state를 썼다. 9f2eeaf0은 PID 567807이 실행 중인 파일이고, 현재 소스 빌드와 바이트까지 같다.
- 운영 프로세스, config, state, 실제 큐는 건드리지 않았다. 실제 GitHub에는 #19 착수 표시(`pm start`, READY→progress) 하나만 썼다.

### 통과한 것
| 완료 기준 | 결과 |
|---|---|
| 개발→리뷰→수정 개발→재리뷰(수동 redispatch 없음) | row 4개(`-1`, `-h…01`, `-h…02`, `-h…03`)가 순서대로 1개씩 생겼다. 좌석은 dev→rev→dev→rev. 재리뷰는 1회차와 **같은 사유**라 새 댓글과 새 회차가 생겼다(pm은 최신 인계만 재시도로 본다) |
| 라벨 전환 4회차 | claim하면 orchestrator가 READY→progress로 바꾸고, `pm handoff`가 progress→READY로 되돌린다. 4회 모두 `label_sync done` |
| 일반 댓글·옛 표식(v1)·가짜 표식·라벨만 편집 | 회차가 생기지 않는다 |
| 도착 순서 | row done 먼저, 라벨 먼저, 댓글 먼저: 모두 조건이 갖춰진 폴링에서 1개가 생긴다. 인계 대상과 라벨이 다르면 '인계 대상≠역할 라벨'로 기다리고, 고치면 생긴다 |
| 대기·제외 | 이전 회차가 진행 중이거나 needs-user면 기다린다(떼면 생성). 닫힌 이슈와 READY 철회는 제외한다(READY를 다시 붙이면 1개). canceled면 자동 회차가 없다. 동시 인계가 2개면 최신 것만 쓴다 |
| 응답 유실·재시작·재시도 | lost: 같은 ID로 복구. rig down: failed → `retry` → 같은 ID 1개. 같은 인계 재실행과 run 3회 재시작에서 create 0 |
| 수동 redispatch 경합(시계가 같을 때) | redispatch가 먼저면 자동 회차가 없다. 자동이 먼저면 redispatch를 거절한다(열린 row) |
| 라벨 가드 | `pm start`로 이미 progress면 skipped. 늦은 in-progress라도 역할이 바뀌었으면 READY를 덮지 않는다. READY 제거에 실패하면 다음 폴링에서 다시 한다 |
| 쓰기 토큰 | 라벨 쓰기는 write 토큰만, GET은 read 토큰만 쓴다. 쓰기 토큰이 없으면 status 첫 줄에 '라벨 동기화 꺼짐'이 뜨고 배정은 그대로 된다. 출력, 로그, state에 토큰 문자열 0 |
| 도입 기준선 | 옛 바이너리(8a49a62d)가 만든 state를 업그레이드했다. 업그레이드 전 v2 인계는 재실행되지 않았다(create 0, status에 '기준선으로 소비됨'). 업그레이드 뒤 새 인계로 회차 1개 |
| 테스트 | gofmt 깨끗, vet ok, `--- PASS` 80, FAIL 0 |
| 커밋 범위 | #19 파일 18개가 작업 폴더와 체크아웃(888bc53)에서 같다. 888bc53은 규칙이 생기기 전의 일괄 커밋이라 다른 작업과 섞여 있다(PM 기록, 사용자 결정으로 유지). 이 검증 증거도 다음 커밋 대상이다 |

### 결함: 인계 소비를 로컬 시각과 GitHub `created_at`으로 비교한다 (`rounds.go` latestHandoff, `core.go:706` redispatch)
- 소비를 판정하는 조건은 둘이다.
  - `created_at <= DispatchedAt`(로컬 시각)
  - `created_at <= HandoffBaselineAt`(redispatch할 때의 로컬 now)
- `created_at`은 GitHub 시계 기준이고 초 단위로 잘린다. 그래서 두 시계가 다르면 판정이 틀린다. `commentSkew`는 `since` 조회 창에만 쓰이고 소비 판정에는 쓰이지 않는다.
- **중복 배정(`out-g.txt`):** GitHub 시계가 로컬보다 **3초** 또는 30초 앞설 때, 인계 직후 운영자가 `redispatch`하면 다음 일이 생긴다.
  1. redispatch row가 끝난다.
  2. **같은 인계**로 자동 회차가 또 생긴다(rev→rev, create 1). 시계가 같으면 0이다.
  - 완료 기준 '수동 redispatch와의 경합에서 중복 없음'을 위반한다.
  - WSL 시계는 호스트 절전 뒤 뒤처지는 일이 흔하고, 그것이 바로 이 방향이다.
  - 단, 담당 좌석이 claim해 READY가 progress로 바뀌면 이슈가 READY 목록에서 빠져 가려진다(`out-f.txt`). 쓰기 토큰이 없거나, claim 없이 끝나거나, 라벨이 skipped인 경우에 드러난다.
- **누락(`out-d.txt`):** 로컬 시계가 30초 또는 300초 앞서면, 배정 2초 뒤에 단 인계가 '이미 소비'로 처리된다.
  - 회차가 생기지 않고, status는 '인계 댓글 없음'만 보여 원인을 알 수 없다.
  - 0.5초 차이는 정상이다.
  - 지금 측정한 차이는 로컬이 GitHub보다 약 1초 앞선다(`clock.txt`).
- **권고:** 시각 대신 **댓글 ID 워터마크**로 소비를 판정한다.
  - redispatch할 때와 회차를 배정할 때 그 시점의 최신 v2 인계 댓글 ID를 `HandoffSeenID`에 기록한다(댓글 1회 조회).
  - 그 뒤로는 `id > HandoffSeenID`만 새 인계로 본다.
  - 시각 비교를 남겨야 한다면 소비 쪽에도 skew를 적용하고, 경계 안의 댓글은 status에 경고를 띄운다.
  - 회귀 테스트: 가짜 GitHub 시계를 ±30초 어긋나게 해서 redispatch 경합(중복 0)과 빠른 인계(누락 0)를 확인한다.

### 사소한 것
- 회차 번호: 업그레이드 기준선의 legacy 회차는 N=3(`PrevQitemIDs`+1)인데, 다음 자동 회차는 N=2(`len(Rounds)`+1)로 표시된다(`out-e.txt` status '2 pm→dev'). 표시만 틀린다.
- failed가 된 회차 row는 자동으로 다시 시도하지 않고 `retry`가 필요하다. 이것은 기존 설계이고 status에 보인다. 운영 안내에 '회차 row도 같다'를 한 줄 넣으면 좋다.

### #19 재검증 (2026-11-26, row `qitem-gh-…-19-h7167706796`) — **통과**
- 대상: `bin/orchestrator.new` e9b74540. 현재 소스 빌드와 바이트까지 같다. 운영 PID 567807은 아직 9f2eeaf0이다.
- 테스트: gofmt 깨끗, vet ok, `--- PASS` 86, FAIL 0(`rounds19/tests-2.txt`).
- 내 시나리오 A–G를 새 바이너리로 다시 돌렸다(`rounds19/r2/out-*.txt`, 이전 결과와의 차이는 `r2/diff-*.txt`).

| | 9f2eeaf0 | e9b74540 |
|---|---|---|
| G: GitHub 시계 3초·30초 앞섬 + 인계 직후 redispatch | 중복 회차 1개씩 | **0** |
| D: 로컬 시계 30초·300초 앞섬 + 빠른 인계 | 누락(인계 댓글 없음) | **회차 생성** |
| E: 업그레이드 뒤 회차 번호 | legacy 3 → 2 | 3 → **4** |
| A·B·C·F | — | 결과가 같다(4회차 왕복, 순서, 대기, 제외, 유실, 재시작, 라벨 가드, 토큰) |

- **운영 업그레이드 경로(`run_h.sh`, `run_h2.sh`):** 9f2eeaf0으로 state를 만든 뒤 e9b74540으로 바꿨다.
  - 옛 바이너리가 이미 소비한 인계와 옛 redispatch 기준선은 다시 실행되지 않았다(create 0). `handoff_watermark migrated` 로그가 이슈마다 1번 남는다.
  - 교체 뒤 새 인계로 회차 1개가 생겼다.
  - 교체 순간 아직 폴링되지 않은 인계도 회차 1개가 된다.
  - **남는 위험(한 번뿐, 작음):** 마이그레이션은 시각 기준을 마지막으로 한 번 쓴다. 그래서 '교체 순간 미소비이면서 배정 뒤 시계 차이(초) 안에 단 인계'는 소비된 것으로 처리된다.
    - GitHub 시계가 30초 늦은 경우 1건이 누락됐다(`r2/out-h2.txt`).
    - 지금 시계 차이는 약 1초다.
    - 교체 직후 `status`에서 '인계 댓글 없음'인데 최근 인계가 있는 이슈가 있으면 `redispatch`하면 된다.
- 판정: **결함 해소, 완료 기준 충족(가짜 환경)**. 남은 일은 외부 조정자가 바이너리를 교체한 뒤 실제 운영에서 확인하는 것이다. 9f2eeaf0으로도 #16과 #19의 `-h` 회차 row가 실제로 자동 생성된 것은 이미 봤다.

## #24 검증 (독립 Reviewer, 2026-11-26)

### 판정: 수정 필요 (needs-user 재개 판정 2건). 라벨 회차·중복 방지·기준선·#19 회귀는 통과.

### 다시 한 것
- 소스에서 다시 빌드(`CGO_ENABLED=0 go build -trimpath`, go1.27.4, GOPROXY=off): sha256 `c125e926d96dc34cd81e2b6bdf1651e0d1753b93643481e16430dcb989fd8667`. `bin/orchestrator.new`와 **바이트 동일**.
- `go vet` 통과, `gofmt -l` 출력 없음(본 모듈·cmd/pm 모두).
- `go test -count=1 ./...`: 본 모듈 106 PASS / 1 SKIP / 0 FAIL. cmd/pm 30 PASS / 0 FAIL. 목록은 `docs/review-evidence/rounds24/review/tests-*.txt`.
- rounds24 run_a~d를 리뷰어 빌드로 다시 실행: OK 9+10+6+4 = 29, FAIL 0 (`review/rerun24-out-*.txt`).
- rounds19 run_a~g를 scratch 사본 트리에서 다시 실행(`review/rerun19.sh`). #19 가짜 GitHub에는 /events가 없어서 사본에만 빈 사건 목록을 넣었다. #19 수정본 출력(`rounds19/r2/out-*.txt`)과 비교하면 row 수·ID·상태 차이는 0이다. 차이는 문구('인계 댓글 없음'→'인계 신호 없음', '사건 0까지 소비')와 GET 횟수뿐이다(`review/rerun19-diff-vs-r2.txt`).
- 운영 state 사본(지금 시점, #22가 dev→pm 인계된 뒤) + 실제 GitHub 읽기 + 가짜 rig로 리허설을 다시 했다. run --once 2회, **create 0**, show 2 (`review/rehearsal-review.txt`).

### 리뷰어 추가 시나리오 (`review/run_r1~r4.sh`, `out-r*.txt`)
| 시나리오 | 기대 | 결과 |
|---|---|---|
| R1 폴링 사이 라벨 왕복 dev→rev→dev | 0 | 0 OK |
| R1 폴링 사이 dev→rev→pm | 1(pm) | 1 OK |
| R1 두 이슈 사건이 섞여 도착 + 사건 목록 최신→과거 순 | 2(각 1) | 2 OK, 끝난 뒤 추가 0 |
| R2 needs-user→답→해제→needs-user 재부착→답 없이 해제 | 0 | **1 FAIL** |
| R2 답 없는 해제 뒤 status 안내대로 '답 → 재부착 → 해제' | 1 | **0 FAIL** |
| R3 실제 #21 형태: needs-user 4초 뒤 표식 없는 에이전트 요청 댓글, 사용자는 답 없이 해제 + 같은 역할 | 0 | **1 FAIL** |
| R3 같은 흐름, 요청 댓글이 `**[reviewer]`로 시작 | 0 | 0 OK |
| R4 v2 to=reviewer인데 사람이 라벨을 pm으로 고침 | 1(pm, 라벨 우선) | 1 OK, 끝난 뒤 추가 0 |
| R4 진행 중 needs-user 왕복 뒤 done + READY만 재부착 | (참고) | 1 (개발자가 밝힌 한계 4) |
| R4 PM→PM 라벨만 뗐다 붙임 | (참고) | 0 (한계 1) |
| R4 PM→PM `bin/pm handoff --to pm` | 1 | 1 OK |

### 결함
1. **[중] 최신 보류가 답 없이 풀려도 재개된다.** `internal/core/signals.go:254-267`
   - 풀린 needs-user 중 '답이 있는 가장 최근 것'을 고른다. 그 뒤에 다시 붙었다가 답 없이 풀린 보류가 있어도 무시한다.
   - 실패 예(R2 #1): 부착 → 답 → 해제 → 에이전트가 다시 needs-user + 질문 → 사람이 답 없이 해제. 결과: resume 회차 1개. 요구 2('답변 없이 라벨만 뗀 경우는 재개하지 않는다')에 어긋난다.
   - 고칠 방향: 가장 최근 `unlabeled needs-user`(사건 ID 최대) 하나만 보고, 그것에 답이 없으면 대기한다.
2. **[중] status 안내대로 하면 재개되지 않는다.** `signals.go:281`의 안내와 `signals.go:292-313`(answerFor)이 맞지 않는다.
   - answerFor는 '해제 직전의 마지막 부착' 뒤 댓글만 답으로 센다. 안내문은 '답을 단 뒤 needs-user를 다시 붙였다 떼면 재개'다.
   - 실패 예(R2 #2): 답 없이 해제 → 답 댓글 → 재부착 → 해제. 결과 0. 요구 2의 조건(부착 뒤 사람 댓글, 그 뒤 해제)은 맞는데 재개되지 않는다.
   - 고칠 방향: 답 구간 시작을 '소비되지 않은 첫 부착'(또는 직전 해제)으로 넓힌다. 아니면 안내문을 'needs-user를 다시 붙이고 답을 단 뒤 떼면'으로 바꾼다. 앞의 것이 요구에 맞다.
3. **[중하] 실제 에이전트 댓글 다수가 표식 규칙 밖이다.** `signals.go:46`. 규칙은 요구 그대로 구현했다. 하지만 실제 이슈를 읽기 전용으로 보면 이렇다.
   - #21: reviewer가 needs-user를 붙이고 4초 뒤 `**reviewer 검증 완료 → 사용자 확인 요청 (needs-user)**`를 달았다. 표식이 없어서 사용자 답으로 센다.
   - #21에는 `**dev 추가 (리뷰어 참고)…`도 있다. #19에는 `**커밋 기록 (PM)**`, `**운영 교체 완료**`가 있다.
   - 지금 #21은 needs-user가 붙어 있다. 사용자가 답 없이 needs-user를 떼고 agent:reviewer + READY를 붙이면 reviewer 회차가 생긴다(R3 #1). agent:pm을 붙이면 라벨 규칙으로 어차피 회차가 생기므로 영향이 없다.
   - 운영 `bin/pm`(77f22614…)은 다시 빌드되지 않아서 `<!-- agent-comment -->`를 붙이지 않는다(문자열 0건). 소스 빌드에는 있다. README:90과 pm-workflow 143행의 'bin/pm이 자동으로 붙인다'는 교체 전까지 사실이 아니다.
   - 고칠 방향: `bin/pm` 교체를 #24 적용 절차에 넣는다. 첫 줄 접두어를 `**dev`, `**reviewer`, `**pm`, `**[`(대소문자 무시)까지 넓히거나, 좌석 지침에 표식을 의무로 적는다.
4. **[하] 진행 중에 끝난 needs-user 왕복이 row 완료 뒤 재개를 만든다**(R4 #2, 개발자가 밝힌 한계 4). READY만 다시 붙일 때만 생긴다. 보통은 `pm handoff` 댓글이 우선하므로 영향이 작다. 문서화로 충분하다.
5. **[하] 사건 조회 실패가 첫 배정까지 막는다.** `core.go:300-306`. /events가 실패하면 새 이슈의 첫 회차도 보류된다(#19 가짜 GitHub에서 모든 배정이 멈춘 것으로 확인). 실제 GitHub에는 /events가 있으므로 운영 영향은 작다. 일시 오류면 다음 폴링에서 풀린다.

### 확인한 것(문제 없음)
- 사건 ID와 댓글 ID는 서로 비교하지 않는다. 둘 사이 순서는 created_at끼리만 비교한다. 로컬 시계는 `At` 기록에만 쓴다.
- 사건·댓글 페이지 하나라도 실패하면 그 폴링에서 회차를 만들지 않는다(`fetchSignals`). 사건 링크도 같은 출처 검사와 쿼리 가림을 한다.
- 회차를 만들 때 두 워터마크를 함께 올리고 SignalCut을 서버 시각으로 둔다. 늦게 보인 v2 댓글이나 사건이 중복을 만들지 않는다(rounds24 B, R4 #1).
- `pm handoff`는 댓글 → 라벨 순서다. 그래서 늦게 보인 라벨 사건의 created_at은 댓글보다 늦다. 같은 좌석 제한이 이것을 막는다.
- 기준선: 처음 실행할 때 row가 있는 모든 항목의 사건을 소비한다. SignalCut은 건드리지 않는다. 지금 운영 사본에서 create 0이다.
- 토큰: 요청 기록은 읽기 토큰으로 GET, 쓰기 토큰으로 라벨 동기화만 한다. 출력에 토큰 값은 없다.

### 같은 좌석 라벨 재부착 한계에 대한 판단
- **받아들일 수 있다.** 늦게 보인 라벨 사건으로 생길 중복을 막는 유일한 서버 시각 기반 방법이다. #22의 PM→PM은 `bin/pm handoff --to pm`으로 했고, 이 경로는 같은 좌석에서도 회차를 만든다(R4 #4).
- 사용자가 GitHub 화면만 쓸 때 같은 좌석으로 다시 돌리는 방법: needs-user를 붙이고, 답(지시) 댓글을 달고, needs-user를 떼고 READY를 둔다. 결함 2가 고쳐지면 답을 언제 달았는지와 상관없이 된다.
- README:75에 `bin/pm handoff --to <같은 역할>`도 방법으로 적어야 한다. 'needs-user 재개나 redispatch'만 있다.
- 더 나은 대안(선택): 소비 기준점 뒤에 `unlabeled R` → `labeled R`이 함께 있으면 같은 좌석도 허용한다. pm handoff가 남기는 늦은 사건은 `labeled`뿐이라 중복 위험이 없다.

### 결론
라벨만으로 Dev→Reviewer→Dev, 중복 방지, 기준선, 재시작·부분 실패, #19 회귀는 모두 확인했다. needs-user 재개는 결함 1·2가 요구 2와 어긋나므로 수정 뒤 R2·R3을 다시 돌려야 한다. 결함 3은 운영 `bin/pm` 교체와 표식 규칙 보강으로 막는다. 해시는 일치하지만 교체는 수정 뒤에 하기를 권한다.

## #24 재검증 (독립 Reviewer, 수정 1차 대상, 2026-11-26)

### 판정: 조건부 통과
- 1차 결함 1~3은 해소됐다. 결함 4는 개발자가 한계로 남겼고, 그대로 받아들일 만하다.
- 새로 찾은 결함은 [하] 1건이다. 아래 '남은 결함'에 적었다. 운영 교체를 막을 정도는 아니다.
- 조건: `bin/pm`을 `cmd/pm` 소스로 다시 빌드해 함께 교체한다. 지금 운영 `bin/pm`(77f22614…)에는 `agent-comment` 문자열이 0건이다.

### 다시 한 것
- 소스 재빌드 sha256 `fb38f63dc8ccda98007f0a2b8e75713bc073ba3617c85ee78b6cdc32f3378289`. `bin/orchestrator.new`와 **바이트 동일**.
- vet 통과, gofmt 출력 없음(두 모듈).
- 본 모듈 테스트: **111 PASS / 1 SKIP / 0 FAIL**. cmd/pm 테스트: **30 PASS / 0 FAIL**.
- rounds24 a~d: OK 9+10+6+4 = 29, FAIL 0 (`review/rerun24-fix1-out-*.txt`).
- 리뷰어 R1~R4: 기대값은 바꾸지 않았다. OK 4+2+2+3 = 11, FAIL 0 (`review/out-r*-rev2.txt`).
  - R2 #1 = 0, R2 #2 = 1, R3 #1 = 0이다. 1차 실패 3건이 모두 통과한다.
- rounds19 a~g(`review/rerun19.sh`): #19 수정본(r2)과 row 수·ID·상태 차이 0. 차이는 문구뿐이다(`review/rerun19-fix1-diff-vs-r2.txt`).
- 리허설: 운영 state 새 사본(sha256 6974da03…) + 실제 GitHub 읽기 + 가짜 rig로 했다. run --once 2회, **create 0**, show 2, 기준선 13건이다(`review/rehearsal-fix1-review.txt`).
  - #21은 보류 중이라 `answer_floor`가 그 부착 시각(01:01:51Z)이다. #21의 reviewer 요청 댓글은 이제 에이전트 댓글로 분류된다.

### 새 적대 시나리오
**R5 업그레이드 경계(`run_r5.sh`).** 운영 #19 바이너리(ef337fbb) 사본으로 돌다가 보류 중에 새 바이너리로 바꿨다. 모두 기대대로다.
| 경우 | 기대 | 결과 |
|---|---|---|
| 보류 중(교체 전)에 단 사용자 답 → 교체 → 해제 | 1 | 1 |
| 보류 중, 에이전트 댓글만 있음 → 답 없이 해제 | 0 | 0 |
| 보류 전 사용자 댓글만 있음 → 해제 | 0 | 0 |
| 교체 뒤 부착·답·해제 | 1 | 1 |
| 교체 전에 끝난 부착·답·해제 | 0 | 0 (기준선으로 소비, 요구 6과 맞음) |

**R6 접두어 경계와 첫 배정 사건 실패(`run_r6.sh`).**
| 경우 | 기대 | 결과 |
|---|---|---|
| 사용자 답 `**1안으로 진행**` | 1 | 1 |
| 사용자 답 `**PM 의견대로 2안**` | (참고) | 0. 에이전트로 분류된다. status에 '답변 없음'이 보이므로 막힌 채 남지는 않는다. |
| 사용자 답 `**[답]** 1안` | (참고) | 0. 같은 이유다. |
| 첫 배정 때 사건 2페이지 실패 | 배정 2 | 2 (결함 5 해소) |
| 위 이슈, 기준선 뒤 끝 → reviewer | 1 | 1 |
| 위 이슈, **다음 폴링 전에** row가 끝나고 사람이 reviewer로 바꿈 | 1 | **0 FAIL** |

### 남은 결함
1. **[하] 첫 배정 때 사건 조회가 실패하면, 다음 기준선 전에 한 라벨 변경을 놓친다.**
   - 위치: `internal/core/core.go:304-320`(사건 실패 시 `consume(e, sig, false)`), `internal/core/signals.go:177`(`baselineEvents`가 그때까지의 사건을 모두 소비).
   - 실패 예(R6 #7):
     1. 첫 배정 때 /events가 실패했다.
     2. 다음 폴링 전에 row가 done이 되고, 사람이 agent:reviewer + READY를 붙였다.
     3. 다음 폴링의 기준선이 그 `labeled agent:reviewer`를 소비했다. 회차 0개, status는 '인계 신호 없음'이다.
   - 영향이 작은 이유: 사건 조회 실패와 5분 안의 row 완료가 겹쳐야 한다. 복구도 쉽다. 사람이 agent:reviewer를 뗐다 다시 붙이면 새 사건이 생겨 회차가 만들어진다.
   - 고칠 방향(선택): 이 경우의 기준선은 배정 때 본 GitHub 시각(SignalCut) 이하의 사건만 소비한다. 아니면 상태에 '사건 기준선 미정'을 보인다.
2. **[참고] 넓힌 접두어 `**pm`, `**dev`, `**reviewer`, `**[`가 사람 답에도 걸릴 수 있다.**
   - 위치: `internal/core/signals.go:48`.
   - 안전한 쪽(재개하지 않음)으로 틀리고, 대기 사유가 보인다.
   - README '에이전트 댓글 표식'에 "사용자 답은 `**pm`/`**[` 등으로 시작하지 않는다"를 한 줄 넣기를 권한다.

### 같은 좌석 한계
- README:75에 `bin/pm handoff --to <같은 역할>`이 추가됐다. R4 #4에서 1개로 확인했다.
- GitHub만 쓸 때는 needs-user 부착 → 답 → 해제로 같은 좌석을 다시 돌릴 수 있다. 결함 2 수정 뒤 '답 → 재부착 → 해제'도 된다(R2 #2).
- 받아들일 수 있다.
