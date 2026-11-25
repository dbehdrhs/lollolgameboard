# agent-orchestrator 명세 (PM, 2026-11-24)

출처: 사용자 요청(qitem-20261124093015-66d89efc10bffbce, external-lollolfc-orchestrator)
목적: GitHub에 열려 있는 **READY** 이슈를 주기적으로 조회해, 설정에서 정한 담당 좌석에 OpenRig 큐 row로 **한 번만** 배정하는 Go 관리 프로그램.
위치: 기존 서비스(app/, scripts/, analysis/)와 분리된 `agent-orchestrator/` 안에서만 작업한다. 기존 앱과 다른 rig는 바꾸지 않는다.

## 환경 사실 (PM 확인, 2026-11-24)
- `go` 명령이 없다(WSL PATH, /usr/local/go, Windows Program Files 모두 없음). 설치는 금지다.
- 그래서 코드와 오프라인 테스트는 작성하지만, **`go build`와 `go test`는 이 PC에서 실행할 수 없다.** 이 사실은 결과 보고에 그대로 적는다. 실행했다고 주장하지 않는다.
- Go 설치 여부는 사용자가 결정한다.
- rig CLI 0.7.7. 실제 인터페이스(`rig queue create`의 옵션, `--json` 출력 모양, 오류 코드)는 dev가 `--help`와 읽기 전용 호출로 조사해 `docs/rig-interface.md`에 적는다. **조사하면서 row를 실제로 만들지 않는다.**

## 기능
1. **조회:** GitHub REST `GET /repos/{owner}/{repo}/issues?state=open&labels=READY`를 쓴다. 페이지를 넘기고, PR은 뺀다. 토큰은 환경변수 이름만 설정에 적는다(`token_env`). 토큰 값은 파일·로그·큐 본문 어디에도 쓰지 않는다.
2. **배정 규칙(설정):** (09:40Z 정정)
   - 주 규칙은 **assignee → 좌석**이다(예: GitHub 사용자 `x` → `dev-developer@lollolfc`). 담당자는 PM이 GitHub에서 지정한다. 프로그램은 GitHub를 읽기만 한다.
   - 담당자가 없거나, 매핑에 없거나, 매핑되는 좌석이 둘 이상이면 **배정하지 않는다.** 상태를 `unrouted`로 두고 이유를 남긴다. 기본 좌석으로 자동 배정하지 않는다(잘못된 좌석에 일이 가는 것을 막기 위해서다).
   - 우선순위 라벨(`P0`/`P1`/`P2`)을 큐 priority(critical/urgent/routine)로 바꾼다. 우선순위 라벨이 없으면 routine이고, 둘 이상이면 `unrouted`다.
3. **배정과 안정 ID:**
   - 멱등 키는 `gh:{owner}/{repo}#{number}`이다. **`updated_at`은 쓰지 않는다.** 이슈를 편집할 때마다 바뀌어서, 같은 이슈가 다시 배정되는 원인이 된다.
   - 이 키로 결정적인 qitemId를 만든다. 구현은 `qitem-gh-{owner}-{repo}-{hash10}-{N}[-r{n}]`이다(dev 11-24). owner/repo 경계에서 ID가 충돌할 수 있어 해시를 항상 넣는다. 이 ID를 `rig queue create --id <qitemId>`로 넘긴다.
     - rig 0.7.7 help: `--id`는 "unknown outcome 뒤 같은 create를 다시 보낼 때 쓰는 retry identity"다.
     - dev는 docs/rig-interface.md에 다음을 문서 근거로 적는다: 허용 형식, 같은 `--id`로 다시 보냈을 때의 응답과 종료 코드. 실제 row를 만들어서 시험하지 않는다. 문서로 알 수 없는 것은 '미확인'으로 남긴다.
   - 같은 이슈를 다시 배정하는 경우는 하나뿐이다. 운영자가 `retry` 또는 `redispatch <issue>`로 명시하는 경우이고, 이때 ID 뒤에 `-r{n}`을 붙인다. READY 라벨을 떼었다가 다시 붙여도 자동으로 다시 배정하지 않는다.
   - 본문에는 이슈 URL, 번호, 제목, 라벨, 본문 요약, 멱등 키를 넣는다.
   - 배정한 뒤에는 `rig queue show <qitemId> --json`으로 실행 상태와 완료 상태를 추적한다(pending, in-progress, done 등). 그 결과는 `status`에 보인다. GitHub 쪽은 바꾸지 않는다.
4. **영속 상태:** `state/` 아래 JSON 파일 하나에 이슈별 상태를 둔다. 상태는 `unrouted / pending → dispatching → dispatched → (queue 상태 추적) / failed`이다. 시도 횟수, 마지막 오류, qitemId, 시각을 함께 적는다. 쓸 때는 임시 파일에 쓴 뒤 rename한다(원자적 쓰기).
5. **중복 방지:** (09:40Z 정정)
   - **1차는 큐의 안정 ID다.** 같은 이슈는 언제나 같은 `--id`로 만든다. 잠금이 뚫리거나 상태 파일이 사라져도 row가 두 번 생기지 않는 것이 목표다. 이 보장이 rig 동작으로 확인되지 않으면 EVIDENCE.md에 '미확인'으로 적고, 아래 2차·3차에 기댄다.
   - **2차는 OS 잠금이다.** `syscall.Flock`(LOCK_EX|LOCK_NB)을 쓴다. 프로세스가 죽으면 잠금이 자동으로 풀린다. **시간 제한으로 남의 잠금을 회수하지 않는다.** 느리게 도는 프로세스의 잠금을 빼앗으면 두 프로세스가 동시에 돌기 때문이다. 잠금을 못 잡으면 이번 회차를 건너뛰고 로그를 남긴다.
   - **3차는 재시작과 응답 유실 처리다.** `dispatching` 상태로 남은 항목, 그리고 create가 시간 초과나 해석 실패로 끝난 항목은 먼저 `rig queue show <결정적 qitemId>`로 확인한다. 있으면 `dispatched`로 바꾼다. 없거나 확인할 수 없으면 **같은 `--id`로** 다시 보낸다.
6. **타임아웃·재시도:** 외부 호출(GitHub, rig)마다 타임아웃을 둔다. 재시도는 지수 백오프로 하고 상한(`max_attempts`)이 있다. 상한을 넘으면 `failed`로 두고 다시 시도하지 않는다. 운영자가 CLI로 재설정한다.
7. **CLI:**
   - `orchestrator run --once`: 한 번만 돈다. 기본은 이것이다.
   - `orchestrator run --interval 5m`: 주기 실행. 사용자가 켜기 전까지는 쓰지 않는다.
   - `orchestrator status`: 이슈별 상태 표를 보인다.
   - `orchestrator retry <issue>`: 실패한 이슈를 다시 시도한다(같은 ID).
   - `orchestrator redispatch <issue>`: 같은 이슈를 새 row로 다시 배정한다(`-r{n}`).
   - `orchestrator logs [--issue N] [--since 1h] [--level error]`: 로그를 걸러 보여 준다.
   - `--dry-run`: 조회와 판단만 하고 큐를 만들지 않는다.
8. **로그:** `logs/` 아래 JSON Lines 파일에 남긴다. 토큰과 Authorization 헤더는 지운다.

## 환경 갱신 (2026-11-24 09:33Z)
- 사용자가 공식 Linux Go를 임시로 내려받아 검증하는 것을 승인했다. 외부 세션이 공식 체크섬으로 검증까지 마쳤다(qitem-20261124093214-fc3ff2321258fc3e).
- 이 작업에만 쓰는 컴파일러: `/tmp/lollolfc-go.p17Zsyk5/go/bin/go` (go1.27.4 linux/amd64, PM이 `go version`으로 확인). 같은 폴더에 gofmt도 있다.
- 실행할 때 항상 `GOTOOLCHAIN=local GOPROXY=off`를 붙인다. 다운로드는 하지 않는다. GOPATH와 캐시는 `agent-orchestrator/.gocache` 아래에 둔다(`GOCACHE`, `GOMODCACHE`, `GOPATH`).
- 따라서 `go build`, `go vet`, `go test -race`(지원되면), `gofmt -l`을 실제로 돌리고 출력을 EVIDENCE.md에 남긴다. 위 '빌드·테스트 실행 불가' 문장은 이 갱신으로 대체한다.

## 구현 원칙
- 표준 라이브러리만 쓴다. 외부 모듈과 다운로드는 하지 않는다. `go.mod`에 의존성이 없다.
- GitHub와 rig는 인터페이스로 분리한다. 테스트는 `httptest` 가짜 GitHub와 가짜 rig 실행기로 한다.

## 테스트 (필수)
- 페이지 넘김과 PR 제외
- assignee→좌석. 담당자 없음, 매핑 없음, 다중 매핑, 우선순위 충돌은 모두 `unrouted`가 되고 배정하지 않는다.
- 우선순위 변환
- 이슈를 편집해 `updated_at`이 바뀌어도 다시 배정하지 않는다.
- 결정적 qitemId가 허용 문자이고 길이가 제한 안이다.
- 같은 이슈를 두 번 돌려도 row는 1개
- 동시 프로세스 2개가 돌면 하나만 배정한다(flock). 오래 걸리는 프로세스의 잠금을 빼앗지 않는다.
- 상태 파일을 지운 뒤 다시 돌려도 같은 `--id`로만 보낸다(가짜 rig가 중복 ID를 거부하거나 같은 row를 돌려줌).
- create 응답이 유실된 뒤 재시작해도 row는 1개
- 타임아웃 후 재시도하고, 상한을 넘으면 failed
- 상태 파일이 깨졌을 때 안전하게 멈춤(덮어쓰지 않음)
- 로그와 상태 파일에 토큰이 없음

## 산출물
- `agent-orchestrator/`: 코드, 테스트, `config.example.json`, `README.md`(실행 안내), `docs/rig-interface.md`, `EVIDENCE.md`(무엇을 실행했고 무엇을 못 했는지)

## 실행 파일 (09:52Z 추가)
- 이 PC에는 Go가 영구 설치되어 있지 않다. 그래서 외부 조정자가 최종 코드로 WSL linux/amd64용 `bin/orchestrator`와 `bin/pm`을 빌드해 둔다(`bin/`은 외부 조정자 소유).
- README에는 다음 한 줄을 넣는다: "WSL에서 Go 없이 `./bin/orchestrator`, `./bin/pm`으로 바로 실행할 수 있다(linux/amd64). 소스를 고치면 다시 빌드해야 한다."
- `config.example.json`과 문서에 나오는 저장소, 계정, 좌석 매핑은 모두 **자리표시자**로 둔다. 예: `OWNER/REPO`, `gh-user-dev`. 자리표시자라는 것을 문서에 적는다. 실제 값은 넣지 않는다.

## 금지
- 실제 GitHub 계정이나 저장소를 바꾸지 않는다(이슈 생성·라벨 변경 포함). 실제 GitHub API를 호출하지 않는다. 토큰을 쓰지 않는다.
- 설치와 다운로드를 하지 않는다. git 명령을 쓰지 않는다.
- 실제 rig 큐에 row를 만들지 않는다(조사는 `--help`와 읽기 전용 명령만).
- 주기 실행을 켜지 않는다.
- 기존 앱, `scripts/`, 다른 rig, kernel을 바꾸지 않는다.

## PM 결정 (11-24 09:58Z, dev 질문)
1. 담당자가 여러 명이면 그중 하나만 매핑되어 있어도 **unrouted를 유지한다**(엄격). READY 규칙(`cmd/pm`)이 담당자를 정확히 1명으로 요구하므로 흐름과 맞다.
2. drvfs(/mnt/c)는 0600 권한을 무시한다. 상태 파일과 로그에는 토큰이 없고(저장하지 않고, 로그에서는 지운다) 이 PC는 1인용이라 **기본 state_dir는 프로젝트 안에 그대로 둔다.** 공유 PC로 쓸 때는 README 안내대로 Linux 경로(예: ~/.local/state/agent-orchestrator)를 쓴다.

## 역할 라벨 라우팅 (사용자 승인, 2026-11-25, qitem-20261125100014-30815cbc6866cd56)
- **READY는 그대로 '배정 승인'이다.** READY가 없으면 배정하지 않는다.
- 역할 라벨로 좌석을 정한다(설정 `role_label_seats`).
  - `agent:dev` → `dev-developer@lollolfc`
  - `agent:reviewer` → `product-reviewer@lollolfc`
  - `agent:pm` → `pm-lead@lollolfc`
- 기존 assignee → 좌석 매핑도 계속 쓴다(호환).
  - 역할 라벨과 assignee가 모두 있고 가리키는 좌석이 같으면 배정한다.
  - **둘이 다른 좌석을 가리키면 `unrouted`(보류)다.**
  - 역할 라벨이 2개 이상이어도 `unrouted`다.
- 이슈에 `needs-user` 라벨이 있으면 READY여도 보류한다(`held:needs-user`). 이 라벨이 떨어지면 다음 회차에 배정한다.
- 기존 이슈에는 라벨을 붙이지 않는다. 운영자는 저장소 라벨을 만들고 검증하는 것까지만 한다. READY 저장소 라벨은 이미 만들었다(11-25 10:00Z).
- **운영 중:** orchestrator가 이미 돌고 있다. PID 401655(11-25 18:50 KST 시작), `./bin/orchestrator -config config.json run --interval 5m`, 저장소 dbehdrhs/lollolgameboard, 부모 bash 399004에 토큰 환경변수가 있다.
  - 재시작할 때 그 셸의 인증 환경을 보존한다.
  - **재시작은 외부 조정자가 맡는다**(qitem-20261125100043). 인증 정보나 /proc environ은 아무도 출력하지 않는다.
  - 새 실행 파일은 `bin/orchestrator.new`로 빌드한다. 운영자(외부 조정자)가 같은 셸에서 Ctrl+C로 멈춘 뒤 `mv bin/orchestrator.new bin/orchestrator`를 하고 같은 명령으로 다시 시작한다.
  - 운영 `config.json`에 `role_label_seats`를 넣는 일은 새 바이너리로 재시작할 때 함께 한다. 지금 돌고 있는 옛 바이너리는 이 필드를 모르기 때문이다. 외부 조정자가 맡는다.
  - 상태와 잠금은 파일에 남으므로 재시작해도 중복 배정이 생기지 않는다. dev와 PM은 실행 중인 프로세스를 죽이거나 그 환경을 읽지 않는다.

## PM 결정 (11-25 10:10Z, dev 질문 3건 수용)
1. **라벨 비교:** 앞뒤 공백과 대소문자는 무시하고, 가운데 글자는 정확히 같아야 한다. `AGENT:DEV`는 `agent:dev`와 같고, `agent: dev`는 다르다. READY·우선순위·needs-user에도 같은 규칙을 쓴다. cmd/pm도 같은 규칙으로 맞췄다.
2. **역할 라벨이 있으면, assignee_seats에 없는 사람 담당자는 무시한다.** 매핑된 담당자가 다른 좌석을 가리킬 때만 충돌로 본다. 역할 라벨이 없으면 기존 엄격 규칙(PM 결정 1)을 따른다.
3. `needs-user` 보류(held)는 역할 충돌보다 먼저 판정한다.

## 사용자 결정 필요 (기록, 새로 묻지 않음)
1. Go 설치 여부. 설치하지 않으면 빌드와 테스트를 실행했다는 증거를 만들 수 없다.
2. 대상 GitHub 저장소와 토큰 제공 방식
3. 실제로 주기 실행을 켤지와 그 간격
