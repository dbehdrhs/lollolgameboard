#!/bin/bash
# F. 지금 운영본(#24 1차, FB_BIN 기본 bin/orchestrator = fb38f63d)에서 새 바이너리로 교체.
#   #1 #22 상황: 1차 운영본이 '해제 전 사용자 답변 없음'으로 막은 상태(해제→agent:pm→댓글) → 교체 → PM 회차 1
#   #2 보류 중(#21 상황) → 교체 → 0 (needs-user 보류)
#   #3 아무 변화 없이 READY가 남은 끝난 이슈 → 교체 → 0
#   #4 1차 운영본 기준선 이전의 사람 댓글만 있음 → 교체 → 0
source "$(dirname "$0")/lib.sh"; NEW=$ORCH_BIN; OLD=${FB_BIN:-$AO/bin/orchestrator}; ORCH_BIN=$OLD; setup f 18946
gh_init '1|READY;agent:pm;P1' '2|READY;agent:reviewer' '3|READY;agent:dev' '4|READY;agent:dev'; start_gh
step(){ echo "## $*"; }
say 4 '예전 사람 댓글' >/dev/null
step "1차 운영본 $(sha256sum "$OLD"|cut -c1-12)"
run; for n in 1 2 3 4; do setrow $(cur $n) done; done
setlab 1 'READY;P1;needs-user'; setlab 2 'READY;agent:reviewer;needs-user'; run
_gh gap 200; setlab 1 'READY;P1'; setlab 1 'READY;P1;agent:pm'; say 1 '1,2 진행' >/dev/null
c0=$(creates); run; run; echo "    1차 운영본 새 create $(( $(creates)-c0 ))"; st 1
step "교체: 새 바이너리 $(sha256sum "$NEW"|cut -c1-12)"; ORCH_BIN=$NEW
c0=$(creates); run; run; run; check "교체 뒤 새 create(#1 PM만)" 1 $(( $(creates)-c0 ))
for n in 1 2 3 4; do rows $n; st $n; done
echo "## 결과: FAIL $FAILS"; kill $GHPID
