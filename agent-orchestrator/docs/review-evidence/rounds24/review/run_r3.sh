#!/bin/bash
# [2026-11-26 규칙 개정(PM #24 댓글 09:52Z) 뒤 기대 변경] #1·#2 0→1: needs-user를 떼고 역할+READY를 붙인 사용자 결정대로 배정한다. 표식 없는 에이전트 댓글 판정은 이제 결과에 영향이 없다(댓글은 "변화"로만 쓰이고, 라벨 변경이 이미 변화다).
# R3. 실제 #21 형태: 에이전트가 needs-user를 붙이고 4초 뒤 표식 없는 요청 댓글('**reviewer 검증 완료 → 사용자 확인 요청 (needs-user)**')을 단다.
#     사용자는 답 없이 needs-user를 떼고 같은 역할(agent:reviewer)과 READY를 붙인다. 기대: 재개 0(답 없음).
#     비교: 같은 흐름에서 요청 댓글이 '**[reviewer]'로 시작하면 0.
source "$(dirname "$0")/lib_r.sh"; setup r3 18953
gh_init '1|READY;agent:reviewer' '2|READY;agent:reviewer'; start_gh
run; for n in 1 2; do claim_done $n; done
step "#1 표식 없는 에이전트 요청 댓글(실제 #21 첫 줄 그대로)"
setlab 1 'needs-user;READY'; say 1 $'**reviewer 검증 완료 → 사용자 확인 요청 (needs-user)**\n\n판정: 통과.' >/dev/null; run; st 1
setlab 1 'agent:reviewer;READY'; c0=$(creates); run; run; check "#1 답 없는 해제 새 create" 1 $(( $(creates)-c0 )); st 1
step "#2 같은 흐름, 요청 댓글이 **[reviewer]로 시작"
setlab 2 'needs-user;READY'; say 2 $'**[reviewer] 검증 완료 → 사용자 확인 요청**' >/dev/null; run
setlab 2 'agent:reviewer;READY'; c0=$(creates); run; run; check "#2 답 없는 해제 새 create" 1 $(( $(creates)-c0 )); st 2
echo "## 결과: FAIL $FAILS"; kill $GHPID
