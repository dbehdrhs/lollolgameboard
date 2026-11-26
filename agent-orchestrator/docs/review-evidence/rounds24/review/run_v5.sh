#!/bin/bash
# V5 v4 규칙 적대 시나리오(리뷰어). 쓰기 토큰은 NO_WRITE로 고른다(lib.sh).
#   #1 dev 끝 → reviewer(폴링 끼어 rev 회차) → 10초 뒤 다시 dev, rev row 끝 → rev 1(이미 배정), 마지막 결정 dev 1(삼키지 않음)
#      [리뷰어 기대 수정] 첫 실행 기대 'dev 1(base만)'은 틀렸다: dev로 되돌린 것은 다른 좌석으로의 두 번째 결정이라 v4가 살린다(V2 #1과 같음).
#   #1b 지금 회차 dev가 막 생긴 뒤 유예 안에서 dev→reviewer→dev, row 끝 → rev 0, 추가 dev 0
#   #2 READY가 있는 채 needs-user 붙였다 뗌(역할·READY 변화 없음), row 끝난 뒤 → 기대 1(같은 좌석, 해제는 트리거)
#   #3 진행 중 row에서 needs-user 붙였다 뗌(좌석 질문, 사용자 답; 지금 라벨에 더하고 빼기) → row 끝 → 기대 0(쓰기 토큰 있으면 progress라 0)
#   #4 단건 GET 404 → 대기, 다음 폴링 정상 → 1 / 목록 뒤 이슈가 닫힘(GET=closed) → 0
#   #5 v2 두 개: to=pm(먼저) → to=reviewer(나중), 라벨 reviewer → rev 1, pm 0
#   #6 v2 두 개: to=reviewer(먼저, 라벨 반영됨 전) → to=pm(나중), 라벨 reviewer → 대기(0)
#   #7 보류 해제 먼저(폴링) → 10초 뒤 역할 dev→reviewer (역할은 보류 중에도 dev로 남아 있었음) → 기대 rev 1, 추가 dev 0
#   #8 READY만 재부착 → 대기 폴링 → (재시작 = 매 run 새 프로세스) → 다음 폴링 1 / READY만 → 대기 중 역할 변경 → rev 1, dev 0
source "$(dirname "$0")/lib_r.sh"; setup v5 18971
gh_init '1|READY;agent:dev' '2|READY;agent:dev' '3|READY;agent:dev' '4|READY;agent:dev' '5|READY;agent:dev' '6|READY;agent:dev' '7|READY;agent:dev' '8|READY;agent:dev' '9|READY;agent:dev' '10|READY;agent:dev' '11|READY;agent:dev'; start_gh
run; for n in 1 2 4 5 6 7 8 9 10 11; do claim_done $n; done
nr(){ rows $1 | grep -o "→$2" | wc -l; }
step "#1"; setlab 1 'agent:reviewer;READY'; run_now; gap 10; setlab 1 'agent:dev;READY'; setrow $(cur 1) done; run; run; rows 1; st 1
check "#1 rev row" 1 $(nr 1 rev); check "#1 dev row(base 포함)" 2 $(nr 1 dev)
step "#1b"; setlab 11 'agent:reviewer;READY'; run; setrow $(cur 11) done; setlab 11 'agent:dev;READY'; run_now; rows 11; gap 10; setlab 11 'agent:reviewer;READY'; gap 10; setlab 11 'agent:dev;READY'; setrow $(cur 11) done; run; run; rows 11
check "#1b rev row" 1 $(nr 11 rev); check "#1b dev row(base+유예 전 1)" 2 $(nr 11 dev)
step "#2"; setlab 2 'agent:dev;READY;needs-user'; run; setlab 2 'agent:dev;READY'; c0=$(creates); run; run; check "#2 해제 create" 1 $(( $(creates)-c0 )); rows 2
step "#3"; q=$(cur 3); setrow $q in-progress; run; addlab 3 needs-user; say 3 '**[dev]** 질문' >/dev/null; run; say 3 '답' >/dev/null; rmlab 3 needs-user; run; setrow $q done; c0=$(creates); run; run; check "#3 진행 중 보류 왕복 뒤 create" 0 $(( $(creates)-c0 )); rows 3; labels 3
step "#4"; getov 4 404; setlab 4 'agent:reviewer;READY'; c0=$(creates); run; st 4; check "#4 404 폴링 create" 0 $(( $(creates)-c0 )); getov 4 -; run; run; check "#4 다음 폴링 create" 1 $(( $(creates)-c0 ))
getov 5 closed; setlab 5 'agent:reviewer;READY'; c0=$(creates); run; check "#4b GET 닫힘 create" 0 $(( $(creates)-c0 )); st 5; getov 5 -
step "#5"; V='**인계** x\n\n<!-- pm-handoff: v2 to=agent:%s key=%s -->'
say 6 "$(printf "$V" pm 1111111111111111)" >/dev/null; gap 5; say 6 "$(printf "$V" reviewer 2222222222222222)" >/dev/null; setlab 6 'agent:reviewer;READY'; c0=$(creates); run; run; rows 6
check "#5 rev" 1 $(nr 6 rev); check "#5 pm" 0 $(nr 6 pm)
step "#6"; setlab 7 'agent:reviewer;READY'; say 7 "$(printf "$V" reviewer 3333333333333333)" >/dev/null; gap 5; say 7 "$(printf "$V" pm 4444444444444444)" >/dev/null; c0=$(creates); run; run; st 7; rows 7
echo "    #6 (참고) 최신 v2 to=pm, 라벨 reviewer: create $(( $(creates)-c0 ))"
step "#7"; setlab 8 'agent:dev;READY;needs-user'; run; setlab 8 'agent:dev;READY'; run_now; rows 8; gap 10; setlab 8 'agent:reviewer;READY'; setrow $(cur 8) done; run; run; rows 8
check "#7 rev" 1 $(nr 8 rev); check "#7 추가 dev(base 제외)" 0 $(( $(nr 8 dev)-1 ))
step "#8a READY만 재부착 → 대기 → 다음 폴링"; setlab 9 'agent:dev'; run; setlab 9 'agent:dev;READY'; c0=$(creates); run; st 9; check "#8a 첫 폴링" 0 $(( $(creates)-c0 )); run; check "#8a 둘째 폴링(새 프로세스)" 1 $(( $(creates)-c0 ))
step "#8b READY만 → 대기 중 역할 변경"; setlab 10 'agent:dev'; run; setlab 10 'agent:dev;READY'; run; st 10; setlab 10 'agent:reviewer;READY'; run; run; rows 10
check "#8b rev" 1 $(nr 10 rev); check "#8b 추가 dev" 0 $(( $(nr 10 dev)-1 ))
echo "## 결과: FAIL $FAILS"; kill $GHPID
