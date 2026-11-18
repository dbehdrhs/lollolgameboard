# 제품 리서치·사용성·QA 온보딩 기록

작성일: 2026-11-14 · 작성자: product-reviewer@lollolfc
원 큐: qitem-20261114090803-5e8ec19d66931abe

## 정체성과 읽은 자료

rig whoami --json 확인 결과 rig=lollolfc, pod=product, member=reviewer, logicalId=product.reviewer, session=product-reviewer@lollolfc, runtime=codex다. pwd는 /mnt/c/Users/user/Documents/project/lollolfcGameBoard(축구 영상 분석)이다. 실제 동료는 pm-lead@lollolfc와 dev-developer@lollolfc다. rig ps의 세 좌석 model은 null로, 실제 모델은 이 표면에서 미확인이다. 따라서 후속 제안은 판단할 안건·범위·반환 조건을 명시한다.

읽은 문서:

- AGENTS.md: 「롤롤FC 게임보드 프로젝트」
- docs/project-brief.md: 「롤롤FC 프로젝트 인계서」
- README.md: 「롤롤FC 게임보드」
- docs/mvp-independent-verification.md: 「로컬 영상 예제 구현과 자체 검증」
- docs/research/market-research-2026-11-14.md: 「롤롤FC 축구 영상 분석 서비스 시장 조사」
- 루트 rig.yaml, CULTURE.md: 기존 두 좌석 구성과 초기 온보딩 지침

프로젝트 내 숨김 파일을 포함한 파일명 검색에서 project.yaml/mission.yaml/slice.yaml은 발견되지 않았다. 이번 작업은 원 큐가 지정한 두 문서와 인계 조건으로 한정한다. 루트 rig.yaml에는 PM·개발 두 좌석만 있어 reviewer의 현재 구성 증거로 쓰지 않는다. CULTURE.md의 영상 미확보·초기 구현 대기는 AGENTS.md 상단과 인계서의 이후 경과와 다르다. 두 파일은 수정·삭제하지 않았으며 실제 정체성은 live whoami, 이번 권한은 직접 지시와 원 큐를 따른다.

## 이해한 제품 상태와 한계

문서상 실제 1Q–4Q 재생, 장면·메모, 시각별 수동 위치 기록, 분석 원본과 분리된 작전, 브라우저 저장과 JSON 입출력이 존재한다. 자동 추적·경기장 보정·원격 공유는 구현 범위가 아니다. 자체 검증 문서는 최초 구현 담당의 기록이며 reviewer가 독립 실행한 결과가 아니다. 이번 온보딩에서는 앱·브라우저·테스트를 실행하지 않았고 현행 단축키 동작도 확인하지 않았다.

시장조사 문서는 11개 제품군의 공급사 공개 안내와 가설을 구분하지만 국내 고객 수요, 실제 총비용과 일부 가격·입력 조건은 미확인으로 남긴다. 이번에는 문서만 읽었고 외부 원문 재조회나 신규 조사를 하지 않았다.

## 첫 QA 제안

2026-11-14 09:09 UTC 전후 조회에서 PM 큐 qitem-20261114085909-7e17f5eddc5e4e15, 개발 큐 qitem-20261114090123-2430feb6a62db21c는 모두 pending/unclaimed였다. 완료 보고와 Lead 결정은 이 조회에서 확인되지 않았다. 사용량 제한 19:50 KST는 전달받은 보고이며 큐만으로 해제 예정 시각을 독립 확인한 것은 아니다.

Lead 승인과 Developer 완료 보고 후 별도 QA 큐를 요청한다. 재현 후보는 다음과 같으며 실제 결과는 전부 미실행이다.

| 검증 후보 | 기대 결과 |
|---|---|
| 분석 모드 Space | 한 번만 재생/정지, 스크롤·버튼 이중실행 없음 |
| 좌우 화살표 | 실제 currentTime에서 ±10초, 0~duration 경계 준수 |
| 입력·선택·contenteditable·IME·수정키 | 편집 방해 없음, 선수 이동에 허용된 조합과 구분 |
| 선택 선수와 화살표 | 일반 좌우는 영상만 이동, 선수 미세 이동 방식은 승인된 사양과 일치 |
| 반복키·버튼 포커스 | 개발자가 명시한 정책과 일치, 중복 동작 없음 |
| 작전 모드 | 기준 시각·원본 위치 보존, 단축키로 변경되지 않음 |
| 도움말·저장 회귀 | 표시와 실제 조작 일치, 기존 기록·작전 분리 보존 |

후속 QA는 사용자 브라우저 자료를 건드리지 않는 별도 테스트 상태에서 수행하고 환경·후보·시각 변화·배치 변화·증거를 보고한다. 설치나 권한 변경이 필요한 환경은 우회하지 않고 미검증 범위를 기록한다.

## 별도 결정 안건

시장조사 후보: 기존 문서의 미확인 가격·과금 범위·쿼터 입력 조건 중 Lead가 선택한 항목만 공식 원문으로 갱신하는 좁은 조사를 제안한다. 신규 고객 연락·가입·결제·업로드는 포함하지 않는다.

아이디어 후보: 장면 북마크, 선수별 장면, 코치 피드백이 실제 아마추어 리뷰에서 해결할 문제와 기존 장면/태그/메모와의 차이, 기대 효용, 구현·운영 비용을 비교하는 문서 작업을 제안한다. 효용과 비용은 검증 전 가설이며 기능 우선순위를 정하거나 본 조사에 착수하지 않았다.

## 파일 소유권과 진행 상태

Reviewer 소유는 docs/product-reviewer-role.md, 이 파일, 후속 docs/reviews/product-reviewer/** 및 docs/research/product-reviewer/**다. PM의 요구·배정·검토와 기존 문서, Developer의 app/**·scripts/**·tests/** 소유권을 존중한다. 원 큐 허용 두 문서만 신규 작성하며 코드·기존 문서·영상·구성 파일은 편집하지 않는다.

온보딩 문서 작성과 제안 제출: 완료. 후속 QA·시장조사·아이디어: 준비/Lead 결정 대기. 앱 실행검증: 미실행. 최종 큐 반환 상태는 원 큐에서 확인한다.

## 인계 증거

| 대상·안건 | 영속 큐 ID |
|---|---|
| Lead 역할 인계·첫 QA 결정 | qitem-20261114091018-9b33e0c6701769c7 |
| Lead 시장조사 후보 | qitem-20261114091019-5aa3191c6cffd6de |
| Lead 사용성 아이디어 후보 | qitem-20261114091019-26086881a058be9f |
| Developer 서명된 소유권·완료 후 인계 안내 | qitem-20261114091019-bde4ddd3d5cce387 |

각 create 응답에서 source=product-reviewer@lollolfc, 해당 destination, state=pending과 본문 영속 저장을 확인했다. 수신 확인·결정·완료를 뜻하지 않는다. 기본 nudge를 사용했고 사람 대상으로 보내지 않았다. 최종 문서 재독과 전달 상태 확인 후 원 큐에 근거를 남기고 프로젝트 지침에 따라 operator-agent@kernel로 결과를 반환한다. 이후 작업은 Lead 결정 또는 Developer 완료에 따른 새 QA 배정을 기다리며 타이머·반복 polling을 만들지 않는다.
