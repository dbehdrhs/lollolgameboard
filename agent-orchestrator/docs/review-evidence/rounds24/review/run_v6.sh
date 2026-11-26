#!/bin/bash
# V6 v4.1 확인: 폴링 단위로 몇 번째 폴링에 배정되는가.
#   #1 #22 실제 순서(보류 중 역할 없음): needs-user 해제 → agent:pm → 댓글, 그 뒤 첫 폴링 → 기대 첫 폴링 1
#   #2 #21식 해제만(보류 중에도 역할 reviewer 남음, READY 있음): needs-user 해제 → 첫 폴링 0(해제만 대기) → 둘째 폴링 1
source "$(dirname "$0")/lib_r.sh"; setup v6 18981
gh_init '1|READY;agent:pm' '2|READY;agent:reviewer'; start_gh
run; for n in 1 2; do claim_done $n; done
setlab 1 'READY;needs-user'; setlab 2 'READY;agent:reviewer;needs-user'; run
setlab 1 'READY'; setlab 1 'READY;agent:pm'; say 1 '1,2 진행' >/dev/null; setlab 2 'READY;agent:reviewer'
c0=$(creates); run; check "#1 첫 폴링" 1 $(( $(nrows 1)-1 )); check "#2 첫 폴링" 0 $(( $(nrows 2)-1 )); st 2
run; check "#2 둘째 폴링" 1 $(( $(nrows 2)-1 )); run; check "#1·#2 셋째 폴링 뒤 추가 없음" 2 $(( $(creates)-c0 ))
echo "## 결과: FAIL $FAILS"; kill $GHPID
