#!/bin/bash
# B. 도착 순서·대기·제외·일반 댓글·옛 표식·라벨만 편집
source "$(dirname "$0")/lib.sh"; setup b 18833
gh_init '1|READY;agent:dev' '2|READY;agent:dev' '3|READY;agent:dev' '4|READY;agent:dev' '5|READY;agent:dev' '6|READY;agent:dev' '7|READY;agent:dev'; start_gh
step(){ echo "## $*"; }
run; for n in 1 2 3 4 5 6 7; do setrow $(cur $n) in-progress; done; run; sleep 1.2
step "#1 순서: row done 먼저 → 다음 폴링 → 인계 댓글 나중"; setrow $(cur 1) done; run; st 1; PMH --issue 1 --to reviewer --note x1; run; rows 1
step "#2 순서: 라벨만 먼저 바꿈(댓글 없음) → 폴링 → 그 뒤 인계 댓글"; setlab 2 'READY;agent:reviewer'; setrow $(cur 2) done; run; st 2; PMH --issue 2 --to reviewer --note x2; run; rows 2
step "#3 인계 대상≠라벨: reviewer로 인계 후 사람이 라벨을 dev로 되돌림"; PMH --issue 3 --to reviewer --note x3; setlab 3 'READY;agent:dev'; setrow $(cur 3) done; run; st 3; rows 3
step "   라벨을 reviewer로 고침 → 생성"; setlab 3 'READY;agent:reviewer'; run; rows 3
step "#4 일반 댓글·옛 표식(v1)·to만 바꾼 가짜·라벨만 편집 → 회차 없음"; comment 4 "그냥 댓글: 리뷰 부탁"; comment 4 "<!-- pm-handoff: 0123456789abcdef -->"; comment 4 "<!-- pm-handoff: v2 to=agent:reviewer key=XYZ -->"; setlab 4 'READY;agent:reviewer'; setrow $(cur 4) done; run; run; st 4; rows 4
step "#5 needs-user: 인계 후 needs-user 붙음 → 보류, 떼면 생성"; PMH --issue 5 --to reviewer --note x5; setlab 5 'READY;agent:reviewer;needs-user'; setrow $(cur 5) done; run; st 5; rows 5; setlab 5 'READY;agent:reviewer'; run; rows 5
step "#6 닫힌 이슈 / #7 READY 철회 → 제외"; PMH --issue 6 --to reviewer --note x6; setiss 6 state closed; setrow $(cur 6) done; PMH --issue 7 --to reviewer --note x7; setlab 7 'agent:reviewer'; setrow $(cur 7) done; run; run; rows 6; rows 7
step "   #7 READY 다시 붙임 → 생성(1회)"; setlab 7 'READY;agent:reviewer'; run; run; rows 7
step "#1 같은 댓글 두 개(동시 인계, 다른 사유) → 최신 것 1개만"; setrow $(cur 1) done; sleep 1.2; PMH --issue 1 --to dev --note y1; PMH --issue 1 --to dev --note y2; c0=$(creates); run; run; echo "    새 create=$(( $(creates)-c0 ))"; rows 1
step "#1 이전 회차 row가 canceled → 자동 없음, redispatch 대기"; setrow $(cur 1) canceled; sleep 1.2; PMH --issue 1 --to reviewer --note z1; run; st 1; rows 1
kill $GHPID
