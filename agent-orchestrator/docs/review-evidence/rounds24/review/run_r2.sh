#!/bin/bash
# [2026-11-26 규칙 개정(PM #24 댓글 09:52Z) 뒤 기대 변경] #1 0→1: 답 유무는 따지지 않는다(사용자가 해제하면 배정). #2: 첫 해제에서 바로 1개가 생기고, 그 row가 열려 있는 동안의 재부착·해제는 보류라 합계 1(측정 시작점을 첫 해제 앞으로 옮김).
# R2. needs-user 재부착 뒤 답 없이 해제 / status 안내대로(답 → 재부착 → 해제) 했을 때 재개되는가
source "$(dirname "$0")/lib_r.sh"; setup r2 18952
gh_init '1|READY;agent:dev' '2|READY;agent:dev'; start_gh
run; for n in 1 2; do claim_done $n; done
step "#1 폴링 사이: needs-user 부착 → 사용자 답 → 해제 → (에이전트가 다시 질문) needs-user 재부착 → 답 없이 해제"
setlab 1 'agent:dev;needs-user'; say 1 '답: 1안' >/dev/null; setlab 1 'agent:dev'
setlab 1 'agent:dev;needs-user'; say 1 '**[dev]** 추가 질문: A/B?' >/dev/null; setlab 1 'agent:dev;READY'
c0=$(creates); run; run; check "#1 마지막 보류에 답이 없을 때 새 create" 1 $(( $(creates)-c0 )); st 1
step "#2 답 없이 해제 → status 안내('답을 단 뒤 needs-user를 다시 붙였다 떼면 재개') 그대로: 답 → 재부착 → 해제"
c0=$(creates); setlab 2 'agent:dev;needs-user'; setlab 2 'agent:dev;READY'; run; st 2
say 2 '답: 2안으로 진행' >/dev/null; setlab 2 'agent:dev;READY;needs-user'; setlab 2 'agent:dev;READY'
run; run; check "#2 답 없는 해제(즉시 1) + 그 row 진행 중의 재부착·해제(추가 0) 합" 1 $(( $(creates)-c0 )); st 2
echo "## 결과: FAIL $FAILS"; kill $GHPID
