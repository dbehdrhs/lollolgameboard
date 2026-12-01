# agent-orchestrator

GitHub에 열려 있는 **READY** 이슈를 읽어, 설정된 담당 좌석에 OpenRig 큐 row로 **한 번만** 배정하고, 그 row의 진행·완료 상태를 추적하는 Go 프로그램이다.
- GitHub는 읽기만 한다. 이슈 생성·라벨·담당 지정·닫기는 PM이 한다(`docs/pm-workflow.md`).
- 기존 앱(app/, scripts/, analysis/)과 분리되어 있다. 표준 라이브러리만 쓴다.
- 명세: `SPEC.md`. rig 인터페이스 근거: `docs/rig-interface.md`. 검증 기록: `EVIDENCE.md`.

## 실행 파일
WSL에서 Go 없이 `./bin/orchestrator`, `./bin/pm`으로 바로 실행할 수 있다(linux/amd64). 소스를 고치면 다시 빌드해야 한다.
(`bin/`은 외부 조정자 소유다.)

## 빌드
```sh
cd agent-orchestrator
export GOTOOLCHAIN=local GOPROXY=off            # 다운로드 금지
C=$(mktemp -d)                                   # 캐시는 /tmp에 둔다. 프로젝트 안에 .gocache를 남기지 않는다
export GOCACHE=$C/build GOMODCACHE=$C/mod GOPATH=$C/path
GO=/tmp/lollolfc-go.p17Zsyk5/go/bin/go          # 이번 작업용 임시 컴파일러(설치 아님)
$GO test ./...
CGO_ENABLED=0 GOOS=linux GOARCH=amd64 $GO build -trimpath -o bin/orchestrator.new ./cmd/orchestrator
```
실행 중인 `bin/orchestrator`는 덮어쓰지 않는다. 새 파일은 `bin/orchestrator.new`로 만들고 아래 '재시작' 절차로 바꾼다.

## 설정
`config.example.json`을 `config.json`으로 복사해 고친다. 예제의 좌석 값은 이 프로젝트에서 확인된 실제 좌석을 기본값으로 넣었다: 담당 `dev-developer@lollolfc`, `product-reviewer@lollolfc`, 출처 `external-lollolfc-orchestrator`. **자리표시자는 `OWNER/REPO`(저장소)와 `gh-user-dev`, `gh-user-reviewer`(GitHub 로그인)뿐이다.** `ORCH_GITHUB_TOKEN`은 토큰 값이 아니라 환경변수 이름이다. 실제 저장소, 로그인, 토큰 제공 방식은 사용자가 정한다. 상대 경로(`state_dir`, `log_dir`)는 설정 파일 위치 기준이다.

| 키 | 뜻 |
|---|---|
| `repos` | 조회할 `owner/repo` 목록 |
| `token_env` | GitHub 토큰이 든 **환경변수 이름**. 값은 설정·상태·로그·큐 본문 어디에도 쓰지 않는다. 비우면 비인증 호출 |
| `write_token_env` | **라벨 쓰기용** 토큰의 환경변수 이름(예: `ORCH_GITHUB_WRITE_TOKEN`, 이 저장소만·Issues 읽기/쓰기). 비었거나 값이 없으면 라벨 동기화만 꺼지고(status 첫 줄에 표시) 배정·회차는 그대로 동작한다 |
| `in_progress_label` | 착수 라벨(기본 `progress`). READY·`needs-user`·역할·우선순위 라벨과 같을 수 없다 |
| `role_label_seats` | 역할 라벨 → 좌석. 예: `agent:dev→dev-developer@lollolfc`, `agent:reviewer→product-reviewer@lollolfc`, `agent:pm→pm-lead@lollolfc` |
| `assignee_seats` | GitHub 로그인 → 좌석(기존 규칙, 호환). `role_label_seats`와 **둘 중 하나 이상** 있어야 한다 |
| `priority_labels` | 라벨 → 큐 priority. 기본 `P0→critical, P1→urgent, P2→routine`, 없으면 routine |
| `source_session` | 모든 create의 `--source`. **항상 같은 값**이어야 같은 `--id` 재전송이 멱등이다 |
| `max_attempts`, `backoff_base`, `backoff_max` | 전송 재시도 상한과 지수 백오프 |
| `github_timeout`, `rig_timeout` | 호출마다의 타임아웃 |
| `work_timeout` | 배정 뒤 이 시간 안에 끝나지 않으면 `OVERDUE` 표시(새 row는 만들지 않음). 닫힌 row(canceled/denied/failed)는 overdue가 아니며 status에 `closed:<state> (not completed)`로 보인다 |

### 배정 규칙
1. **READY가 없으면 배정하지 않는다**(READY = 배정 승인).
2. `needs-user` 라벨이 있으면 READY여도 **보류**(`held`, 이유 `held:needs-user`). 매 회차 다시 보고, 라벨이 떨어지면 그 회차에 배정한다.
3. 역할 라벨이 **2개 이상** → `unrouted`.
4. 역할 라벨이 **정확히 1개** → 그 좌석. 이때 `assignee_seats`에 있는 담당자는 같은 좌석이어야 한다. 다르면 `unrouted`(`role/assignee conflict`). `assignee_seats`에 없는 담당자(사람 계정 등)는 좌석이 아니므로 무시한다.
5. 역할 라벨이 없으면 기존 담당자 규칙(엄격): 담당자 없음 · 매핑에 없는 담당자가 하나라도 있음 · 담당자들이 서로 다른 좌석 → `unrouted`.
6. 우선순위 라벨 2개 이상 → `unrouted`. 기본 좌석으로 보내는 일은 없다.
7. **이미 배정(dispatched)된 이슈는 현재 row가 끝나기 전에는 다시 배정하지 않는다.** 끝난 뒤의 다음 좌석은 아래 '사람이 바꾼 대로 다음 회차' 규칙으로 자동 배정된다.

### 회차: 개발 ↔ 리뷰 왕복 자동 배정 (#19)
(#24부터는 사건 조회가 켜져 있으면 아래 '사람이 바꾼 대로 다음 회차'가 이 절의 조건 3·4를 대신한다. 사건 조회가 없을 때(테스트용)만 이 절 그대로 동작한다.)
한 이슈의 인계 하나(= `bin/pm handoff`가 단 **v2 인계 댓글** `<!-- pm-handoff: v2 to=agent:<역할> key=… -->` 하나)가 새 회차 하나, 즉 새 큐 row 하나가 된다. 아래가 **모두** 맞는 폴링에서 한 번만 만든다. 댓글·라벨·row 종료가 어떤 순서로 도착하든 같다.
1. 이슈가 열려 있고 READY가 있으며 `needs-user`가 없다.
2. 현재 회차의 row가 `done`/`handed-off`다. 진행 중이면 기다린다. `canceled` 등으로 닫혔으면 자동 회차 없이 redispatch를 기다린다.
3. 아직 소비하지 않은 v2 인계 댓글이 있다(댓글 ID > 워터마크). 여러 개면 가장 최근 것만 쓴다.
4. 그 댓글의 `to=`가 지금 이슈의 역할 라벨 1개와 같다.

- 일반 댓글, 옛 표식(`to=` 없음), 과거 댓글 재조회로는 회차가 늘지 않는다. (#24부터는 역할·READY 부착과 needs-user 제거도 아래 규칙대로 회차를 만든다.) 같은 역할·같은 사유라도 댓글 ID가 다르면 새 회차다.
- 회차 row ID: `qitem-gh-{owner}-{repo}-{hash10}-{number}-h{댓글ID}`. 같은 인계는 언제나 같은 ID이므로, 응답 유실이나 재시작이 나도 같은 row로 복구된다(기존 show 확인·같은 ID 재전송).
- **소비는 댓글 ID로만 판정한다**(GitHub 댓글 ID는 늘어나기만 한다). 이 호스트 시계와 GitHub `created_at`을 비교하지 않으므로 시계가 어긋나도(WSL 절전 뒤 등) 중복·누락이 없다. 워터마크 `handoff_seen_id`는 다음 때 올라간다.
  - 자동 회차를 만들 때: 그 인계 댓글 ID.
  - 첫 배정·redispatch 회차를 준비할 때, 그리고 **`redispatch` 명령 자체**: 그 순간의 최신 v2 인계 댓글 ID. 그래서 자동과 수동이 같은 인계로 row를 두 번 만들지 않는다. redispatch 때 GitHub을 못 읽으면 다음 폴링이 회차를 준비하기 전에 기록한다(출력에 표시). 첫 배정 때 댓글을 못 읽으면 그 폴링에는 배정하지 않고 다음 폴링에 다시 한다(status `댓글 조회 실패(인계 기준점)`).
  - 자동 회차 row가 열려 있으면 redispatch는 거절된다.
- **도입 기준선:** 회차 기록이 없는 옛 state의 이슈는 처음 실행할 때 그때까지의 인계를 모두 소비한 것으로 둔다(#17 같은 이미 처리한 인계를 다시 실행하지 않는다). 시각 기준으로 기록한 이전 버전(#19 1차)의 state는 첫 댓글 조회 때 **한 번만** 그 시각 기준점을 댓글 ID 워터마크로 바꾼다(`handoff_marked`). 시각을 비교하는 곳은 이 전환뿐이다. 도입 전에 달렸지만 배정되지 않은 인계는 status에 `도입 전 인계 댓글 N는 기준선으로 소비됨 — 필요하면 redispatch`로 보인다.
- 댓글은 회차를 준비할 때와, 현재 회차 row가 끝났고 READY인 이슈에서만 조회한다(시간 창 없이 전체, 페이지 넘김). 같은 API origin 밖의 링크는 따라가지 않는다.
- 회차 번호는 마지막 회차 번호 다음으로 이어진다(옛 기록이 3이면 다음은 4).
- **회차 row가 failed가 되면**(rig 거절·재시도 상한) 다른 row처럼 `retry N`으로 같은 ID를 다시 보낸다. 자동으로 다시 보내지 않는다.

### 사람이 바꾼 대로 다음 회차 (#24 v4.1)
사용자 지시: "나는 라벨과 댓글 변경으로 담당을 배정하던지, 작업을 종료할지 결정한다. 내가 변경한 대로 담당 배정이 정확하게 이루어져야 함."
아래가 **모두** 맞으면 **지금 붙은 역할 라벨의 좌석**으로 새 회차 1개를 만든다. 같은 좌석이어도 된다.
1. 현재 회차 row가 끝났다(`done`/`handed-off`/`canceled`/`denied`/`failed`). 열려 있으면 기다렸다가 끝난 뒤의 폴링에서 판단한다.
2. 이슈가 열려 있고, 역할 라벨 1개 + READY가 있고, `needs-user`가 없다. 회차를 만들기 직전에 이슈를 다시 읽어(GET) 그 라벨로 판단한다.
3. 지난 회차를 만든 뒤(GitHub 시각 `signal_cut` 뒤) **트리거**가 하나라도 있다. 트리거는 이것뿐이다.
   - 라벨 사건 `labeled agent:*`(설정된 역할 라벨), `labeled READY`, `unlabeled needs-user`
   - `pm handoff`의 v2 인계 댓글

**트리거가 아닌 것:** 댓글(표식 유무와 상관없이), 그 밖의 라벨 사건(`P1` 같은 우선순위, `progress`, READY 제거, 역할 라벨 제거). 그래서 좌석이 스스로 단 댓글이나 라벨 정리로 같은 좌석이 반복 배정되지 않는다.

- 사용자가 쓰는 방법: 역할 라벨을 바꾼다 / `needs-user`를 뗀다(답이 있든 없든) / 같은 좌석으로 다시 맡기려면 역할 라벨을 뗐다 다시 붙이거나 READY를 다시 붙인다.
- **역할 라벨 부착이 없는 묶음**(READY만 다시 붙임, 또는 `needs-user`만 뗌)은 한 폴링 더 기다려 확정한다. 역할을 이어서 바꾸는 중일 수 있기 때문이다. 그동안 status는 `대기: READY만 다시 붙음 — 다음 폴링에 확정` 또는 `대기: needs-user 해제만 — 다음 폴링에 확정`이다. 역할 라벨을 붙이면 바로 배정한다(#22: 해제 → `agent:pm` → 댓글은 첫 폴링에 1개). 역할을 그대로 두고 `needs-user`만 떼면(#21) 최대 한 폴링(5분) 늦게 배정된다.
- 가장 최근에 붙은 역할 라벨이 지금 라벨과 다르면(사건이 라벨보다 먼저 보이는 등) 이번 폴링은 보류한다(`대기: 라벨 변경 반영 대기`).
- v2 인계 댓글의 `to=`가 지금 역할과 같으면 회차 ID는 `-h{댓글ID}`다. 다르면, 그 댓글 뒤에 트리거 라벨 사건이 있을 때만 지금 라벨을 따르고, 아니면 기다린다(#19와 같음, `대기: 인계 대상≠역할 라벨`). 그 밖에는 가장 최근 트리거 사건 `-e{사건ID}`다.
- **멈추려면 READY를 떼거나 이슈를 닫는다.** 큐에서 row를 취소해도 READY가 있고 그 뒤 트리거가 있으면 다시 배정될 수 있다.
- **닫힘 알림(#35)**: 이미 row가 있었던 이슈가 GitHub에서 닫히면, 매 폴링의 닫힌 이슈 목록 한 번(`state=closed&sort=updated&since=…`, 저장소마다 1회)으로 알아챈다.
  - PM 좌석(`role_label_seats`의 `agent:pm`)에 row를 **닫힘마다 한 번만** 만든다.
    - 요약: `GH #N 닫힘(completed|not_planned) → push·정리`
    - 본문: 제목, 닫은 사람·시각, 이유, 마지막 역할 라벨, 열린 row
    - row id는 이슈와 `closed_at`에서 나온다. 그래서 같은 닫힘이 두 번 알려지지 않는다.
  - 그 이슈의 row가 아직 열려 있으면 담당 좌석에 `rig send`로 한 줄 알린다. row는 취소하지 않는다.
  - 다시 열었다가 다시 닫으면 새 닫힘으로 다시 한 번 알린다. 다시 열린 사실만으로 회차를 만들지는 않는다(v4.1 규칙 그대로).
  - 닫힌 이슈에는 READY나 역할 라벨이 남아 있어도 회차를 만들지 않는다.
  - `status`의 NOTE에 `closed:<이유> (notified <시각>)`가 보인다. 로그 이벤트는 `issue_closed`, `closed_notified`, `closed_seat_notified`, `issue_reopened`, `closed_list_failed`다.
  - **배포 안전장치**: 항목마다 #35 빌드가 처음 본 시각(`closure_watch_since`)을 둔다. 그보다 앞선 닫힘은 기준선으로만 기록하고 알리지 않는다(`closed_baseline`). 그래서 배포 첫 폴링에 이미 닫힌 옛 이슈가 한꺼번에 알려지지 않는다.
  - PM row create가 시간 초과이거나 같은 id 재사용으로 거절되면 `show`로 확인한다. 이미 있으면 알린 것으로 본다.
  - GitHub은 읽기만 한다.
- **쓰기 토큰(`write_token_env`)을 켜 두기를 권한다.** 좌석이 착수하면 READY가 progress로 바뀌어, 끝난 이슈가 READY 목록에서 빠진다.
- 예: #22처럼 `needs-user` 해제 → `agent:pm` → 2초 뒤 댓글 → PM 회차 1개. dev 끝 → `agent:reviewer`+READY → reviewer 회차.

### 에이전트 댓글 표식 (#24)
v4부터 댓글은 회차를 만들지 않는다. 표식은 사람과 에이전트 댓글을 구분해 기록할 때 쓴다(로그인으로 가리지 않는다. PM과 사용자가 같은 계정을 쓴다).
- 본문에 `<!-- pm-handoff` 또는 `<!-- agent-comment -->`가 있거나, 첫 줄(앞 공백·대소문자 무시)이 `**[`, `**dev`, `**reviewer`, `**pm`, `[dev]`, `[reviewer]`, `**인계**`로 시작하면 에이전트 댓글이다. `bin/pm`(#24 이후 빌드)은 모든 댓글에 `<!-- agent-comment -->`를 붙인다.

### 중복 방지와 기준선 (#24)
- 회차를 만들면 그때 보이는 **모든 댓글과 사건을 함께 소비**한다(댓글 워터마크 `handoff_seen_id`, 사건 워터마크 `event_seen_id`). `signal_cut` = 그때 본 가장 최근 GitHub 시각(트리거 시각 이상).
- 만든 회차와 같은 결정인 트리거(`labeled READY`, `unlabeled needs-user`, 같은 좌석의 역할 라벨)는 `signal_cut + 60초`(묶음 유예)까지 소비한다. 늦게 보여도 같다. 그래서 `pm handoff`(댓글 → 라벨)나 사람의 연속 편집은 폴링이 사이에 끼어도 1개다.
- **다른 좌석의 역할 라벨 부착은 유예로 소비하지 않는다.** 항상 새 결정이다. v2 인계 댓글에도 유예가 없다.
- 사건 ID와 댓글 ID는 **서로 다른 번호 공간**이다. 서로 크기를 비교하지 않고, 둘 사이 순서는 GitHub `created_at`으로만 정한다. 이 호스트 시계는 쓰지 않는다.
- 같은 신호는 언제나 같은 ID라 재시작·응답 유실 뒤에도 같은 row로 복구된다.
- 댓글·사건 목록의 **한 페이지라도**, 또는 이슈 재조회가 실패하면 그 폴링에서는 회차를 만들지 않는다. 다음 폴링에서 다시 판단한다. 같은 API origin 밖의 링크는 따라가지 않는다.
- `redispatch` 명령과 첫 배정·redispatch 회차 준비도 그때까지의 댓글·사건을 소비한다. 첫 배정 때 사건 조회만 실패하면 배정은 그대로 하고, 다음 기준선은 그 폴링의 이슈 `updated_at`(GitHub 시각)까지만 소비한다.
- **도입 기준선:** #24 이전 state의 이슈는 첫 폴링에서 그때까지의 사건·댓글을 소비한다(`event_marked`, `answer_floor`, 로그 `event_baseline`). 그때 보류 중이면 `answer_floor`는 그 needs-user 부착 시각이다. 소비 전의 v2 인계 댓글(#19)은 그대로 유효하다. #24 1차(fb38f63d) state에서 바꾸면 `answer_floor` 뒤의 트리거가 반영된다(예: #22 09:39Z 변경 → PM 회차 1개).

### 착수 라벨 READY → progress
- 회차 row가 큐에서 기다리는(pending) 동안에는 `READY`를 그대로 둔다.
- 담당 좌석이 claim해 row가 `in-progress`가 되면, orchestrator가 `progress`을 붙이고 `READY`를 뗀다. 역할 라벨은 그대로 둔다. 회차마다 한 번만 하고, 기록은 state에 남는다. 붙이기 → 떼기 순서로 하며, 떼기에 실패하면 다음 폴링에서 다시 한다. `progress` 라벨이 저장소에 없으면 만든다.
- READY 목록에서 빠져도 저장된 qitem ID로 row 상태를 계속 추적한다.
- 다른 담당자로 넘길 때는 `bin/pm handoff`가 역할 라벨을 바꾸고 `progress`을 `READY`로 되돌린다(pm-workflow 7-1절). 그러면 다음 회차가 위 규칙대로 만들어진다.
- 지난 회차의 늦은 상태가 새 회차의 READY를 덮어쓰지 않도록, **현재 회차** row가 **지금** in-progress이고, 이슈가 READY이며, 역할이 그 회차 좌석과 같을 때만 바꾼다. 아니면 `skipped:<이유>`로 기록하고 손대지 않는다(예: `pm start`로 이미 `progress`인 경우).
- 쓰기에는 `write_token_env`의 토큰만 쓴다. 읽기 토큰(`token_env`)은 쓰기에 쓰지 않는다.

**라벨 이름 비교**(READY·역할·needs-user·우선순위 모두 같은 규칙): 앞뒤 공백은 무시하고 대소문자는 구분하지 않는다(GitHub 라벨 이름은 저장소 안에서 대소문자 무관하게 유일). 가운데 글자는 정확히 같아야 한다. `AGENT:DEV`, ` agent:dev `는 `agent:dev`와 같고 `agent: dev`, `agent-dev`는 다르다. 설정에서 대소문자·공백만 다른 역할 라벨 2개, READY·`needs-user`·우선순위 라벨과 겹치는 역할 라벨은 거부한다.

## 실행
**외부(비좌석) WSL 셸**에서 실행한다. 관리 좌석 셸(`OPENRIG_SESSION_NAME` 있음)에서 그 좌석이 `source_session`과 다르면, 출처가 바뀌어 중복 방지가 깨지므로 배정을 거절한다(exit 4). 좌석 신원을 숨기거나 바꾸지 않는다.
```sh
export ORCH_GITHUB_TOKEN=...          # 사용자가 정한 방식으로. 파일에 쓰지 않는다
export ORCH_GITHUB_WRITE_TOKEN=...    # 선택: READY→progress 라벨 동기화. 없으면 동기화만 꺼진다
bin/orchestrator -config config.json run --once --dry-run   # 미리 보기: 큐·상태 변경 없음
bin/orchestrator -config config.json run --once             # 한 번 배정(기본)
bin/orchestrator -config config.json status                 # 이슈별 상태 표
bin/orchestrator -config config.json status --issue 12 --json
bin/orchestrator -config config.json logs --issue 12 --since 24h --level warn
bin/orchestrator -config config.json retry 12               # failed → 같은 ID로 재시도
bin/orchestrator -config config.json redispatch 12          # 끝났거나 닫힌 row 뒤 새 row(-r1)
bin/orchestrator -config config.json run --interval 5m      # 주기 실행: 사용자가 켜기로 한 뒤에만
```
이슈 지정: `12`, `#12`(저장소가 여럿이면 모호할 때 오류), `owner/repo#12`.

종료 코드: 0 정상 · 1 오류 · 2 사용법 · 3 다른 orchestrator가 잠금 보유(이번 회차 건너뜀) · 4 상태 파일 손상 또는 좌석 신원 불일치(중단).

## 상태 흐름
```
(새 이슈) ─needs-user→ held ──(라벨 제거)──→ 다음 회차에 다시 route
         ─route 실패→ unrouted ──(PM이 담당·라벨 수정)──┐
     └─route 성공→ pending(payload 저장) → dispatching(저장 후 전송) → dispatched → 큐 상태 추적(pending/in-progress/.../done)
                                              │ 응답 유실·타임아웃 → show로 확인 → 같은 ID로 재전송
                                              └ 상한 초과·영구 거절 → failed ──retry──→ dispatching(같은 ID)
dispatched(완료·닫힘 확인) ──redispatch──→ pending(generation+1, ID -r{n})
dispatched(row done/handed-off) + 새 v2 인계 댓글(to=현재 역할) ──자동──→ pending(generation+1, ID -h{댓글ID}) → … (회차 +1)
dispatched(row 끝남) + 지난 회차 뒤 트리거(역할·READY 부착, needs-user 제거) + 역할 1개·READY ──자동──→ pending(generation+1, ID -e{사건ID}, 지금 역할 좌석, 같은 좌석 가능)
```
- `status` 열: `ROUND`(회차 번호 이전좌석→다음좌석), `STARTED`(실제 착수 여부, `+label`은 progress 전환 완료), `NOTE`의 `대기: …`(이전 회차 진행 중 / needs-user 보류 / 인계 신호 없음(지난 회차 뒤 트리거 없음) / 인계 대상≠역할 라벨 / 라벨 변경 반영 대기 / READY만 다시 붙음 / needs-user 해제만 / 댓글·사건 조회 실패 / 이슈 조회 실패 / 라우팅 불가(역할 라벨 1개 + READY 필요)). 전체 회차 목록은 `status --issue N --json`의 `rounds`에 있다.
- 로그 이벤트: `round_baseline`, `event_baseline`, `handoff_watermark`, `round_wait`, `round_created`(회차·via(handoff/label)·댓글 ID 또는 사건 ID·이전/다음 좌석·qitem), `label_sync`, `label_sync_skipped`, `label_sync_failed`, `signals_failed`, `events_failed`.
- qitemId: `qitem-gh-{owner}-{repo}-{hash10}-{number}[-r{n}|-h{댓글ID}|-e{사건ID}]`. hash10은 `owner/repo`(소문자)의 SHA-256 앞 10자로, 저장소 이름 경계가 섞여도 충돌하지 않는다.
- 본문 편집, 댓글, 우선순위 라벨 변경만으로는 다시 배정하지 않는다. 트리거는 위 목록뿐이다.

## 중복 방지 요약
1. **큐 안정 ID**: 같은 이슈 = 같은 `--id`. rig는 같은 ID·같은 source/destination 재전송에 기존 row를 돌려준다(소스 근거, `docs/rig-interface.md`).
2. **flock**: `state/orchestrator.lock`에 `LOCK_EX|LOCK_NB`. 못 잡으면 건너뛴다. 시간으로 남의 잠금을 빼앗지 않는다. 프로세스가 죽으면 커널이 푼다.
3. **재시작·응답 유실**: 전송 전 `dispatching`과 payload를 원자적으로 저장. 다음 회차에 `rig queue show`로 먼저 확인한다. 새 create는 이슈가 **이번 조회에서 READY이고 같은 좌석으로 라우팅될 때만** 보낸다. 아니면 show만 하고 보류(이유가 status에 보임).
4. **redispatch 가드**: 기존 row가 완료(`done`/`handed-off`) 또는 닫힘(`canceled`/`denied`/`failed`)으로 확인될 때만 새 ID를 만든다. 열린 row(pending, in-progress, blocked, parked 등)면 거절한다. failed인데 row 존재가 불확실하면 `retry`(같은 ID)를 쓰라고 거절한다.

## 재시작(새 실행 파일로 바꾸기)
운영자(외부 조정자)가 **주기 실행 중인 그 셸에서** 한다. 토큰 환경변수가 그 셸에 있으므로 새 셸을 열지 않는다. 인증 값이나 `/proc/<pid>/environ`은 출력하지 않는다.
```sh
# 1) 실행 중인 화면에서 Ctrl+C (현재 회차를 마치고 잠금을 푼다)
mv bin/orchestrator.new bin/orchestrator
bin/orchestrator -config config.json run --interval 5m   # 2) 이전과 같은 명령
```
상태와 잠금은 파일에 남는다. 같은 이슈는 같은 `--id`로만 보내므로 재시작해도 중복 배정이 생기지 않는다. 다른 사람(dev, PM)은 실행 중인 프로세스를 죽이거나 그 환경을 읽지 않는다.

## 운영 메모
- 상태: `state/state.json`(임시 파일 + fsync + rename). 파싱할 수 없으면 덮어쓰지 않고 멈춘다. 복구는 사람이 파일을 보고 고치거나 옮긴다. 파일을 지워도 같은 ID로만 보내므로 row는 늘지 않는다(단 unrouted/failed 기록은 사라진다).
- 로그: `logs/orchestrator.jsonl`. 토큰 값, `Authorization`, `Bearer …`, `ghp_…`, `github_pat_…`는 `[REDACTED]`로 바뀐다.
- 자식 `rig` 프로세스에는 `token_env`, `write_token_env`, `GITHUB_TOKEN`, `GH_TOKEN`을 넘기지 않는다. 두 토큰 값 모두 로그에서 가린다.
- GitHub 페이지 링크·리다이렉트가 설정한 API origin을 벗어나면 따라가지 않는다(토큰 유출 방지).
- `/mnt/c`(drvfs)에서도 flock과 전체 테스트가 통과했다. 다만 drvfs는 파일 권한(0600)을 무시하므로, 다른 사용자와 공유하는 PC라면 `state_dir`/`log_dir`를 Linux 경로(예: `~/.local/state/agent-orchestrator`)에 둔다.
