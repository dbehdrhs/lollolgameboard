# PM 이슈 흐름: 작성 → 담당·우선순위 → READY → 배정 → 추적

대상: PM(pm-lead@lollolfc)과 이 흐름을 따라 하는 사람.
전제:
- 아래 `gh` 명령은 **예시**다. 이 문서를 쓰면서 실행하지 않았다. 대상 저장소, 토큰, gh 로그인은 사용자가 정한다(SPEC '사용자 결정 필요').
- 웹 UI로 해도 같다.
- `OWNER/REPO`, 이슈 번호 `N`, GitHub 사용자 이름은 자리표시자다.

## 0. 한 번만 준비 (라벨)
| 라벨 | 뜻 |
|---|---|
| `READY` | 명세와 완료 기준이 갖춰져 배정해도 된다. orchestrator는 이 라벨만 본다. |
| `P0` / `P1` / `P2` | 우선순위. 큐 critical / urgent / routine. 하나만 붙인다. |

```sh
gh label create READY --repo OWNER/REPO --description "명세·완료 기준 완비, 배정 가능"
gh label create P0 --repo OWNER/REPO; gh label create P1 --repo OWNER/REPO; gh label create P2 --repo OWNER/REPO
```
확인: `gh label list --repo OWNER/REPO`

## 1. 이슈 작성 (명세와 완료 기준)
본문 틀이다. 여기까지 쓰고 READY는 아직 붙이지 않는다.
```markdown
## 목적
사용자가 얻는 것 한 줄. 사용자 원문이 있으면 인용.
## 범위 / 범위 밖
## 완료 기준 (검증 가능하게)
- 숫자나 명령으로 확인할 수 있는 항목. 예: "node --test 통과", "1Q 237초 폭 일치 ≥ 90%(reviewer)"
## 제약
- 금지 사항(보호 구간, 외부 전송, 설치 등)
## 참고
- 관련 문서·row·이슈
```
```sh
gh issue create --repo OWNER/REPO --title "작전판: …" --body-file issue.md
```
확인: `gh issue view N --repo OWNER/REPO`

## 2. 담당과 우선순위 지정
- 담당자(assignee)가 좌석을 정한다. 매핑은 orchestrator 설정의 `assignee_seats`에 있다(예: `gh-user-dev` → `dev-developer@lollolfc`).
- 담당자는 **한 명만** 지정한다. 담당자가 없거나, 매핑에 없거나, 여러 좌석으로 갈리면 `unrouted`가 되고 배정되지 않는다.
```sh
gh issue edit N --repo OWNER/REPO --add-assignee gh-user-dev --add-label P1
```
확인: `gh issue view N --repo OWNER/REPO --json assignees,labels`

## 3. READY 전환
완료 기준을 다시 읽고, 검증할 수 있을 때만 붙인다.
```sh
gh issue edit N --repo OWNER/REPO --add-label READY
```
- READY는 "배정해도 된다"는 PM의 결정이다. 붙인 뒤 이슈 본문을 고쳐도 **다시 배정되지 않는다**(멱등 키는 `repo#번호`).
- 명세가 크게 바뀌어 새로 배정해야 하면 `orchestrator redispatch N`을 쓴다.

## 4. 배정 확인
```sh
orchestrator run --once --dry-run   # 무엇을 누구에게 보낼지 미리 보기(큐 변경 없음)
orchestrator run --once             # 실제 배정(사용자가 켜기로 한 뒤에만)
orchestrator status                 # 이슈별 상태: unrouted / dispatched / failed, qitemId
```
- `unrouted`가 나오면 이유를 보고 2단계로 돌아간다.
- 배정된 row는 `qitem-gh-{owner}-{repo}-{hash10}-{N}` 형태의 고정 ID다(owner/repo 경계 충돌을 막으려고 해시 10자를 항상 넣는다). 정확한 ID는 `orchestrator status --issue N`에서 본다.

## 5. 실행과 완료 추적
```sh
orchestrator status --issue N                 # qitemId 확인
rig queue show <그 qitemId> --json            # pending / in-progress / done, 담당 좌석
orchestrator status --issue N                 # 같은 정보를 이슈 기준으로
orchestrator logs --issue N --since 24h       # 배정·재시도·오류 기록
```
- 좌석이 끝내면 row가 handoff 또는 done이 된다. 완료 기준을 만족하는지 판정하는 것은 PM과 reviewer이고, 이슈를 닫는 것도 PM이 한다. orchestrator는 GitHub를 바꾸지 않는다.
```sh
gh issue close N --repo OWNER/REPO --comment "완료: <근거 문서·숫자>"
```

## 6. 실패와 재시도
| 상황 | 할 일 |
|---|---|
| `failed`(재시도 상한 넘음) | `orchestrator logs --issue N`으로 원인을 고친 뒤 `orchestrator retry N`(같은 ID) |
| 잘못된 좌석으로 갔다 | 큐에서 그 row를 정리하고, 담당자를 고친 뒤 `orchestrator redispatch N` |
| 다른 orchestrator가 돌고 있다 | 잠금 때문에 이번 회차는 건너뛴다. 기다린다. |

## 부록: gh 없이 쓰는 PM 도구 (`cmd/pm`)
gh가 없는 이 PC에서는 같은 흐름을 `cmd/pm`으로 한다. **WSL에서는 Go 없이 빌드된 `./bin/pm`(그리고 `./bin/orchestrator`)을 바로 실행할 수 있다**(linux/amd64, 외부 조정자가 최종 코드로 빌드). 아래 빌드 단계는 소스를 고쳤을 때만 필요하다. `OWNER/REPO`, `gh-user-dev`는 자리표시자다.
- 쓰기는 기본이 DRY-RUN이다. 실제로 쓰려면 `--apply`를 준다.
- 토큰은 PM 쓰기 전용 `GITHUB_PM_TOKEN`이다. 배정 프로그램의 읽기 토큰과 섞지 않는다.
- 증거는 `cmd/pm/EVIDENCE.md`에 있다.

```sh
cd agent-orchestrator/cmd/pm
export GOTOOLCHAIN=local GOPROXY=off            # 다운로드 없음
GO=/tmp/lollolfc-go.p17Zsyk5/go/bin/go           # 사용자가 승인한 임시 컴파일러(바뀌면 이 경로만 고침)
$GO build -o pm .

./pm create   --repo OWNER/REPO --title "작전판: …" --spec issue.md --assignee gh-user-dev --priority P1          # 1·2단계 미리 보기
./pm create   --repo OWNER/REPO --title "작전판: …" --spec issue.md --assignee gh-user-dev --priority P1 --apply  # 실제로 만듦
./pm show     --repo OWNER/REPO --issue N            # 담당·라벨·READY 점검
./pm assign   --repo OWNER/REPO --issue N --assignee gh-user-dev --apply
./pm priority --repo OWNER/REPO --issue N --set P0 --apply
./pm ready    --repo OWNER/REPO --issue N --apply    # 규칙(완료 기준·담당 1명·P 1개)을 통과해야 붙는다
./pm unready  --repo OWNER/REPO --issue N --apply
```

종료 코드는 다음과 같다.
- 0: 성공
- 1: 오류
- 2: 사용법 오류
- 3: 거부(READY 규칙 위반이거나, 같은 명세의 이슈가 이미 있음)

create의 결과를 알 수 없으면(시간 초과 등) **같은 명령을 다시 실행한다.** 본문에 넣은 명세 표식으로 이미 만든 이슈를 찾고, 두 번째 이슈를 만들지 않는다.
