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
