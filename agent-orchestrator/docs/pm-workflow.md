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

## 2. 역할(또는 담당)과 우선순위 지정
**역할 라벨 하나로 정하는 것이 기본이다** (사용자 승인 11-25).

| 라벨 | 좌석 |
|---|---|
| `agent:dev` | dev-developer@lollolfc |
| `agent:reviewer` | product-reviewer@lollolfc |
| `agent:pm` | pm-lead@lollolfc |

- 역할 라벨은 1개만 붙인다. 2개면 unrouted가 된다.
- 담당자(assignee) 방식도 계속 된다. 역할 라벨과 담당자를 함께 쓰면 둘이 같은 좌석을 가리켜야 한다. 다르면 보류된다.
- `needs-user` 라벨이 있으면 READY여도 보류된다. 사용자 답을 받은 뒤 떼면 다음 회차에 배정된다.
```sh
./bin/pm agent    --repo OWNER/REPO --issue N --set dev --apply
./bin/pm priority --repo OWNER/REPO --issue N --set P1 --apply
```

### (호환) 담당자로 정하기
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

./pm create   --repo OWNER/REPO --title "작전판: …" --spec issue.md --agent dev --priority P1                   # 1·2단계 미리 보기(역할 라벨)
./pm create   --repo OWNER/REPO --title "작전판: …" --spec issue.md --agent dev --priority P1 --ready --apply   # 실제로 만들고 READY
./pm agent    --repo OWNER/REPO --issue N --set reviewer --apply   # 역할 바꾸기(새 라벨을 먼저 붙이고 옛 라벨을 뗀다)
./pm show     --repo OWNER/REPO --issue N            # 담당·라벨·READY 점검
./pm assign   --repo OWNER/REPO --issue N --assignee gh-user-dev --apply
./pm priority --repo OWNER/REPO --issue N --set P0 --apply
./pm ready    --repo OWNER/REPO --issue N --apply    # 규칙(완료 기준·P 1개·역할 1개 또는 담당 1명)을 통과해야 붙는다. needs-user나 역할+담당 함께는 참고로 알린다
./pm unready  --repo OWNER/REPO --issue N --apply
```

종료 코드는 다음과 같다.
- 0: 성공
- 1: 오류
- 2: 사용법 오류
- 3: 거부(READY 규칙 위반이거나, 같은 명세의 이슈가 이미 있음)

create의 결과를 알 수 없으면(시간 초과 등) **같은 명령을 다시 실행한다.** 본문에 넣은 명세 표식으로 이미 만든 이슈를 찾고, 두 번째 이슈를 만들지 않는다.

## 7. 다른 역할로 넘기기 (인계, 사용자 지시 2026-11-25)
사용자 원문: "이슈를 다른쪽에 넘길 필요가 있다면 그쪽 태그로 수정해서 댓글 달기"

**모든 좌석(PM, dev, reviewer)의 공통 규칙**
- GitHub 이슈로 받은 일을 다른 역할에 넘겨야 하면, 큐 row를 따로 만들지 않는다. **그 이슈의 역할 라벨을 넘길 역할 하나로 바꾸고, 같은 이슈에 인계 댓글을 단다.**
- 인계 댓글에는 다음을 쓴다: 이전 역할 → 새 역할, 인계 사유, 남은 일.
- **사용자 확인, 답변, 자료 제공만 남으면 `needs-user`로 바꾼다**(사용자 지시 2026-11-25, 예: #11).
  1. 이슈는 **열어 둔다.**
  2. **먼저 `needs-user`를 붙인다.** orchestrator가 자동 배정을 보류한다.
  3. **그다음 `agent:*` 역할 라벨을 뗀다.**
  4. 같은 이슈에 사용자가 할 **구체적인 행동과 확인 범위**를 댓글로 남긴다. 예: "앱에서 3Q 150·672초를 재생해 선수 위치를 본다. 맞으면 '확인 완료', 틀리면 시각과 내용을 댓글로".
  5. 사용자가 **답 댓글을 단 뒤** `needs-user`를 떼고, 이어서 할 역할 라벨(`agent:*`) 하나와 READY를 붙인다. 이전 큐 row가 끝났으면 다음 5분 조회에서 orchestrator가 그 역할 좌석에 새 회차를 만든다(#24, 같은 좌석이어도 된다). redispatch는 필요 없다.
     - 가장 최근 해제만 본다. 답 없이 `needs-user`만 떼면 재개하지 않는다(status `대기: needs-user 해제 전 사용자 답변 없음(…)`). 답 댓글을 달고 needs-user를 다시 붙였다 떼면 된다.
     - 에이전트가 단 댓글은 답으로 세지 않는다. 에이전트는 손으로 다는 댓글의 첫 줄을 `**[PM]`, `**[dev]`, `**[reviewer]`, `[dev]`, `[reviewer]`, `**인계**` 중 하나로 시작하거나 끝에 `<!-- agent-comment -->`를 넣는다(README '에이전트 댓글 표식'). 소스에서 다시 빌드한 `bin/pm`(#24 이후)이 다는 댓글에는 자동으로 붙는다. 운영 `bin/pm`을 바꾸기 전에는 붙지 않는다.
- 질문과 요청은 모두 이슈 댓글로 한다(큐 row로 하지 않는다).
- **새 좌석 배정은 orchestrator가 한다.** 큐 row를 손으로 만들지 않는다.
  - 다음 중 하나가 있고, 이전 큐 row가 `done`/`handed-off`이며, 이슈가 역할 1개 + READY면 다음 5분 조회에서 새 회차가 **1개** 생긴다.
    1. `pm handoff`의 v2 인계 댓글(#19)
    2. **라벨만으로 넘기기**(#24): 사람이 GitHub 화면에서 역할 라벨을 다른 역할로 바꾸고 READY를 붙인다. 같은 좌석으로 라벨을 다시 붙이는 것은 회차가 아니다. 같은 좌석으로 다시 돌릴 때는 `bin/pm handoff --to <같은 역할>`이나 needs-user 재개를 쓴다.
    3. **needs-user 재개**(#24): 위 5번.
  - 이전 row가 진행 중이면 기다렸다가 끝난 뒤에 만든다. 두 좌석에 동시에 배정하지 않는다.
  - `pm handoff`와 라벨 변경이 함께 와도, 어느 쪽이 먼저 보여도 회차는 1개다.
  - 이전 row가 `canceled`/`denied`/`failed`로 닫혔으면 자동 회차가 없다. 운영자가 확인한 뒤 `orchestrator redispatch N`을 실행한다.

```sh
./bin/pm handoff --repo OWNER/REPO --issue N --to reviewer --note "구현 끝. 남은 일: 독립 검증(e2e)"           # 미리 보기
./bin/pm handoff --repo OWNER/REPO --issue N --to reviewer --note-file handoff.md --apply                       # 실행
orchestrator status --issue N            # 다음 조회 뒤 새 회차(ROUND)와 대기 사유(NOTE) 확인
# redispatch는 이전 row가 완료 없이 닫혔을 때만 쓴다
```

**`pm handoff`가 하는 일**
1. 인계 댓글을 단다. 같은 인계(같은 이슈, 같은 대상 역할, 같은 내용)의 표식이 이미 있으면 다시 달지 않는다.
2. 역할 라벨을 바꾼다. 새 라벨을 먼저 붙이고 옛 라벨을 뗀다. 둘이 함께 붙어 있는 잠깐 동안은 orchestrator가 unrouted로 보아 배정하지 않는다.

- 댓글을 먼저 다는 이유: 라벨 단계가 실패해도 의도가 이슈에 남는다.
- 응답이 사라졌거나 일부만 실패했으면 **같은 명령을 다시 실행한다.** 댓글은 한 번만 남고 라벨은 이어서 바뀐다.
- 쓰기 권한이 있는 토큰을 `GITHUB_PM_TOKEN` 환경변수로 넘긴다. 값을 화면에 출력하지 않는다.

## 7-1. 진행 상태 라벨 READY / progress (사용자 공통 지시, #19)
1. **READY**는 배정을 승인했고 큐에서 기다리는(pending) 상태다. 담당 좌석이 row를 claim해 in-progress가 되면, 그 회차의 READY를 **progress**으로 바꾼다.
   - 명령: `./bin/pm start --repo dbehdrhs/lollolgameboard --issue N --apply`
2. 다른 담당자에게 넘길 때는 역할 라벨을 바꾸고 인계 댓글을 단다. 그리고 **progress을 READY로 되돌린다**. 다음 담당자가 착수하면 다시 progress으로 바꾼다. 왕복할 때마다 똑같이 한다.
   - `pm handoff`가 이것을 한 번에 한다: 댓글 → 역할 → progress을 READY로.
3. 사용자 확인·답변·자료만 남으면 `needs-user`로 바꾼다(7절).

## 8. 이슈에 영상 시각 쓰는 법 (사용자 지시 2026-11-25)
GitHub 이슈 본문과 댓글에 영상 재생 시점을 적을 때는 **초와 분·초를 함께** 쓴다. 쿼터가 있으면 앞에 붙인다.
- 한 시점: `150초(2분 30초)`, `1Q 237초(3분 57초)`
- 구간: `230–245초(3분 50초–4분 5초)`, `2Q 667–706초(11분 7초–11분 46초)`
- 1분 미만: `16초(0분 16초)`
- 소수점이 있으면 둘 다 소수점까지 쓴다: `40.52초(0분 40.52초)`
- 이미 올라간 이슈와 댓글은 고치지 않는다. 새로 쓰는 것부터 적용한다.
