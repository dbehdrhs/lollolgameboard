# 롤롤FC 독립 OpenRig 팀 구성 보고

2026-11-13 KST · operator-agent@kernel · 원 요청 qitem-20261113075126-46a28d4904489775

## 결과와 범위
독립 rig **lollolfc** (ID 01M79YDV2JA297PF6HRXG5SK91)를 새로 추가했다. 기존 kernel/discopangpang은 교체·재시작하지 않았다. 이번 완료 범위는 팀 구성·온보딩·초기 요구와 환경 검토 문서이며 제품 구현·자동 추적·기존 전술판 동작 검증은 아니다.

| 역할 | 실제 주소 / logical ID | 런타임·권한 | 검증 |
|---|---|---|---|
| PM | pm-lead@lollolfc / pm.lead | Claude Code, 모델 pin 없음, 기본 acceptEdits | startup ready + 실제 whoami/pwd/문서·범위 ACK + 초기계획 반환 |
| 개발 | dev-developer@lollolfc / dev.developer | Claude Code, 모델 pin 없음, 기본 acceptEdits | startup ready + 실제 whoami/pwd/문서·범위 ACK + 환경검토 반환 |

두 좌석의 영속 member cwd와 실제 응답 cwd 모두 `/mnt/c/Users/user/Documents/project/lollolfcGameBoard(축구 영상 분석)`이다. pm.lead → dev.developer delegates_to를 선언했다. 새 팀은 기본 권한만 적용했고 auto/bypass·전역허용·기존팀 권한을 복사하지 않았다. 폴더 지침은 OS격리의 증거가 아니다.

## 전용 구성·온보딩
설정 루트 `/home/userh/rigs/lollolfc/`:
- rig.yaml: 이름·두 pod/member·영속 cwd·edge
- CULTURE.md, onboarding.md: 프로젝트 경계와 초기계획만 허용
- agents/pm/agent.yaml, agents/pm/guidance/role.md
- agents/developer/agent.yaml, agents/developer/guidance/role.md
- tasks/pm.md, tasks/developer.md: 독점 문서 소유권·완료조건
- evidence/: 기존팀 before/after, 파일hash, 실제 cwd, native onboarding capture, seat permission status

필수 입력 AGENTS.md 「롤롤FC 게임보드 프로젝트」와 docs/project-brief.md 「롤롤FC 프로젝트 인계서」를 두 좌석이 전체 읽었다고 실제 응답했다. 작성된 문서도 operator가 전체 읽어 범위와 출처·자료공백·미검증 표기를 확인했다.

## 실제 명령과 기동 결과
- rig whoami --json: kernel operator identity 확인.
- rig status, rig ps --nodes -A: 시작 전 kernel/discopangpang만 존재, 중복 lollolfc 없음.
- claude auth status: 기존 로그인 유효만 확인, 계정 변경 없음. Claude Code 2.1.322.
- rig spec validate /home/userh/rigs/lollolfc/rig.yaml: valid.
- rig agent validate agents/pm/agent.yaml 및 agents/developer/agent.yaml(실행은 절대경로): valid.
- rig spec preflight: ready. permission_policy absent / launch_posture=floor 경고는 기본권한을 유지한 선택이다.
- rig spec audit: clean.
- rig up /home/userh/rigs/lollolfc/rig.yaml --plan --json: planned, preflight ok.
- rig up /home/userh/rigs/lollolfc/rig.yaml --json: completed, 새 rig/two seats launched.
- rig ps --nodes --rig lollolfc: 두 startup ready. rig capture의 native 응답/queue claim/결과까지 별도 확인.
- seat status: 두 next launch/observed launch acceptEdits, explicit policy 없음.

초기 preflight에서 shared 스킬 이름 두 개가 resource pool에 없어 실패했다. 존재하지 않는 선언을 제거하고 검증/preflight/audit를 다시 통과한 **최종 설정만** 기동했다. 필수 OpenRig 신원/queue/context는 startup과 공통 플러그인으로 전달했다. 기동 경고의 Claude skills minimum 2.1.280은 설치된 2.1.322보다 낮다.

## 실제 배정·산출물
| 작업 | 최초 배정 큐 | 실제 반환 큐 | 산출 |
|---|---|---|---|
| PM 초기계획 | qitem-20261113075519-8136a5d8f7bb96d8 | qitem-20261113075652-7e690902 | [initial-plan.md](initial-plan.md) |
| 개발 읽기전용 환경검토 | qitem-20261113075519-3073ab715c3798fd | qitem-20261113075705-27ba84d1 | [environment-review.md](environment-review.md) |

PM: 수동 영상리뷰/태그·2D전술판·공유와 자동추적을 분리, 요구 후보/공백/수락기준/다음 사용자결정·제안 작성. 개발: 폴더·manifest 부재, WSL PATH의 도구/모듈/자원만 조회하고 기술 대안을 제안. 네트워크/기존사이트/영상시험은 하지 않았다. 이후 PM이 환경검토를 자기 계획에 대조했다. 유튜브 관련 제약은 **현재 페이지의 교차출처 임베드 iframe이 픽셀접근을 제공하지 않는 범위**이며 모든 별도 서버기반 YouTube 분석이 불가능하다는 주장이 아니다. 해당 기술/지원환경/약관은 별도검증 대상.

Operator는 본 setup-report만 소유한다. 제품코드·Git초기화/커밋·설치·배포·과금·계정/전역권한 변경·사람대상 Slack/email 알림 없음. 초기 환경검토/계획 보충의 정확한 native command들을 개별 Yes once로 처리했고 persistent allow/auto는 선택하지 않았다.

## 기존팀 보존 확인
전후 discopangpang 여섯 주소/logical ID/runtime/model/session lifecycle가 같고 구성 rig.yaml/CULTURE.md SHA256도 동일했다. 실제 여섯 tmux pane cwd는 모두 `/mnt/c/Users/user/Documents/project/DiscoPangPang`으로 확인했다. 기존팀 내 native 대기 신호는 보존했으며 이 작업에서 응답/변경하지 않았다. 전체 rig 목록에는 kernel·discopangpang에 **lollolfc만 추가**됐다. 기존계정/자동화 설정은 건드리지 않았다.

새 폴더에 생성된 OpenRig 파일: CLAUDE.md, .claude/settings.local.json, .claude/plugins/shared:openrig-core/**, .openrig/context-collector.cjs와 AGENTS.md의 관리블록. 원래 프로젝트 지침/brief 내용은 보존한다. 별도 새 문서는 initial-plan/environment-review/본 보고서다. Git 저장소는 생성하지 않았다.

## 팀 찾기·터미널
등록된 새 rig이므로 OpenRig 뷰에서 lollolfc를 선택할 수 있다. 현재 사용자의 공유 kernel TUI는 연결/가시성을 확인하지 않았고 이 작업에서 복구하거나 이동하지 않았다. 기존 TUI에서 명령 `rig lollolfc`로 선택할 수 있다.

`rig terminal open lollolfc --window --json`은 **terminal_window_failed**, hosting terminal `unknown`, opened=[]로 끝났다. 창이 열렸다고 보고하지 않는다. 새 도구 설치·무한 재시도 없음. 실제 사용자 attachment/화면 pixels도 미확인(조회 당시 tmux client 없음).

같은 daemon host/user의 새 터미널에서 반환된 정확한 연결 명령:

```sh
env -u TMUX '/usr/bin/tmux' attach -f ignore-size -t 'pm-lead@lollolfc'
```

개발 담당 별도 창은 해당 seat의 조회 결과에 따라 `env -u TMUX tmux attach -t dev-developer@lollolfc`를 새 터미널에서 사용할 수 있다. Ctrl-b 다음 d는 좌석을 종료하지 않고 분리한다. 이 안내는 명령을 기록한 것이며 사용자에게 별도 알림을 보내지 않았다.

## 남은 사항
샘플 영상, 대화 원문 전체, 기존 전술판 소스/관리권한, 정확한 MVP·기술스택·지원기기·비용한도는 미확정이다. 초기문서의 기술 의견은 제안/미검증이며 앱/자동추적 성공 증거가 없다. 팀은 새 사용자 지시 전 제품 구현 없이 대기한다. 팀 구성/온보딩/초기문서 완료와 실제 서비스 완성은 구분한다.

최종 보충(2026-11-13 17:01 KST): 개발 환경검토와 PM 초기계획2/6/10절 모두 iframe 픽셀접근 제약의 범위를 한정하도록 정정됐음을 파일에서 확인했고, 두 담당자의 정정완료 메시지도 수신했다. 새 외부검증/구현은 없음. PM이 개발 환경검토를 전체 읽어 자기 계획10절에 대조를 추가함. 일부 hook needs_input 표시는 직전 승인창 잔여일 수 있어 native 완료메시지/실제문서 결과와 구분했다.
