#!/bin/bash
# [2026-11-26 규칙 개정(PM #24 댓글 09:52Z) 뒤 기대 변경] #2·#3은 참고 출력. 새 규칙에서 둘 다 1이 맞다. #1·#4 기대는 그대로.
# R4. v2 인계 댓글 to=reviewer인데 사람이 라벨을 pm으로 바꿈 / 진행 중 needs-user 왕복 뒤 끝 + READY 재부착 / 같은 좌석 재배정(PM→PM) 방법들
source "$(dirname "$0")/lib_r.sh"; setup r4 18954
gh_init '1|READY;agent:dev' '2|READY;agent:dev' '3|READY;agent:pm' '4|READY;agent:pm'; start_gh
run; for n in 1 3 4; do claim_done $n; done
step "#1 pm handoff to=reviewer 뒤 사람이 라벨을 agent:pm으로 고침(한 폴링 사이)"
PMH --issue 1 --to reviewer --note r4; setlab 1 'agent:pm;READY'; c0=$(creates); run; run; check "#1 새 create(pm으로 1개)" 1 $(( $(creates)-c0 )); rows 1; st 1
claim_done 1; c0=$(creates); run; run; check "#1 끝난 뒤 추가 create" 0 $(( $(creates)-c0 ))
step "#2 진행 중에 needs-user 부착·답·해제 → 같은 row가 done → 사람이 READY만 다시 붙임"
q=$(cur 2); setrow $q in-progress; run; setlab 2 'agent:dev;progress;needs-user'; say 2 '답: 계속' >/dev/null; setlab 2 'agent:dev;progress'; run
setrow $q done; run; setlab 2 'agent:dev;READY'; c0=$(creates); run; run; echo "    #2 새 create $(( $(creates)-c0 )) (새 규칙: READY 재부착은 사용자 변화 → 1)"; st 2
step "#3 PM→PM: 사람이 agent:pm을 뗐다 다시 붙임 + READY (라벨만)"
setlab 3 'READY'; setlab 3 'agent:pm;READY'; c0=$(creates); run; run; echo "    #3 새 create $(( $(creates)-c0 )) (새 규칙: 같은 좌석 라벨 재부착 → 1)"; st 3
step "#4 PM→PM: bin/pm handoff --to pm"
PMH --issue 4 --to pm --note same-seat; c0=$(creates); run; run; check "#4 pm handoff 같은 좌석 새 create" 1 $(( $(creates)-c0 )); rows 4
echo "## 결과: FAIL $FAILS"; kill $GHPID
