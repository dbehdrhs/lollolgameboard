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
export GOCACHE=$PWD/.gocache/build GOMODCACHE=$PWD/.gocache/mod GOPATH=$PWD/.gocache/path
GO=/tmp/lollolfc-go.p17Zsyk5/go/bin/go          # 이번 작업용 임시 컴파일러(설치 아님)
$GO build -o bin/orchestrator ./cmd/orchestrator
$GO test ./...
```

## 설정
`config.example.json`을 `config.json`으로 복사해 고친다. 예제의 좌석 값은 이 프로젝트에서 확인된 실제 좌석을 기본값으로 넣었다: 담당 `dev-developer@lollolfc`, `product-reviewer@lollolfc`, 출처 `external-lollolfc-orchestrator`. **자리표시자는 `OWNER/REPO`(저장소)와 `gh-user-dev`, `gh-user-reviewer`(GitHub 로그인)뿐이다.** `ORCH_GITHUB_TOKEN`은 토큰 값이 아니라 환경변수 이름이다. 실제 저장소, 로그인, 토큰 제공 방식은 사용자가 정한다. 상대 경로(`state_dir`, `log_dir`)는 설정 파일 위치 기준이다.

| 키 | 뜻 |
|---|---|
| `repos` | 조회할 `owner/repo` 목록 |
| `token_env` | GitHub 토큰이 든 **환경변수 이름**. 값은 설정·상태·로그·큐 본문 어디에도 쓰지 않는다. 비우면 비인증 호출 |
| `assignee_seats` | GitHub 로그인 → 좌석. **담당자 → 좌석이 유일한 배정 규칙**이다 |
| `priority_labels` | 라벨 → 큐 priority. 기본 `P0→critical, P1→urgent, P2→routine`, 없으면 routine |
| `source_session` | 모든 create의 `--source`. **항상 같은 값**이어야 같은 `--id` 재전송이 멱등이다 |
| `max_attempts`, `backoff_base`, `backoff_max` | 전송 재시도 상한과 지수 백오프 |
| `github_timeout`, `rig_timeout` | 호출마다의 타임아웃 |
| `work_timeout` | 배정 뒤 이 시간 안에 끝나지 않으면 `OVERDUE` 표시(새 row는 만들지 않음). 닫힌 row(canceled/denied/failed)는 overdue가 아니며 status에 `closed:<state> (not completed)`로 보인다 |

배정하지 않는 경우(`unrouted`, 이유가 status에 남음): 담당자 없음 · 매핑에 없는 담당자가 하나라도 있음 · 담당자들이 서로 다른 좌석 · 우선순위 라벨 2개 이상. 기본 좌석으로 보내지 않는다.

## 실행
**외부(비좌석) WSL 셸**에서 실행한다. 관리 좌석 셸(`OPENRIG_SESSION_NAME` 있음)에서 그 좌석이 `source_session`과 다르면, 출처가 바뀌어 중복 방지가 깨지므로 배정을 거절한다(exit 4). 좌석 신원을 숨기거나 바꾸지 않는다.
```sh
export ORCH_GITHUB_TOKEN=...          # 사용자가 정한 방식으로. 파일에 쓰지 않는다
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
(새 이슈) ─route 실패→ unrouted ──(PM이 담당·라벨 수정)──┐
     └─route 성공→ pending(payload 저장) → dispatching(저장 후 전송) → dispatched → 큐 상태 추적(pending/in-progress/.../done)
                                              │ 응답 유실·타임아웃 → show로 확인 → 같은 ID로 재전송
                                              └ 상한 초과·영구 거절 → failed ──retry──→ dispatching(같은 ID)
dispatched(완료·닫힘 확인) ──redispatch──→ pending(generation+1, ID -r{n})
```
- qitemId: `qitem-gh-{owner}-{repo}-{hash10}-{number}[-r{n}]`. hash10은 `owner/repo`(소문자)의 SHA-256 앞 10자로, 저장소 이름 경계가 섞여도 충돌하지 않는다.
- 이슈 편집(`updated_at` 변경), READY 제거 후 재부착으로는 다시 배정하지 않는다.

## 중복 방지 요약
1. **큐 안정 ID**: 같은 이슈 = 같은 `--id`. rig는 같은 ID·같은 source/destination 재전송에 기존 row를 돌려준다(소스 근거, `docs/rig-interface.md`).
2. **flock**: `state/orchestrator.lock`에 `LOCK_EX|LOCK_NB`. 못 잡으면 건너뛴다. 시간으로 남의 잠금을 빼앗지 않는다. 프로세스가 죽으면 커널이 푼다.
3. **재시작·응답 유실**: 전송 전 `dispatching`과 payload를 원자적으로 저장. 다음 회차에 `rig queue show`로 먼저 확인한다. 새 create는 이슈가 **이번 조회에서 READY이고 같은 좌석으로 라우팅될 때만** 보낸다. 아니면 show만 하고 보류(이유가 status에 보임).
4. **redispatch 가드**: 기존 row가 완료(`done`/`handed-off`) 또는 닫힘(`canceled`/`denied`/`failed`)으로 확인될 때만 새 ID를 만든다. 열린 row(pending, in-progress, blocked, parked 등)면 거절한다. failed인데 row 존재가 불확실하면 `retry`(같은 ID)를 쓰라고 거절한다.

## 운영 메모
- 상태: `state/state.json`(임시 파일 + fsync + rename). 파싱할 수 없으면 덮어쓰지 않고 멈춘다. 복구는 사람이 파일을 보고 고치거나 옮긴다. 파일을 지워도 같은 ID로만 보내므로 row는 늘지 않는다(단 unrouted/failed 기록은 사라진다).
- 로그: `logs/orchestrator.jsonl`. 토큰 값, `Authorization`, `Bearer …`, `ghp_…`, `github_pat_…`는 `[REDACTED]`로 바뀐다.
- 자식 `rig` 프로세스에는 `token_env`, `GITHUB_TOKEN`, `GH_TOKEN`을 넘기지 않는다.
- GitHub 페이지 링크·리다이렉트가 설정한 API origin을 벗어나면 따라가지 않는다(토큰 유출 방지).
- `/mnt/c`(drvfs)에서도 flock과 전체 테스트가 통과했다. 다만 drvfs는 파일 권한(0600)을 무시하므로, 다른 사용자와 공유하는 PC라면 `state_dir`/`log_dir`를 Linux 경로(예: `~/.local/state/agent-orchestrator`)에 둔다.
