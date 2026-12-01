# EVIDENCE — agent-orchestrator (dev, 2026-11-24)

## 실제로 실행한 것
컴파일러: `/tmp/lollolfc-go.p17Zsyk5/go/bin/go` (SPEC '환경 갱신 09:33Z'의 승인된 임시 컴파일러. dev는 내려받거나 설치하지 않았다).
환경: `GOTOOLCHAIN=local GOPROXY=off`, `GOCACHE/GOMODCACHE/GOPATH=agent-orchestrator/.gocache/...`. 외부 모듈 없음(`go.mod`에 require 없음).

```
$ go version
go version go1.27.4 linux/amd64
$ gofmt -l <모든 .go 파일>        → 출력 없음 (exit 0)
$ go vet ./...                    → 출력 없음 (exit 0)
$ go build -o bin/orchestrator ./cmd/orchestrator   → exit 0
  (SPEC 09:52Z 추가 전에 빌드 확인용으로 bin/에 만들었다. bin/은 외부 조정자 소유이므로 최종 바이너리는 조정자가 다시 빌드한다.)
$ go test -count=1 ./...
ok  lollolfc.local/agent-orchestrator/cmd/orchestrator   0.020s
ok  lollolfc.local/agent-orchestrator/internal/config    0.005s
ok  lollolfc.local/agent-orchestrator/internal/core      2.182s
ok  lollolfc.local/agent-orchestrator/internal/ghclient  0.009s
ok  lollolfc.local/agent-orchestrator/internal/lock      0.004s
ok  lollolfc.local/agent-orchestrator/internal/logx      0.004s
ok  lollolfc.local/agent-orchestrator/internal/rigq      0.004s
ok  lollolfc.local/agent-orchestrator/internal/store     0.004s
$ TMPDIR=agent-orchestrator/.gocache/tmp go test -count=1 ./...   # 상태·잠금을 /mnt/c(drvfs)에 둔 실행
(8개 패키지 모두 ok, core 4.210s)
$ go test -count=1 -v ./... | grep -c '^--- PASS'   → 49
   SKIP 1개: TestHelperHoldLock (다른 테스트가 별도 프로세스로 띄우는 도우미; 직접 실행 시 skip이 정상)
```

## 실행하지 못한 것
- **`go test -race`: 실행 불가.** `-race requires cgo`; `CGO_ENABLED=1`이면 `cgo: C compiler "gcc" not found`. gcc 설치는 금지라 하지 않았다. 동시성은 아래의 실제 2프로세스 flock 테스트와 goroutine 2개 동시 실행 테스트로만 확인했다.
- **실제 GitHub API**: 호출하지 않았다(httptest 가짜 서버만).
- **실제 rig 큐 create**: 하지 않았다. rig 호출은 가짜 Runner(core 테스트)와, 테스트 바이너리를 가짜 `rig` 실행 파일로 쓰는 CLI 종단 테스트(실제 os/exec·stdin·exit code·환경변수 경로)로 검증했다.
  - 실제 rig에 대해 실행한 것은 읽기 전용 `rig queue show`(없는 ID, 내 row)뿐이다(`docs/rig-interface.md`).
  - 따라서 "같은 `--id` 재전송 시 기존 row 반환"은 **daemon 소스 근거이며 실측은 미확인**이다. SPEC §5에 따라 2차(flock)·3차(show 재조정) 장치가 이 가정 없이도 동작하도록 했다.
- 주기 실행(`--interval`): 켜지 않았다. 인자 검증만 테스트했다.

## SPEC 필수 테스트 대응
| SPEC 항목 | 테스트 |
|---|---|
| 페이지 넘김과 PR 제외 | `ghclient.TestPaginationAndPRExclusion`, `TestPageLimit` |
| assignee→좌석, 담당 없음·매핑 없음·다중 좌석·우선순위 충돌 → unrouted, 배정 안 함 | `core.TestRoutingUnroutedCasesNeverDispatch`, `TestUnroutedThenFixedIsDispatched` |
| 우선순위 변환 | `core.TestPriorityMapping` |
| `updated_at` 변경·READY 재부착에도 재배정 없음 | `core.TestRunTwiceOneRowAndEditDoesNotRedispatch` |
| 결정적 qitemId 허용 문자·길이 | `core.TestQitemIDShapeAndLength`, `TestQitemIDNoCollisionAcrossOwnerRepoBoundary`(외부 회귀: `match-dev/application` vs `match/dev-application`) |
| 두 번 돌려도 row 1개 | `core.TestRunTwiceOneRowAndEditDoesNotRedispatch`, CLI `TestEndToEndRunStatusLogsAndNoTokenLeak` |
| 동시 프로세스 2개 → 하나만, 오래 걸리는 잠금 안 빼앗음 | `core.TestConcurrentOrchestratorsDispatchOnce`, `TestOtherProcessLockIsNeverTakenOver`(실제 별도 OS 프로세스가 잠금 보유, 1.5초 동안 3회 모두 skip), `TestKilledHolderReleasesLock` |
| 상태 파일 삭제 후 같은 `--id`로만 | `core.TestStateFileDeletedResendsSameIDOnly` |
| 응답 유실 뒤 재시작해도 row 1개 | `core.TestResponseLostReconciledWithoutSecondRow`, `TestCrashAfterSendRestartReconcilesByShow`, `TestLeftoverStillReadyResendsSameID` |
| 타임아웃 후 재시도, 상한 넘으면 failed | `core.TestTimeoutRetryThenSuccess`, `TestMaxAttemptsFailsAndStops`(지수 백오프·자동 재시도 없음·retry는 같은 ID), `TestPermanentRefusalFailsImmediately` |
| 상태 파일 손상 시 덮어쓰지 않고 멈춤 | `core.TestCorruptStateStopsWithoutOverwrite`, `store.TestCorruptDetected`, CLI `TestCorruptStateExitCode`(exit 4) |
| 로그·상태 파일에 토큰 없음 | CLI `TestEndToEndRunStatusLogsAndNoTokenLeak`(실행 후 생성 파일 전체 검사), `TestGitHubErrorTokenRedactedInLogs`, `logx.TestRedaction`, `TestLogAndFilter` |

## 외부 검토(external-lollolfc-orchestrator) 지적 반영
| 지적 | 처리 | 테스트 |
|---|---|---|
| 페이지 Link가 다른 호스트면 토큰 재전송 | 설정한 API origin 밖의 Link·리다이렉트는 따라가지 않고 오류 | `ghclient.TestForeignOriginLinkNotFollowedTokenNotSent`, `TestForeignRedirectRefused` |
| 음수 duration | `Validate`에서 거부, `backoff_max >= backoff_base` | `config.TestRejects` |
| 작업 SLA 초과 표시 | `work_timeout` 또는 row의 `closureRequiredAt` 경과 시 `OVERDUE` 표시·로그 1회, 새 row 없음 | `core.TestTrackingQueueStateAndOverdue` |
| 좌석 출처 보존 | 좌석 환경변수를 지우지 않음. 좌석 ≠ `source_session`이면 거절(exit 4). 자식 rig에 토큰 환경변수 미전달 | `core.TestSeatIdentityMismatchRefusesDispatch`, CLI `TestManagedSeatMismatchRefused`, `rigq.TestFilterEnvDropsTokenKeepsSeat` |
| owner/repo 경계 ID 충돌 | 모든 ID에 `owner/repo` 해시 포함 | `core.TestQitemIDNoCollisionAcrossOwnerRepoBoundary` |
| READY 철회·조회 실패 때 leftover가 create | 이번 조회에서 READY이고 같은 좌석일 때만 create, 아니면 show만 | `TestLeftoverNotReadyIsShowOnlyNoCreate`, `TestLeftoverGitHubFailureIsShowOnly`, `TestLeftoverRoutingChangedIsWithheld` |
| redispatch가 진행 중·미상 row에도 새 ID | 기존 row가 done/handed-off로 확인될 때만 허용, failed+미상은 retry 안내 | `TestRedispatchCreatesNewGenerationRow`, `TestRedispatchOfFailedUnknownRowRequiresRetry`, CLI e2e(활성 row redispatch 거절) |

## 남은 판단·한계
- 담당자 여러 명 중 하나라도 매핑에 없으면 unrouted로 했다(SPEC "매핑에 없거나"를 엄격히 해석). 매핑된 좌석이 하나뿐이면 나머지를 무시하고 배정할지는 PM 결정.
- qitemId 형식이 바뀌었다: `qitem-gh-{owner}-{repo}-{hash10}-{N}`. `docs/pm-workflow.md`(PM 소유)의 `qitem-gh-OWNER-REPO-N` 예시는 PM이 갱신해야 한다.
- drvfs(`/mnt/c`)는 파일 권한을 무시한다(상태 파일 0600이 적용되지 않음). 토큰은 상태 파일에 없지만, 공유 PC면 `state_dir`를 Linux 경로에 두기를 권한다.
- race detector 미실행(위).

## reviewer 결함 1 수정 (10:10Z, qitem-20261124100814-0bfc63e4d74acec7)
- 현상: `canceled/denied/failed` row를 열린 row로 보아 redispatch가 거절되고, 추적·overdue가 영원히 계속됐다.
- 수정: `rigq.Closed`(canceled, denied, failed)와 `rigq.Finished`(완료 또는 닫힘)를 두었다. 닫힌 row는 추적을 멈추고 overdue에서 빠지며, redispatch가 `-r{n}`으로 허용된다. status는 `closed:<state> (not completed)`로 done과 구분한다. `docs/rig-interface.md`에 분류표와 `parked/working/needs-input`을 추가했다.
- 테스트: `core.TestRedispatchAfterClosedRow`(canceled/denied/failed 하위 3개: overdue 아님, 추적 중단, redispatch → `-r1`, row 2개), `core.TestRedispatchRefusedWhileRowOpen`(pending/in-progress/blocked/parked/working/needs-input 하위 6개: 거절), `rigq.TestTerminalClosedFinished`.
```
$ gofmt -l …  → 없음;  go vet ./... → 통과
$ go test -count=1 ./...  → 8개 패키지 ok
$ go test -count=1 -v ./... | grep -c '^--- PASS'  → 51 (하위 테스트 9개 별도)
```
race는 여전히 실행 불가(gcc 없음).

## 역할 라벨 라우팅 (11-25 10:01Z, qitem-20261125100056-e505c5ca)
- 설정 `role_label_seats` 추가. `assignee_seats`와 둘 중 하나 이상이면 된다. 대소문자·공백만 다른 중복 키와 READY·`needs-user`·우선순위 라벨과 겹치는 키는 거부한다.
- `Route` 규칙: READY 필수 → `needs-user`면 `held` → 역할 라벨 2개 이상이면 unrouted → 역할 1개면 그 좌석(매핑된 담당자와 다르면 `role/assignee conflict`, 매핑 없는 담당자는 무시) → 역할 없으면 기존 엄격 담당자 규칙 → 우선순위 충돌.
- 라벨 비교 규칙(결정): 앞뒤 공백 무시, 대소문자 무시, 가운데 글자는 정확히 일치. 이전에 대소문자만 무시하던 READY·우선순위 비교에도 같은 규칙을 적용했다.
- 새 상태 `held`. status·dry-run에 `held:needs-user`로 보이고, `run` 요약에 `held=N`이 나온다. 이전 회차에 준비된 payload(pending/dispatching)가 needs-user로 바뀌면 create를 보류한다(show만).
- dispatched 이슈는 라벨 변경에도 다시 배정하지 않는다(기존 멱등 규칙 그대로, 테스트 추가).

테스트(추가):
| 항목 | 테스트 |
|---|---|
| 역할만(dev/reviewer/pm), assignee만, 둘이 같음, 충돌(1명·일부), 매핑 없는 사람 담당자 무시, 역할 2개(담당자가 있어도), 같은 역할 대소문자 중복, 대소문자·앞뒤 공백, 가운데 공백·구분자 다름, 둘 다 없음, 우선순위 충돌, READY 필수, READY 대소문자·공백 | `core.TestRoleLabelRouting` |
| assignee_seats 없이 역할만 설정 | `core.TestRoleOnlyConfigWithoutAssigneeSeats`, `config.TestRoleLabelSeatsAloneIsEnough` |
| 실제 배정 경로(역할→create, 충돌·2개→create 없음) | `core.TestRoleRoutingDispatchesEndToEnd` |
| needs-user 보류 → 다음 회차에도 보류 → 제거 후 1번만 배정 | `core.TestNeedsUserHeldThenReleased` |
| 배정 뒤 역할 변경·needs-user 부착·역할 2개에도 재배정 없음 | `core.TestNeedsUserOrRelabelAfterDispatchNeverRedispatches` |
| 설정 검증(빈 매핑, 빈 좌석, 대소문자 중복, READY·needs-user·우선순위와 겹침) | `config.TestRejects` |
| config.example.json이 그대로 로드되고 역할 3개를 가짐 | `config.TestExampleConfigLoads` |

```
컴파일러 /tmp/lollolfc-go.p17Zsyk5/go/bin/go (go1.27.4), GOTOOLCHAIN=local GOPROXY=off,
GOCACHE/GOMODCACHE = 세션 스크래치(/tmp/claude-1000/…/scratchpad). 프로젝트 안에 .gocache 없음.
$ gofmt -l .        → 없음
$ go vet ./...      → 통과
$ go test -count=1 ./...   → 8개 패키지 ok
$ go test -count=1 -v ./... | grep -c '^--- PASS'  → 58 (하위 테스트 9개 별도, 기존 51 + 새 7)
$ CGO_ENABLED=0 GOOS=linux GOARCH=amd64 go build -trimpath -o bin/orchestrator.new ./cmd/orchestrator
  → ELF 64-bit x86-64, statically linked
```
새 바이너리 확인(가짜 GitHub = 127.0.0.1 임시 python 서버, 임시 state/log 폴더, rig_bin=/nonexistent, 운영 config·state 미사용):
```
$ orchestrator.new -config <tmp>/config.json run --once --dry-run      (exit 0, state 폴더 생기지 않음, rig 호출 없음)
#1 agent:dev                              → dispatch  dev-developer@lollolfc
#2 agent:reviewer + 담당 gh-user-dev      → unrouted: role/assignee conflict: agent:reviewer → product-reviewer@lollolfc, assignee gh-user-dev → dev-developer@lollolfc
#3 agent:dev + agent:pm                   → unrouted: multiple role labels: agent:dev,agent:pm
#4 agent:pm + needs-user                  → held:needs-user
#5 역할 없음, 담당 gh-user-reviewer        → dispatch  product-reviewer@lollolfc
#6 "Agent:PM " (대소문자·공백)            → dispatch  pm-lead@lollolfc
$ orchestrator.new -config <tmp>/config.json status   (exit 0, 빈 표)
```
운영 상태(11-25 19:03 KST 확인, 읽기 전용: `pgrep -af`의 인자, 파일 시각만 봄):
- PID 401655는 이미 없었다. 외부 조정자가 PID 414955로 재시작했다. 명령은 `bin/orchestrator -config …/config.json run --interval 5m`. 운영 `config.json`에 `role_label_seats`(agent:dev/pm/reviewer) 키가 있다(키 이름만 확인).
- 운영 `bin/orchestrator`(19:02:46)는 이번 소스로 빌드됐다. 새 문자열 6종이 모두 들어 있다. 이후 dev가 바꾼 것은 config 검증 1곳(19:02:51, 역할 라벨과 우선순위 라벨이 겹치는지 검사할 때 대소문자·공백 무시)과 테스트 서식뿐이다. 운영 설정(`agent:*`와 `P0–P2`)에는 영향이 없다.
- PM 지시(10:03Z)에 따라 추가 재시작이나 bin 교체는 하지 않는다. dev가 만든 `bin/orchestrator.new`는 혼동되지 않도록 bin/ 밖(세션 스크래치)으로 옮겼다.
- 운영 프로세스, 그 환경, config.json, state, logs는 건드리지 않았다. 실제 GitHub·rig 큐는 호출하지 않았다.

## 회차별 자동 배정과 READY → 진행중 라벨 (#19, 2026-11-25)
명세: GitHub #19(본문 완료 기준, 추가 요구사항 절), PM 인계 댓글 7165129088. dev 확인 요청 댓글 7165332220(쓰기 토큰).

구현:
- `internal/core/rounds.go` — 인계 v2 표식 파싱, 회차 생성 조건 1–4, 소비 기록(`handoff_seen_id`, `handoff_baseline_at`), 도입 기준선, 라벨 동기화 가드.
- `core.go`:
  - 폴링 순서는 track → 라벨 동기화 → 다음 회차다.
  - redispatch는 그 시점까지의 인계를 소비한다.
  - 회차 기록(`rounds`)을 남긴다.
- `route.go` — `HandoffQitemID`(`-h{댓글ID}`, 길이 제한 유지).
- `store.go` — `Round`(n, prev, prev_seat, via, comment_id, to, seat, qitem_id, at, queue_state, started, label_sync), `wait`.
- `ghclient/comments.go`:
  - 댓글 목록(since, 페이지, 같은 origin만 따라감).
  - 라벨 추가와 제거(404는 성공으로 본다).
  - 라벨 생성(already_exists는 성공으로 본다).
- `config` — `write_token_env`, `in_progress_label`(기본 `진행중`)과 그 검증.
- `main.go`:
  - 쓰기 토큰이 있을 때만 라벨 쓰기를 켠다.
  - 자식 rig 프로세스에서 두 토큰을 모두 뺀다.
  - 로그에서 두 토큰을 모두 가린다.
  - status에 ROUND·STARTED 열과 대기 사유를 보인다.
- `cmd/pm`(PM 소유)은 손대지 않았다. 인계 때 진행중 → READY 복원과 `pm start`는 PM이 14:30Z에 넣었다.

| 완료 기준 | 테스트 |
|---|---|
| 개발→리뷰→수정 개발→재리뷰: 수동 redispatch 없이 서로 다른 row 4개가 순서대로 생긴다. 매 회차 pending=READY, claim=진행중(역할 유지), 인계=READY 복원. 같은 역할·같은 사유도 새 회차. 재조회해도 늘지 않는다 | `core.TestFourRoundTripWithoutRedispatch` |
| 일반 댓글·옛 표식·라벨만 편집 → 회차 없음 | `core.TestNoRoundWithoutExplicitHandoff` |
| 도착 순서(댓글 → row 종료 → 라벨) 무관, 조건이 다 맞는 폴링에서 생성 | `core.TestArrivalOrderDoesNotMatter` |
| needs-user 대기, READY 철회·닫힘 제외, 다시 열리면 한 번만 생성 | `core.TestRoundWaitsAndExclusions` |
| 응답 유실·재시작·재조회는 같은 ID. 전송 실패 → failed → retry가 같은 ID로 복구 | `core.TestRoundRecoveryNoDuplicate` |
| 수동 redispatch와의 경합: redispatch가 인계를 소비함. 자동 row가 열려 있으면 redispatch 거절 | `core.TestRedispatchConsumesHandoff` |
| 도입 기준선: 옛 state(#17 형태)의 인계를 다시 실행하지 않음. 도입 후 인계는 처리 | `core.TestLegacyBaselineDoesNotReplay` |
| 지난 회차가 새 회차의 READY를 덮어쓰지 않음, 재시작 후 다시 바꾸지 않음, 떼기 실패는 재시도 | `core.TestLabelSyncGuards` |
| `pm start`로 이미 진행중이면 쓰지 않음 | `core.TestLabelSyncSkipsManualStart` |
| 댓글은 row가 끝난 READY 이슈만 조회. 조회 실패 시 대기 사유 | `core.TestCommentsFetchedOnlyWhenDue` |
| ID 결정성·길이, v2만 인정 | `core.TestHandoffQitemIDDeterministicAndBounded` |
| GitHub 댓글·라벨 API(인증, since, 페이지, 404/422 처리), 외부 origin 링크 거절 | `ghclient.TestCommentsAndLabelWrites`, `TestCommentsRefuseForeignLink` |
| 새 설정 검증 | `config.TestRejects`, `TestLoadDefaultsAndRelativeDirs`, `TestExampleConfigLoads` |

```
$ gofmt -l .  → 없음     $ go vet ./...  → 통과
$ go test -count=1 ./...  → 8개 패키지 ok, --- PASS 71 / FAIL 0 (core는 -count=3도 통과)
$ CGO_ENABLED=0 GOOS=linux GOARCH=amd64 go build -trimpath -o bin/orchestrator.new ./cmd/orchestrator
  → md5 dc8a2c069a01044195006b593ed33058, ELF x86-64 static
```
운영 state 사본으로 업그레이드 리허설:
- 조건: 세션 스크래치 폴더, GitHub 읽기는 dev 토큰. rig는 show만 실제로 부르고 create는 막아 기록하는 래퍼다. 좌석 환경변수를 빼고 두 번 실행했다.
- 10개 이슈 모두 `round_baseline`이 찍혔다. create 시도 0건, rounds=0이다.
- #17은 다시 실행되지 않았다.
- #19는 "인계 댓글 없음(도입 전 인계 댓글 7165129088 to=agent:dev는 기준선으로 소비됨 — 필요하면 redispatch)"로 표시됐다. 명세의 기준선 규칙대로다.
- 운영 `state/state.json`의 md5는 그대로이고, 운영 `bin/orchestrator`의 md5(bcee49f7…)도 그대로다.

남은 것 / 제약:
- 라벨 동기화에는 `ORCH_GITHUB_WRITE_TOKEN`(사용자 결정, #19 댓글 7165332220)이 필요하다. 없으면 동기화만 꺼지고, 회차 자동 배정은 읽기 토큰으로 동작한다. 그동안 착수 표시는 `pm start`(수동)로 한다.
- 교체와 재시작은 외부 조정자가 README '재시작' 절차대로 한다. 운영 프로세스, config.json, state, logs, `bin/orchestrator`는 건드리지 않았다. 실제 GitHub 라벨과 큐에는 쓰지 않았다(dev의 #19 확인 댓글 1건 제외).
- 시각 비교: 댓글 created_at(GitHub)과 로컬 배정 시각을 비교한다. 자동 회차는 댓글 ID로도 소비를 기록하므로 시계 차이로 중복이 생기지 않는다. since 창에는 10분 여유를 둔다.

### #19 리뷰 결함 수정: 인계 소비를 댓글 ID 워터마크로 (2026-11-26, 회차 row `qitem-gh-…-19-h7166107294`, 리뷰 댓글 7166107294)
결함: 인계를 소비했는지를 로컬 시각과 GitHub `created_at`으로 판정했다.
- GitHub 시계가 앞서면 redispatch 뒤 같은 인계로 자동 회차가 또 생겼다(중복).
- 로컬 시계가 앞서면 배정 직후의 인계를 놓쳤다(누락).

수정 (`internal/core/rounds.go`, `core.go`, `store/store.go`):
- 소비는 `id > handoff_seen_id`로만 판정한다. 시간 창(`since`)도 없앴다.
- 워터마크는 세 곳에서 올린다. 자동 회차는 그 댓글 ID로 올린다. 첫 배정·redispatch 회차 준비와 `redispatch` 명령은 그 순간의 최신 v2 인계 ID로 올린다.
- 첫 배정 때 댓글 조회에 실패하면 그 폴링에는 배정하지 않는다.
- 이전 버전이 시각 기준으로 남긴 state는 첫 조회 때 한 번만 ID로 바꾼다(`handoff_marked`, 로그 `handoff_watermark`).
- 회차 번호는 마지막 번호 다음으로 잇는다(legacy 3 → 4).
- README에 '회차 row failed → `retry N`' 안내를 넣었다.

| 확인 | 결과 |
|---|---|
| 새 단위 테스트 `TestClockSkewRedispatchNoDuplicate`(GitHub +30초, redispatch 때 조회 성공/실패) | 중복 0 |
| `TestClockSkewFastHandoffNotMissed`(GitHub −30초) | 누락 0 |
| `TestTimeBasedStateMigratesToWatermark` | 옛 인계 재실행 없음, 번호 3→4 |
| `TestInitialDispatchWaitsForWatermark` | 조회 실패 시 배정 보류, 복구 후 1개 |
| 리뷰어 재현 G(GitHub 0/30/3초 앞섬 + redispatch) | 새 create 1→**0** (세 경우 모두) |
| 리뷰어 재현 D(로컬 0.5/30/300초 앞섬) | 30·300초 누락 → **모두 생성** |
| 리뷰어 재현 A·B·C·E·F | 이전과 동일(E 회차 번호만 2→4로 바로잡힘) |
| `go test -count=1 ./...` | 75 PASS / 0 FAIL, gofmt·vet 깨끗 |
| 운영 state 사본 리허설(실제 GitHub 읽기, create 차단) | create 0건, 운영 state·`bin/orchestrator`(9f2eeaf0) 불변 |

- 산출물: `bin/orchestrator.new` md5 e9b74540a2e68e9bea805ef07d038b6f. 교체는 외부 조정자가 한다.
- 재현 방법: 운영 bin을 건드리지 않도록 세션 스크래치에 `docs/review-evidence` 구조를 복사했다. 거기에 새 빌드를 `bin/orchestrator`로 넣고 `rounds19/run_*.sh`를 실행했다.

## #24 라벨 변경·사용자 답변만으로 다음 회차 (2026-11-26, PM 조율 서브에이전트)
무엇을 바꿨나:
- `internal/ghclient/events.go`(새): `/issues/N/events`를 페이지를 넘겨 읽는다. `labeled`/`unlabeled`만 남긴다. 다른 origin 링크는 따라가지 않는다. 한 페이지라도 실패하면 전체 실패다.
- `internal/core/signals.go`(새): 라벨 신호, needs-user 재개 신호, 에이전트 댓글 판정(`IsAgentComment`), 두 워터마크 소비, 도입 기준선.
- `internal/core/rounds.go`: `nextRound`가 댓글과 사건을 함께 읽고 신호 하나를 고른다(인계 댓글 > 라벨 > 재개). 회차를 만들면 보이는 댓글·사건을 모두 소비하고 `signal_cut`(GitHub 시각)을 남긴다.
- `internal/core/core.go`: 첫 배정·redispatch 준비와 `redispatch` 명령이 사건 워터마크도 올린다. 폴링 처음에 기준선이 없는 이슈의 사건을 한 번 소비한다.
- `internal/core/route.go`: `EventQitemID`(`…-e{사건ID}`).
- `internal/store/store.go`: `event_seen_id`, `event_marked`, `signal_cut`, 회차의 `event_id`, `signal_at`.
- `cmd/orchestrator/main.go`: 사건 조회 연결. status NOTE를 80바이트에서 자를 때 한글 글자가 깨지지 않게 했다.
- `cmd/pm/github.go`: `pm`이 다는 모든 댓글 끝에 `<!-- agent-comment -->`를 붙인다(이미 있으면 그대로).
- 판단 규칙은 README '라벨만으로 넘기기', 'needs-user 재개 조건', '에이전트 댓글 표식', '신호 합치기와 중복 방지'에 있다. `docs/pm-workflow.md` 7절도 고쳤다.

테스트(`docs/review-evidence/rounds24/tests.txt`):
- 본 모듈 `go test -count=1 ./...` **106 PASS / 0 FAIL**(SKIP 1은 잠금 테스트 보조 프로세스). 새 테스트는 core 16개, ghclient 2개다. 기존 #19 테스트는 고치지 않고 그대로 통과한다.
- `cmd/pm` 모듈 **30 PASS / 0 FAIL**(handoff 댓글의 agent 표식 확인 추가).
- `go build`, `go vet`, `gofmt -l` 두 모듈 모두 깨끗하다.

시나리오(실행 파일 + 가짜 GitHub(사건 포함) + 가짜 rig, `docs/review-evidence/rounds24/run_a~d.sh`, 출력 `out-a~d.txt`, 모두 `[OK]`, FAIL 0):

| 시나리오 | 기대 row | 결과 |
|---|---|---|
| 라벨만으로 Dev→Reviewer→Dev | 서로 다른 3개(순서대로) | 3 (`(base)`, `-e114`→rev, `-e120`→dev) |
| needs-user → 답 → 해제 + 역할 + READY | 1(같은 좌석) | 1 (`-e129`→dev, via=resume) |
| 답 없이 needs-user만 해제(+에이전트 표식 댓글 4종) | 0 + 대기 사유 | 0, `대기: needs-user 해제 전 사용자 답변 없음(…)` |
| 해제 뒤에 단 답 / 다시 붙였다 답·해제 | 0 / 1 | 0 / 1 |
| 조회 사이 needs-user 부착·답·해제 | 1 | 1 |
| `pm handoff`(댓글 → 라벨, row 진행 중에 인계) | 1 | 1 (`-h…`), 리뷰 끝난 뒤에도 추가 0 |
| 라벨이 먼저 보이고 댓글은 다음 폴링 | 1 | 1 (`-e127`), 늦은 댓글로 추가 0 |
| 동시 도착 | 1 | 1 (`-h…`) |
| 댓글이 먼저, 라벨 사건이 늦게 보임 | 1 | 1, 늦은 사건으로 추가 0 |
| 진행 중 라벨 변경 | 끝날 때까지 0, 끝난 뒤 1 | 0 → 1 |
| create 응답 유실 + run 3회 | 같은 ID, 중복 0 | row 2개(추가 1) |
| 재시작(회차 만든 뒤 state를 이전으로 되돌림) | 같은 ID, 중복 0 | 같은 ID 재전송 1회, row 그대로 |
| events 2페이지 500 | 그 폴링 0, 다음 1 | 0 → 1 |
| comments 500 | 그 폴링 0, 다음 1 | 0 → 1 |
| 업그레이드: 운영 바이너리(ef337fbb…)로 state·이력을 만든 뒤 교체 | 미소비 v2 인계 1개만 | 1(#4 인계 댓글), 라벨·needs-user 이력 재실행 0 |
| 교체 뒤 사람 동작(진행 중이던 이슈의 라벨 변경, 교체 전 답 + 교체 뒤 해제, 라벨 다시 붙임) | 각 1 | 각 1 |

산출물:
- (1차, 리뷰에서 수정 필요 판정) `bin/orchestrator.new` sha256 `c125e926…`, md5 `9892b63a…`. 아래 '수정 1차'의 빌드로 바뀌었다.
- 지금 운영 `bin/orchestrator`: sha256 `ef337fbb…`, md5 `e9b74540…`(바꾸지 않았다).

운영 state 사본 리허설(`docs/review-evidence/rounds24/rehearsal.txt`, `rehearse.py`):
- 운영 `state/state.json` 사본(sha256 `b73e4cd9…`, 13개 이슈) + 새 바이너리 + 실제 GitHub **읽기** + 가짜 rig(사본의 queue 상태로 show 응답).
- 이 셸은 좌석(pm-lead) 신원이라 신원 검사를 숨기지 않고, 리허설 전용 설정의 `source_session`을 그 좌석으로 두었다. 가짜 rig라 실제 큐 row는 생기지 않는다. `write_token_env`는 비워 라벨 쓰기를 껐다.
- 결과: `run --once` 2회, **create 0**, show 2. 13개 이슈 모두 `event_baseline`이 찍혔다(첫 실행 1회만). #21은 `needs-user 보류`, #22는 in-progress 그대로다.
- 실제 사건 ID(약 37e9)와 댓글 ID(약 7e9)가 서로 다른 번호 공간임을 실데이터로도 확인했다.

알려진 한계:
- 같은 역할 좌석으로 라벨만 다시 붙이는 것은 회차가 아니다. 같은 좌석으로 다시 돌리려면 needs-user 재개나 `redispatch`를 쓴다.
- `signal_cut`은 초 단위 GitHub 시각이다. 회차를 만든 바로 그 초에 생긴 새 신호는 소비된 것으로 본다(사람 손으로는 사실상 생기지 않는다).
- 에이전트가 표식 없이 손으로 단 댓글은 needs-user 뒤에 사용자 답변으로 세어질 수 있다. 표식 규칙을 지켜야 한다.
- row가 진행 중일 때 needs-user가 붙고 답·해제까지 끝난 뒤, row가 끝나고 READY가 다시 붙으면 재개 회차가 생긴다(READY가 승인 신호이므로 의도된 동작으로 본다).
- `pm handoff` 댓글 본문의 "다음: … `orchestrator redispatch N`" 안내 문구는 #19 이전 문구 그대로다(PM 도구 문구, 이번에는 바꾸지 않았다).
- 교체·재시작은 외부 조정자가 README '재시작' 절차대로 한다. 운영 프로세스, `bin/orchestrator`, `bin/pm`, config.json, state, logs는 건드리지 않았다.

### #24 리뷰 지적 수정 1차 (2026-11-26, `docs/review.md` '#24 검증')
- [중] 재개는 **가장 최근 needs-user 해제 하나만** 본다. 그 보류에 답이 없으면 대기한다(`signals.go` pick의 needs-user 부분).
- [중] 답변 구간을 status 안내와 맞췄다(`signals.go` answerFor).
  - 끝은 해제 시각(포함)이다.
  - 시작은 현재 회차 뒤의 직전 needs-user 해제다. 없으면 그 뒤 처음 붙은 needs-user다(포함).
  - 현재 회차를 만들 때 이미 있던 댓글(`signal_cut`)과 기준선 이전 댓글(`answer_floor`, 새 필드)은 세지 않는다.
  - 기준선 때 보류 중이면 `answer_floor`는 그 부착 시각이다. 그래서 보류 중에 이미 달린 답은 센다.
  - 안내문은 '답 댓글을 달고 needs-user를 다시 붙였다 떼면 재개'다.
- [중하] 에이전트 첫 줄 접두어를 `**[`, `**dev`, `**reviewer`, `**pm`까지 넓혔다(대소문자 무시). 실제 #21 첫 줄로 테스트했다. README에 두 가지를 적었다. 운영 `bin/pm`은 다시 빌드해 바꾼 뒤부터 표식을 붙인다. 같은 좌석으로 다시 돌리려면 `bin/pm handoff --to <같은 역할>`을 쓴다.
- [하] 첫 배정 때 사건 조회만 실패하면 배정은 그대로 한다(`core.go` 준비 단계). 사건 기준선은 다음 폴링의 기준선 단계가 잡는다.
- R4 #2(진행 중 needs-user 왕복 뒤 READY만 다시 붙이면 재개)는 위 한계 그대로 둔다.

확인:
- 본 모듈 **111 PASS / 0 FAIL / 1 SKIP**. 새 테스트는 5개다: `TestResumeOnlyLatestRemoval`, `TestResumeAnswerBeforeReAdd`, `TestResumeIgnoresRealAgentLineAndOldComments`, `TestResumeLegacyHoldAcrossUpgrade`, `TestFirstDispatchNotBlockedByEvents`.
- cmd/pm **30 PASS / 0 FAIL**. 두 모듈 모두 build·vet·gofmt가 깨끗하다(`rounds24/tests-fix1.txt`).
- rounds24 run_a~d: OK 9+10+6+4, FAIL 0(`out-a~d.txt` 갱신).
- 리뷰어 run_r1~r4: 기대값은 바꾸지 않았다. 모두 OK이고 R2 #1=0, R2 #2=1, R3 #1=0이다(`review/out-r*-fix1.txt`).
- 운영 state 새 사본으로 리허설: create 0, show 2. 13개 이슈 모두 기준선을 잡았다(`rehearsal-fix1.txt`).
- 산출물: `bin/orchestrator.new` sha256 `fb38f63dc8ccda98007f0a2b8e75713bc073ba3617c85ee78b6cdc32f3378289`, md5 `06101db551f05e2805723e9767ecaf02`.
- 적용할 때는 `bin/pm`도 `cmd/pm` 소스로 다시 빌드해 함께 바꾼다(agent 표식).

### #24 규칙 개정 v3: 사람이 바꾼 대로 배정 (2026-11-26, PM 댓글 09:52Z)
운영 결함(#22): fb38f63d는 '답이 해제보다 먼저'를 요구했다. 사용자가 09:39:50Z `needs-user` 해제, :51 `agent:pm` 부착, :52 댓글 순서로 바꾸자 '해제 전 사용자 답변 없음'으로 배정하지 않았다. 이전 회차도 PM 좌석이라 같은 좌석 제한에도 걸렸다.

새 규칙(`internal/core/signals.go` pick·changeCut, `rounds.go` nextRound):
- 현재 row가 끝났다(done/handed-off/canceled/denied/failed).
- 이슈가 열려 있고, 역할 1개 + READY이며, needs-user가 없다.
- 지난 회차 뒤에 변화가 있다(라벨 사건, 표식 없는 댓글, v2 인계 댓글).
- 그러면 **지금 역할 좌석**으로 1개를 만든다. 같은 좌석도 된다. 답·순서·같은 좌석 제한은 없앴다.
- ID는 다음 순서로 정한다.
  1. v2 `to=`가 지금 역할과 같으면 `-h{댓글}`
  2. 아니면 최근 라벨 사건 `-e{사건}`
  3. 그다음 사람 댓글 `-c{댓글}`(새 `CommentQitemID`)
  4. v2 `to=`가 지금 라벨과 다르면 지금 라벨을 따른다.

중복과 반복 방지:
- 회차를 만들면 보이는 것을 모두 소비하고, `signal_cut`을 회차를 만든 신호 시각 이상으로 둔다.
- 라벨 사건과 사람 댓글은 `signal_cut + 60초`(GitHub 시각, 묶음 유예)까지 소비한다. 그래서 pm handoff 댓글→라벨, 사람의 해제→역할→댓글은 폴링이 사이에 끼거나 늦게 보여도 1개다.
- v2 댓글에는 유예가 없다. rounds19 재실행에서 빠른 다음 인계가 삼켜지는 것을 잡아 고쳤다.
- 착수하면 READY→progress로 바뀌어 반복되지 않는다.
- `signal_cut`이 없는 옛 항목은 `answer_floor`(기준선)를 기준점으로 쓴다. 기준선은 v2 인계 댓글을 소비하지 않는다(#19 보류 인계 유지).
- 첫 배정 때 /events가 실패하면 그 폴링의 이슈 `updated_at`을 `event_cut_pending`(새 필드)으로 둔다. 다음 기준선은 그때까지만 소비하므로 그 뒤의 사람 변경이 남는다. 리뷰 R6 #7의 한계를 해소했다.

테스트(`rounds24/tests-v3.txt`):
- 본 모듈 **117 PASS / 0 FAIL / 1 SKIP**, cmd/pm **30 / 0**, build·vet·gofmt 깨끗.
- #24 테스트를 새 규칙으로 다시 썼다. 답·순서 기대는 없앴다.
- 새로 넣은 테스트: `TestIssue22Sequence`(폴링이 묶음 뒤 / 사이), `TestNeedsUserRemovedWithoutAnswerAssigns`, `TestSameSeatLabelMakesRound`, `TestCommentSignals`, `TestNoLoopAfterClaim`, `TestHandoffOtherRoleLabelsWin`, `TestUpgradeFromFirst24State`, `TestFirstDispatchEventsFailThenChange`, `TestFastHandoffNotSwallowedByGrace`.

시나리오(새 바이너리, 가짜 GitHub. `run`은 폴링 전에 가짜 시계를 61초 넘긴다(5분 폴링 모사). 묶음 안 폴링은 `run_now`):

| 스크립트 | 결과 |
|---|---|
| run_a 라벨만 Dev→Rev→Dev, needs-user 답 있음/없음, 같은 좌석 재부착, 에이전트 댓글만 0·사람 댓글 1, READY 남은 채 끝나도 반복 0 | 11 OK |
| run_b pm handoff 중복 방지(늦게 보인 쪽은 READY가 남은 채 끝낸 가장 불리한 경우로 바꿈) | 10 OK |
| run_c 응답 유실·재시작·events/comments 페이지 실패 | 6 OK |
| run_d #19 운영본(e9b74540)→새 바이너리 기준선 | 4 OK |
| run_e #22 실제 순서(묶음 뒤 폴링 / 라벨과 댓글 사이 폴링): 각 PM 1개, 반복 0 | 4 OK |
| run_f 지금 운영본(fb38f63d)으로 #22 상황 재현(1차는 0개) → 새 바이너리: PM 1개, 보류·무변화·기준선 이전 댓글 0 | 1 OK |
| 리뷰어 r1~r6(`review/out-r*-v3.txt`) | 16 OK, 0 FAIL |

리뷰어 기대값 변경(규칙 개정 때문, 각 스크립트 2행에 적음):
- R1 #1: 0→1. 같은 좌석으로 돌아온 라벨 변경도 배정한다.
- R2 #1: 0→1.
- R2 #2: 측정을 첫 해제 앞으로 옮겼고, 합계는 1이다. 답 없는 해제에서 바로 생긴다.
- R3 #1·#2: 0→1.
- R5 합계: 2→4.
- R4 #2·#3 참고 출력은 1이다.
- R6는 바꾸지 않았다. #7은 이제 기대대로 1이다.

rounds19 회귀(`review/rerun19-v3-diff-*.txt`): a·c~g는 문구와 GET 수만 다르다. b의 차이 2건은 규칙 변경에 따른 의도된 결과다.
- #3: v2 to=reviewer인데 사람이 라벨을 dev로 되돌렸다. 이전에는 대기, 지금은 dev 회차다.
- #1: 이전 row가 canceled다. 이전에는 자동 없음, 지금은 지금 라벨 좌석 회차다.

리허설(`rehearsal-v3.txt`): 운영 state 새 사본(fb38f63d가 쓴 state) + 실제 GitHub 읽기 + 가짜 rig.
- **create 1건**: #22 → PM(`…-22-e37351653367`, via label, 회차 8). 09:39Z 사용자 변경이 기준선 뒤에 있으니 정당하다.
- 나머지는 READY 목록에 없어 0이다. 두 번째 실행은 0이다.

산출물: `bin/orchestrator.new` sha256 `d953575835e597ac070cec8f64aa28435862988c13aade090ecf4d7daf9c374a`, md5 `deabac4120b94d27ff0944b9269495e5`.

남은 위험:
- 운영 config에 `write_token_env`가 없어 READY→progress 동기화가 꺼져 있다. 좌석이 `pm start`를 하지 않고 표식 없는 댓글을 달면, 같은 좌석으로 반복 배정될 수 있다. 쓰기 토큰을 켜거나 표식 규칙을 지키게 하기를 권한다.
- 묶음 유예 60초 안에 사람이 바꾼 것은 직전 회차에 포함된 것으로 본다. 폴링이 사람의 편집 도중에 끼면 그 뒤 60초 안의 추가 변경은 새 회차를 만들지 않는다.
- GitHub 사건 API 지연이 60초를 넘으면 pm handoff의 늦은 라벨 사건이 다음 변화로 보일 수 있다. 그래도 READY가 progress로 바뀐 뒤라면 영향이 없다.

### #24 v4: 트리거는 명시적 라벨 결정만 (2026-11-26, 리뷰 '#24 재검증 v3'와 PM 결정)
v3 리뷰 결함은 세 가지였다.
- 경합 때 잘못된 좌석이 배정됐다(V2 #3, V3 #2·#3).
- 60초 유예가 두 번째 결정을 삼켰다(V2 #1·#2).
- 좌석 자신의 댓글이나 P1 변경으로 같은 좌석이 반복 배정됐다(V1 #1·#5·#6).
- row를 취소한 뒤 재배정됐다(V4 #1).

바꾼 것:
- **트리거**(`signals.go` triggerKind·pick)를 다음으로 한정했다.
  - 지난 회차 뒤의 `labeled agent:*`, `labeled READY`, `unlabeled needs-user`
  - `pm handoff`의 v2 댓글
  - 댓글(표식 유무 무관), P1, progress, READY 제거, 역할 제거는 트리거가 아니다. 사람 댓글 회차(`-c`)는 없앴다.
- **역할 확정**(`rounds.go` nextRound, 새 `ghclient.GetIssue`, `Orchestrator.Issues`): 신호를 읽은 뒤 `GET /issues/N`으로 라벨을 다시 읽어 판단한다.
  - 가장 최근 역할 부착이 지금 라벨과 다르고 되돌려지지 않았으면 보류한다(`라벨 변경 반영 대기`).
  - v2 to≠지금 역할이면, 그 댓글 뒤에 트리거 사건이 있을 때만 라벨을 따른다. 없으면 대기한다(#19와 같다).
- **유예**: 만든 회차와 같은 결정만 `signal_cut + 60초`까지 소비한다. 같은 결정은 READY 부착, needs-user 제거, 같은 좌석 역할 부착이다. 다른 좌석의 역할 부착은 유예로 소비하지 않는다.
- **READY만** 다시 붙인 경우는 한 폴링 더 확인한다(`pending_ready`, 새 필드). V2 #3처럼 'READY 먼저 → 10초 뒤 역할 변경'이면 dev가 잘못 배정되지 않는다. 같은 좌석 READY 재부착은 한 폴링 늦게 배정된다. PM 결정에 없던 추가다. 이 장치가 없으면 V2 #3의 'dev 0' 기대와 PM 결정 1('READY 재부착으로 같은 좌석')이 충돌한다.
- README: 트리거 목록, '멈추려면 READY를 떼거나 이슈를 닫는다', 쓰기 토큰 권장을 적었다. 댓글 트리거 문장은 지웠다. `docs/pm-workflow.md` 7절도 같다.

테스트(`rounds24/tests-v4.txt`):
- 본 모듈 **128 PASS / 0 FAIL / 1 SKIP**, cmd/pm **30 / 0**, build·vet·gofmt 깨끗.
- 새로 넣은 테스트: `TestCommentsAndOtherLabelsNeverTrigger`, `TestCancelWithCommentDoesNotRestart`, `TestReadyOnlyWaitsOnePoll`, `TestSecondDecisionNotSwallowed`(done/canceled), `TestListRaceUsesConfirmedLabels`, `TestHandoffMismatchWaits`(바로/2분 뒤), `TestLabelSettleWait`, ghclient `TestGetIssue`.
- 댓글 트리거 테스트(`TestCommentSignals`)는 '댓글·P1은 0, 역할 재부착은 1'로 바꿨다.

시나리오: `run_all.sh`로 a~f, r1~r6, v1~v4를 **쓰기 토큰 있음/없음 두 방식** 모두 돌렸다(`rounds24/v4-summary.txt`; 개별 출력은 v4.1 재실행 `rounds24/v41/`로 대체).

기대값이 바뀐 곳(각 스크립트 2행에 이유를 적었다):
- run_a #5: 사람 댓글 1→0(결정 1). 대신 역할 재부착 1을 확인한다.
- run_f: 옛 바이너리 변수를 `FB_BIN`으로 바꿨다. run_all이 #19 바이너리를 `OLD_BIN`으로 넘겨 섞이던 문제를 막는다.
- r6: 입력만 보정했다. 직접 만든 이슈에 updated_at을 넣었다(실제 GitHub와 같게). 기대값은 그대로다.
- r1~r5: v3 기대 그대로 통과한다. 해제는 needs-user 제거 트리거, 같은 좌석 재부착은 역할·READY 부착 트리거다.
- v1~v4: 리뷰어 기대 그대로 통과한다(V1 반복 0, V2 pm 1·reviewer 1·dev 0, V3 reviewer 1·dev 0, V4 취소 0).

rounds19 회귀(`review/rerun19-v4-diff-*.txt`): a, c~g는 문구와 GET 수만 다르다. b의 차이는 #1 하나다. 이전 row가 canceled인 뒤 pm handoff v2 댓글이 오면 회차를 만든다(terminal에 canceled 포함, v2는 트리거). b #3(v2 to≠라벨)은 이제 #19처럼 대기해 #19와 같아졌다.

리허설(`rehearsal-v4.txt`, 운영 state 새 사본 sha256 13c4216d…):
- **create 정확히 1건**: #22 → pm-lead, `…-22-e37351653367`(09:39:51Z `labeled agent:pm`).
- 두 번째 실행은 0건이다. 다른 이슈는 READY 목록에 없어 0이다.

산출물: `bin/orchestrator.new` sha256 `f57b4f18b99a22fc1725edd35ebd32574c4fe2382564ab75ac6958e35a923989`, md5 `eba0eb4eed6b3a080e811a44cd75a4c9`. 소스에서 다시 빌드한 것과 바이트가 같다.

운영 적용 조건: 쓰기 토큰(`write_token_env`)을 켜기를 권한다. 꺼져 있어도 v4에서는 좌석 댓글이나 P1으로 반복되지 않는다(V1 no-write 통과).

### #24 v4.1: needs-user 해제만인 묶음도 한 폴링 확정 (2026-11-26, 리뷰 v4 조건부 통과 뒤 PM 결정)
- 남은 오배정은 V5 #7이다. 보류 중에도 역할 dev가 남은 채 needs-user를 뗐고, 그 사이 폴링이 돌고, 10초 뒤 역할이 reviewer로 바뀌었다. 그러자 dev 회차가 하나 더 생겼다.
- 수정(`signals.go` pick 끝부분): 역할 라벨 부착이 없는 묶음(READY만, needs-user 해제만, 또는 둘 다)은 한 폴링 더 확인한다(`pending_ready`). status는 `대기: needs-user 해제만 — 다음 폴링에 확정`이다. 역할 라벨이 붙으면 바로 배정한다.
- #22(해제 → `agent:pm` → 댓글)는 역할 부착이 있어 첫 폴링에 1개가 생긴다. #21처럼 역할을 그대로 두고 해제만 하면 한 폴링 늦게 1개가 생긴다.
- README와 pm-workflow 7절을 고쳤다.
- 테스트: 본 모듈 **129 PASS / 0 FAIL / 1 SKIP**(새 `TestUnholdOnlyWaitsOnePoll`), cmd/pm **30 / 0**, build·vet·gofmt 깨끗(`rounds24/tests-v41.txt`).
- 시나리오: `run_all.sh`(a~f, r1~r6, v1~v5)를 쓰기 토큰 있음/없음 두 방식으로 돌렸다. 결과는 `rounds24/v41-summary.txt`, `rounds24/v41/*.txt`에 있다.
- rounds19 회귀(`review/rerun19-v41-diff-*.txt`): v4와 같다. b #1(canceled 뒤 v2 → 회차)만 다르다.
- 리허설(`rehearsal-v41.txt`, 운영 state 새 사본 sha256 13c4216d…): #22 → pm-lead **1건**이 첫 실행에서 바로 생긴다. 두 번째 실행은 0, 나머지도 0이다.
- 산출물: `bin/orchestrator.new` sha256 `e9c3bbe7000fc12dfe1b5894a551b2faf81ec0b2f94fd44b4ea96c473a71ad96`, md5 `94e04e8a09538d83bb22f12bf221e08a`.


## #35 진행 중 이슈가 닫히면 PM과 담당 좌석에 알림 (2026-12-02, dev)
- 변경
  - `internal/core/closed.go`(새 파일)
  - `internal/core/core.go`: 회차 뒤 `closures` 호출. ListReady 결과의 `state=closed`는 건너뛴다(방어).
  - `internal/ghclient/ghclient.go`: `ListClosed`, 닫힘 필드 `state_reason`·`closed_at`·`closed_by`
  - `internal/rigq/rigq.go`: `Send`(`rig send`)
  - `internal/store/store.go`: 닫힘 필드
  - `cmd/orchestrator/main.go`: 연결, status NOTE, `closures_notified=N`
  - 설정 변경은 없다. PM 좌석은 기존 `role_label_seats["agent:pm"]`을 쓴다.
- **v4.1 배정 규칙은 손대지 않았다**(라벨 트리거, 60초 유예, `pending_ready`, redispatch 가드).
- 폴링 요청 증가: 추적 중인 이슈(row가 있었고 이번 폴링에 열린 READY로 안 보인 것)가 있을 때만 저장소마다 목록 1회 늘어난다. 새 닫힘을 찾았을 때만 이슈 1건을 더 읽는다(`closed_by`).

### 시험 (Go 1.27.4, `/tmp/lollolfc-ux-go-t9mzypf4`, 캐시는 /tmp, `GOPROXY=off`)
- `gofmt -l .`: 출력 없음
- `go vet ./...`: 출력 없음
- `go test ./...`: 8개 패키지 모두 ok. 기존 v4.1 회귀(`rounds24_test.go`, #24 결함 재현)를 포함한다.
- `go test -race`: 이 환경은 cgo가 없어 실행하지 못했다(`-race requires cgo`).
- 새 단위 시험(`internal/core/closed_test.go`)

| 시험 | 확인 |
|---|---|
| `TestClosedIssueNotifiesPMOnceAndSeatOnce` | 닫힘 → PM row 1(본문: 제목·이유·닫은 사람·역할 라벨·열린 row), 담당 좌석 알림 1, 좌석 row 상태 그대로. 같은 닫힘 재폴링 2회 → 0 |
| `TestReopenAndCloseAgainIsANewClosure` | 다시 열림만으로는 row 없음. 다시 닫으면 PM row 1개 더(`not_planned`) |
| `TestNotPlannedAndFinishedRowNoSeatNotice` | `not_planned` 구분. 끝난 row면 좌석 알림 없음, '열린 row: 없음' |
| `TestClosedIssueWithReadyAndRoleLabelGetsNoRound` | 닫힌 이슈에 READY·`agent:pm`이 남아도 회차·row 없음. 목록이 `state=closed`를 섞어 줘도 없음 |
| `TestClosedListFailureRetriesAndPMCreateFailureKeepsOneRow` | 목록 실패·PM row 거절 → 알림 안 함으로 남고 다음 폴링에 같은 id로 다시 → row 1, 좌석 알림 1 |
| `TestClosureOffWithoutLister` | `Closed`가 nil이면 예전 동작 |

- `internal/ghclient` `TestListClosedParamsAndClosureFields`: `state=closed&sort=updated&direction=desc&since=…`(UTC), PR 제외, 닫힘 필드 읽기

### 실제 GitHub dry-run (임시 상태·가짜 rig, 실제 큐·좌석·운영 상태 변경 없음)
- 준비: 새 실행 파일을 임시 폴더에 빌드했다(`bin/` 아님).
  - 설정: 임시 `config.json`. 읽기 토큰만 쓰고 쓰기 토큰은 비웠다.
  - `rig_bin` = 호출을 기록만 하는 가짜 스크립트
  - `state.json`: #25(실제로 닫힘, 12-01 21:27:35Z)에 열린 dev row가 있는 것처럼 둔 임시 상태
- 1회차: `closures_notified=1`
  - 가짜 rig 호출: `queue create --id qitem-gh-dbehdrhs-lollolgameboard-ae7340592f-25-closed1796160455 --destination pm-lead@lollolfc --summary "GH #25 닫힘(completed) → push·정리"`
  - 본문: 제목, 닫은 사람 dbehdrhs, 닫힘 시각, 열린 row
  - `send dev-developer@lollolfc "[배정기] GH #25이 닫혔다(completed, 12-01 21:27Z). …"`
- 2회차: 알림 없음(같은 닫힘)
- `status` NOTE: `closed:completed (notified 12-01 22:23Z)`
- 로그: `issue_closed`, `closed_seat_notified`, `closed_notified`
- 결과 파일은 dev 임시 폴더에 두었다(저장소 밖).

### 배포 (외부 조정자)
- 실행 중인 배정기, 설정, 상태 파일은 dev가 바꾸지 않았다. 저장소 커밋만 했다.
- 함께 배포할 것
  - Codex 커밋 `c0c9450`(pm 도구 ux 지원)
  - config의 `agent:ux` 매핑
- 상태 파일은 새 필드만 늘었다(`omitempty`). 옛 상태 파일을 그대로 읽는다.


### #35 reviewer 결함 수정 (12-02, reviewer 인계 7327907347)
- **막는 결함**: 배포 첫 폴링에서 이미 닫힌 이슈 17개가 '새 닫힘'으로 PM row 17개가 될 뻔했다.
  - 수정(reviewer 제안 (가)): 항목마다 `closure_watch_since`(#35 빌드가 처음 본 시각)를 둔다. 그보다 앞선 `closed_at`은 기준선으로만 기록하고(`notified_closed_at`, 로그 `closed_baseline`) 알리지 않는다.
- **참고 1 반영**: PM row create 결과가 Unknown이거나 `qitem_id_reuse`면 `show`로 확인한다. 있으면 알린 것으로 본다(배정 경로와 같은 방식).
- 참고 2(READY 없이 다시 열린 이슈는 다음 닫힘까지 `closed:`로 보임)는 바꾸지 않았다. 다시 닫힐 때는 `closed_at`이 달라 새 닫힘으로 잡힌다.
- 새 시험
  - `TestOldClosureBeforeDeployIsBaselineNotNotice`: #35 이전 빌드로 배정·닫힘·2회 폴링 → #35 첫 폴링에 알림 0, 기준선 기록. 이어서 다시 열고 닫으면 알림 1
  - `TestPMCreateUnknownButCommittedIsConfirmedByShow`: 들어갔지만 응답을 잃은 create → `show`로 확인, row 1, 좌석 줄 1
  - 시험 시각은 실행 시각 기준으로 바꿨다(벽시계와 무관).
- `gofmt -l` 없음, `go vet` 없음, `go test ./...` 8개 패키지 ok
- **운영 상태 사본 dry-run**(읽기 전용 복사, 원본 md5 `8af04911…` 그대로, 가짜 rig)
  - 사본: 20항목, row 있는 19
  - 2회 폴링: `closures_notified` 없음
  - 가짜 rig 호출은 `queue show` 4건뿐이다(create·send 0).
  - 기준선: #2·3·6·7·10·11·12·13·14·16·17·19·21·22·24·25·27, 17개(reviewer 목록과 같음)
