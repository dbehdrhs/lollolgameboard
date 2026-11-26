#!/bin/bash
# V2 (b) 60초 묶음 유예가 사람의 두 번째 결정을 삼키는가. 폴링이 사람 편집 사이에 낀 경우(run_now).
#   #1 dev 끝 → 사람 reviewer → (폴링: reviewer 회차) → 20초 뒤 마음 바꿔 agent:pm → reviewer row가 끝남 → 기대: pm 회차 1
#   #2 같은 흐름, 사람이 reviewer row를 큐에서 취소(canceled)까지 함 → 기대: pm 회차 1
#   #3 READY 없이 끝난 dev 이슈: 사람이 READY 먼저(폴링) → 10초 뒤 역할을 reviewer로 → 기대: reviewer 1, dev 반복 0
source "$(dirname "$0")/lib_r.sh"; setup v2 18963; no_write
gh_init '1|READY;agent:dev' '2|READY;agent:dev' '3|READY;agent:dev'; start_gh
run; for n in 1 2 3; do claim_done $n; done
step "#1"; setlab 1 'agent:reviewer;READY'; run_now; rows 1; gap 20; setlab 1 'agent:pm;READY'; setrow $(cur 1) done; c0=$(creates); run; run
check "#1 두 번째 결정(pm) create" 1 $(( $(creates)-c0 )); rows 1; st 1
step "#2"; setlab 2 'agent:reviewer;READY'; run_now; gap 20; setlab 2 'agent:pm;READY'; setrow $(cur 2) canceled; c0=$(creates); run; run
check "#2 취소 + 두 번째 결정(pm) create" 1 $(( $(creates)-c0 )); rows 2; st 2
step "#3"; setlab 3 'agent:dev'; run; setlab 3 'agent:dev;READY'; run_now; rows 3; gap 10; setlab 3 'agent:reviewer;READY'; setrow $(cur 3) done; run; run
check "#3 reviewer row 수" 1 $(rows 3 | grep -o '→rev' | wc -l); check "#3 dev 추가 row(base 제외)" 0 $(( $(rows 3 | grep -o '→dev' | wc -l)-1 )); rows 3; st 3
echo "## 결과: FAIL $FAILS"; kill $GHPID
