#!/bin/bash
# C. 응답 유실·재시작(state 되돌림)·events 2페이지 실패·comments 실패
source "$(dirname "$0")/lib.sh"; setup c 18943
gh_init '1|READY;agent:dev' '2|READY;agent:dev' '3|READY;agent:dev' '4|READY;agent:dev'; start_gh
step(){ echo "## $*"; }
run; for n in 1 2 3 4; do claim_done $n; done

step "#1 라벨 회차 create 응답 유실(rig가 커밋 후 응답 잘림) + run 3회(매번 새 프로세스)"
setlab 1 'agent:reviewer;READY'; echo lost > "$W/mode"; c0=$(creates); run; echo normal > "$W/mode"; run; run
check "#1 row 수" 2 $(nrows 1); rows 1; st 1

step "#2 재시작: 회차를 만든 뒤 state를 그 전으로 되돌림(저장 전 죽음 흉내) → 같은 ID로 복구"
cp "$W/state/state.json" "$W/state.before"; setlab 2 'agent:reviewer;READY'; run; rows 2
cp "$W/state.before" "$W/state/state.json"; c0=$(creates); run; run; echo "    되돌린 뒤 create 호출 $(( $(creates)-c0 ))회(같은 ID 재전송)"; check "#2 row 수" 2 $(nrows 2); rows 2

step "#3 events 2페이지 오류 → 그 폴링 0, 다음 폴링 1"
setlab 3 'agent:reviewer;READY'; fault events_page2_500; c0=$(creates); run; check "#3 실패 폴링 새 create" 0 $(( $(creates)-c0 )); st 3
c0=$(creates); run; run; check "#3 다음 폴링 새 create" 1 $(( $(creates)-c0 )); rows 3

step "#4 comments 오류 → 그 폴링 0, 다음 폴링 1 (needs-user 재개)"
setlab 4 'agent:dev;READY;needs-user'; say 4 '답' >/dev/null; setlab 4 'agent:dev;READY'; fault comments_500; c0=$(creates); run; check "#4 실패 폴링 새 create" 0 $(( $(creates)-c0 )); st 4
c0=$(creates); run; run; check "#4 다음 폴링 새 create" 1 $(( $(creates)-c0 )); rows 4

echo "## events 페이지 요청(2개씩 나눔)"; grep -c '/events"' "$W/req.log" | sed 's/^/    events GET 수: /'
echo "## 결과: FAIL $FAILS"; kill $GHPID
