# OpenRig 운영자에게: 롤롤FC 독립 팀 구성

사용자가 별도 프로젝트 구성을 승인했다. 기존 discopangpang을 유지하면서 lollolfc 전용 rig를 만들고 실행·온보딩을 검증해 달라. 이 요청은 새 팀의 구성과 초기 계획까지만 포함한다.

작업 폴더: /mnt/c/Users/user/Documents/project/lollolfcGameBoard(축구 영상 분석)
필수 입력: 위 폴더의 AGENTS.md 및 docs/project-brief.md.

- 최소 두 좌석: PM과 개발 담당. 안정적인 목적·역할 이름으로 주소를 정하고 설치된 인증된 런타임을 이용한다. 모델은 임의 고정하지 않는다.
- DiscoPangPang 전용 지침을 복사하지 않는다. kernel·기존 rig·계정·기존 권한·자동화를 변경하지 않는다. 전역 권한 우회나 기존 팀의 auto/bypass 권한 복제를 하지 않는다.
- 새 팀의 구성 파일·역할 지침·문화/온보딩을 신규 전용 경로에 작성하고 경로를 보고한다. 현재 폴더를 모든 새 좌석의 cwd로 영속 설정해 복구 때도 유지한다.
- spec/agent 검증과 preflight 후 새 이름으로만 기동한다. 중복 rig가 발견되면 덮어쓰거나 재기동하지 말고 먼저 상태를 확인한다.
- PM은 docs/initial-plan.md에 초기 요구사항·자료 공백·다음 작업 제안만 기록한다. 개발 담당은 docs/environment-review.md에 읽기 전용 환경 점검과 기술 제안만 기록한다. 파일 소유권을 분리해 배정하고 아직 제품 코드를 구현하지 않는다.
- 두 좌석 모두 whoami·cwd·필수 문서 수신·범위 이해를 응답하도록 한다. ready projection 외에 실제 native prompt/응답으로 확인한다.
- 기존 6개 discopangpang 좌석 유지와 새 팀만 추가됐음을 검증한다. Git 초기화/커밋, 설치, 외부 배포·과금은 하지 않는다.
- docs/openrig-setup-report.md는 운영자가 소유한다. 명령 결과·기동/응답 검증·구성 경로·정확한 좌석 주소·미해결 사항·팀을 여는 방법을 기록한다. 실제로 관측한 범위만 완료로 보고한다.
- 새 팀을 OpenRig 뷰에서 선택할 수 있게 하고, 가능하면 지원되는 terminal open으로 별도 팀 화면을 연다. 화면/사용자 부착을 검증하지 못하면 구분해 기록한다. 호스팅 터미널이 없을 때 무한 재시도하거나 새 도구를 설치하지 않는다.
- 작업 결과는 이 요청의 영속 큐에 완료/차단 근거로 남긴다. 사람 대상 Slack/email 메시지·추가 알림 발송은 이 요청에 포함되지 않는다.

기준 관측: OpenRig 0.7.7, daemon port 7433, 기존 kernel 및 discopangpang. 기존 6개 좌석은 pm.lead, dev.programmer, dev.planner, dev.art, dev.sound, dev.artist3d다.
