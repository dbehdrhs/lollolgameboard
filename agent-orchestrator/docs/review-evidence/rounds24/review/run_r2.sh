#!/bin/bash
# R2. needs-user 재부착 뒤 답 없이 해제 / status 안내대로(답 → 재부착 → 해제) 했을 때 재개되는가
source "$(dirname "$0")/lib_r.sh"; setup r2 18952
gh_init '1|READY;agent:dev' '2|READY;agent:dev'; start_gh
run; for n in 1 2; do claim_done $n; done
step "#1 폴링 사이: needs-user 부착 → 사용자 답 → 해제 → (에이전트가 다시 질문) needs-user 재부착 → 답 없이 해제"
setlab 1 'agent:dev;needs-user'; say 1 '답: 1안' >/dev/null; setlab 1 'agent:dev'
setlab 1 'agent:dev;needs-user'; say 1 '**[dev]** 추가 질문: A/B?' >/dev/null; setlab 1 'agent:dev;READY'
c0=$(creates); run; run; check "#1 마지막 보류에 답이 없을 때 새 create" 0 $(( $(creates)-c0 )); st 1
step "#2 답 없이 해제 → status 안내('답을 단 뒤 needs-user를 다시 붙였다 떼면 재개') 그대로: 답 → 재부착 → 해제"
setlab 2 'agent:dev;needs-user'; setlab 2 'agent:dev;READY'; run; st 2
say 2 '답: 2안으로 진행' >/dev/null; setlab 2 'agent:dev;READY;needs-user'; setlab 2 'agent:dev;READY'
c0=$(creates); run; run; check "#2 안내대로 한 뒤 새 create" 1 $(( $(creates)-c0 )); st 2
echo "## 결과: FAIL $FAILS"; kill $GHPID
