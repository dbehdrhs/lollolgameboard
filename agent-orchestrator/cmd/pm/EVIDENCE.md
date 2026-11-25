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
