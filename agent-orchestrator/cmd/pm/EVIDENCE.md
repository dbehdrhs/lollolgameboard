# cmd/pm 증거 (PM 작성, 2026-11-24)

## 무엇인가
PM용 GitHub 이슈 도구다. gh 설치 없이 표준 라이브러리만 쓴다.
- 명세로 이슈를 만들고, 담당자 1명·우선순위 1개·READY를 관리한다.
- 쓰기는 기본이 DRY-RUN이다. `--apply`를 줄 때만 실제로 쓴다.
- 토큰은 `GITHUB_PM_TOKEN`(PM 쓰기 전용)만 읽는다. 배정 프로그램의 읽기 토큰과 따로 둔다.
- 별도 Go 모듈이라 dev의 orchestrator 모듈과 독립으로 빌드하고 테스트한다. 이 폴더는 PM 소유이고 dev는 고치지 않는다.

## 실행한 것 (실제 출력)
컴파일러는 사용자가 승인한 임시 공식 Go `/tmp/lollolfc-go.p17Zsyk5/go/bin/go` → `go version go1.27.4 linux/amd64`
환경: `GOTOOLCHAIN=local GOPROXY=off`, 캐시는 `agent-orchestrator/.gocache/` 아래. 아무것도 내려받지 않았다(의존성 0).

| 명령 | 결과 |
|---|---|
| `gofmt -l .` | 출력 없음(형식 맞음) |
| `go vet ./...` | 출력 없음 |
| `go build -o /dev/null .` | 성공 |
| `go test -count=1 -v ./...` | 15개 모두 PASS (10:12Z, reviewer 권고 2건 반영 뒤) |
| `go test -count=1 -cover ./...` | coverage 86.1% |
| `go test -race ./...` | **실행 못 함**: `-race requires cgo; enable cgo by setting CGO_ENABLED=1`(C 컴파일러 없음). 이 도구는 동시 실행 코드가 없다. |

## 테스트가 확인하는 것 (가짜 GitHub `httptest`)
- DRY-RUN이면 쓰기 요청이 0개다. 계획은 출력한다.
- `--apply` create로 담당자, P 라벨, READY, 명세 표식이 붙는다.
- **같은 명세로 다시 create하면 거부한다**(응답 유실 뒤 재실행 대비). 표식이 3쪽에 있어도 페이지를 넘겨 찾는다.
- 페이지 넘김 링크가 다른 호스트를 가리키면 따라가지 않는다. 대신 **오류로 멈춘다**. 중복 확인이 끝까지 되지 않았으므로 이슈를 만들지 않는다(reviewer 권고, 10:12Z).
- priority는 **새 라벨을 먼저 붙이고 옛 라벨을 뗀다.** 그래서 이슈에 P 라벨이 하나도 없는 순간이 없다. 순서는 테스트로 확인한다(reviewer 권고).
- 완료 기준이 비었거나, 담당자·우선순위가 없으면 READY를 거부한다. READY를 두 번 실행해도 쓰기를 더 하지 않는다.
- priority는 다른 P 라벨을 떼고 하나만 남긴다. assign은 담당자를 한 명으로 바꾼다. 없는 라벨을 떼는 unready는 오류가 아니다.
- 오류 메시지와 모든 출력에 토큰이 없다(서버가 토큰을 되돌려 보내도 `[REDACTED]`로 바꾼다).
- `--apply`인데 PM 토큰이 없으면 사용 오류다. 다른 토큰 변수(GITHUB_TOKEN 등)는 읽지 않는다.

## 하지 않은 것
- 실제 GitHub API 호출, 토큰 사용, 이슈·라벨 변경
- git
- 설치

## 역할 라벨 반영 (2026-11-25 10:10Z, 사용자 승인)
- `create --agent dev|reviewer|pm`: 역할 라벨을 붙인다.
- `agent --issue N --set …`: 역할을 바꾼다. 새 라벨을 먼저 붙이고 옛 라벨을 뗀다.
- READY 규칙이 바뀌었다. 역할 라벨이 1개면 통과하고, 역할 라벨이 없으면 담당자가 정확히 1명이어야 한다. 역할 라벨이 2개 이상이면 거부한다.
- 다음 두 경우는 막지 않고 참고 메시지로 알린다: `needs-user` 라벨이 있을 때, 역할 라벨과 담당자가 함께 있을 때.
- `--assignee` 방식은 그대로 된다.
- 검사 결과: `gofmt -l` 출력 없음, `go vet` 통과, `go test` **20/20 PASS**, 커버리지 86.0%. 캐시는 프로젝트 밖(스크래치)에 두었다.
- 실제 이슈에 READY를 붙이지 않았고, 시험용 이슈도 만들지 않았다.
- `bin/pm`은 이 소스로 다시 빌드해야 한다(외부 조정자 담당).

- 10:12Z: 라벨 비교를 orchestrator와 맞췄다. 앞뒤 공백과 대소문자는 무시하고, 가운데 글자는 정확히 비교한다. `go test` **21/21 PASS**. 운영 중인 `bin/pm`(19:02)에는 이 변경이 없다. 다음 재빌드 때 들어간다.

## 인계 명령 `handoff` (2026-11-25 12:50Z, 사용자 지시)
- `handoff --issue N --to dev|reviewer|pm (--note|--note-file)` 순서:
  1. 표식(이슈, 대상 역할, 내용의 해시)이 있는 인계 댓글을 단다. 같은 표식이 이미 있으면 건너뛴다.
  2. 역할 라벨을 바꾼다(추가한 뒤 제거).
- 다음 배정은 orchestrator가 한다. 이전 row가 terminal인지 확인한 뒤 `redispatch`한다. 이것은 안내만 출력한다.
- 테스트(가짜 API)가 확인하는 것:
  - 댓글을 라벨보다 먼저 쓴다.
  - 다시 실행해도 쓰기가 0이다.
  - 댓글 응답이 사라지면 라벨을 바꾸지 않고 오류를 낸다. 다시 실행하면 댓글 1개, 라벨 교체 완료다.
  - 라벨 쓰기가 실패한 뒤 다시 실행하면 댓글 1개로 이어서 끝난다.
  - DRY-RUN이면 쓰기가 0이다.
  - 인자가 잘못되면 exit 2다.
  - 내용이 다르면 다른 인계로 보고 댓글이 2개가 된다.
- 검사 결과: `gofmt -l` 출력 없음, `go vet` 통과, `go test` **25/25 PASS**, 커버리지 85.5%.
- `bin/pm`을 다시 빌드했다. CGO_ENABLED=0, -trimpath, sha256 `922065d8b9339f76ef1ce823eb88dd23f089a66ac379a19149599d93eac0b158`.
- `./bin/pm --help`에 handoff가 나온다. 잘못된 `--to`는 exit 2다.
- 실제 GitHub는 바꾸지 않았다.

- 12:55Z reviewer 권고 3건을 반영했다.
  - (a) API 호스트 밖으로 가는 리다이렉트를 거부한다(CheckRedirect).
  - (b) 이미 끝난 인계를 다시 실행하면 "이미 끝났다"로 출력한다.
  - (c) 인계 내용 8000자 제한을 바이트가 아니라 글자 수로 센다.
  - `go test` 28/28 PASS. `bin/pm`을 다시 빌드했다(sha256 `7d16eff00d54e4156c752038ea0aaeb423ff2ecf9f12c014781835d73214334d`).

- 14:25Z(#19 대비): 인계 표식 v2를 도입했다 `<!-- pm-handoff: v2 to=agent:<역할> key=<16hex> -->`. orchestrator가 읽을 수 있는 형식이다.
  - **이슈의 마지막 인계 댓글이 같은 key일 때만** 재시도로 보고 다시 달지 않는다. 그래서 같은 역할·같은 사유라도 새 회차(중간에 다른 역할로 인계가 있었을 때)면 새 댓글을 단다.
  - `go test` 29/29 PASS. `bin/pm`을 다시 빌드했다(sha256 `4fc7b0a6806bf24e807615ebd6b9b7d62eaa79f21ac5557d825136e228cd0360`).
  - 옛 형식 표식(`pm-handoff: <16hex>`, #16·#17 등)은 to=가 없다.

- 14:35Z 팀 공통 지시(READY/진행중)를 반영했다.
  - `start --issue N`: READY를 진행중으로 바꾼다(추가한 뒤 제거).
  - `handoff`는 이제 진행중을 READY로 되돌린다.
  - `go test` 30/30 PASS. `bin/pm`을 다시 빌드했다(sha256 `1ce9b3e6349d90a158e96499f7d81055af066dd7310a50b3b77584eae287a3aa`).
