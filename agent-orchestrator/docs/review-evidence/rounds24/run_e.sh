#!/bin/bash
# E. #22 실제 순서 재현(이전 회차도 PM 좌석)(2026-11-26 09:39Z): needs-user 해제 → 1초 뒤 agent:pm → 1초 뒤 사용자 댓글. READY는 그대로.
#    #1 폴링이 묶음 뒤에 옴 / #2 폴링이 라벨과 댓글 사이에 옴(댓글은 유예 안) / 둘 다 PM 회차 1개, 반복 없음.
source "$(dirname "$0")/lib.sh"; setup e 18945
gh_init '1|READY;agent:pm;P1' '2|READY;agent:pm;P1'; start_gh
step(){ echo "## $*"; }
run; for n in 1 2; do setlab $n 'READY;P1;needs-user'; say $n '**[dev]** 사용자 확인 요청' >/dev/null; setrow $(cur $n) done; done; run; st 1
step "#1 해제 → agent:pm → 댓글, 그 뒤 폴링"
_gh gap 200; setlab 1 'READY;P1'; setlab 1 'READY;P1;agent:pm'; say 1 '1,2 진행' >/dev/null
c0=$(creates); run; run; check "#1 새 create(PM)" 1 $(( $(creates)-c0 )); rows 1; st 1
setrow $(cur 1) done; c0=$(creates); run; run; check "#1 PM row가 READY 그대로 끝난 뒤 추가 create" 0 $(( $(creates)-c0 ))
step "#2 같은 순서, 폴링이 라벨 뒤·댓글 앞에 옴"
_gh gap 200; setlab 2 'READY;P1'; setlab 2 'READY;P1;agent:pm'; c0=$(creates); run_now; say 2 '1,2 진행' >/dev/null; run; run
check "#2 새 create(PM)" 1 $(( $(creates)-c0 )); rows 2
setrow $(cur 2) done; c0=$(creates); run; run; check "#2 끝난 뒤 추가 create" 0 $(( $(creates)-c0 ))
echo "## 결과: FAIL $FAILS"; kill $GHPID
