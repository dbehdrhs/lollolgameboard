#!/bin/bash
# [2026-11-26 규칙 개정(PM #24 댓글 09:52Z) 뒤 기대 변경] #1 0→1: 지난 회차 뒤 라벨 변경이 있고 지금 역할 1개+READY면 같은 좌석도 배정한다.
# R1. 라벨 왕복(A→B→A)이 두 폴링 사이에 일어남 / A→B→C / 두 이슈 사건이 섞여 도착 / 사건 순서 뒤집힘
source "$(dirname "$0")/lib_r.sh"; setup r1 18951
gh_init '1|READY;agent:dev' '2|READY;agent:dev' '3|READY;agent:dev' '4|READY;agent:dev'; start_gh
run; for n in 1 2 3 4; do claim_done $n; done
step "#1 dev 끝 → 폴링 사이에 reviewer 붙였다가 다시 dev(제자리)"
setlab 1 'agent:reviewer;READY'; setlab 1 'agent:dev;READY'; c0=$(creates); run; run; check "#1 제자리 왕복 새 create" 1 $(( $(creates)-c0 )); st 1
step "#2 dev 끝 → 폴링 사이에 reviewer → pm (마지막 라벨 pm)"
setlab 2 'agent:reviewer;READY'; setlab 2 'agent:pm;READY'; c0=$(creates); run; run; check "#2 새 create(pm 1개)" 1 $(( $(creates)-c0 )); rows 2
step "#3·#4 사건이 섞여 도착(3→rev, 4→pm, 3→pm, 4→rev 순으로 라벨 변경), 사건 목록은 최신→과거 순"
touch "$W/reverse"
setlab 3 'agent:reviewer;READY'; setlab 4 'agent:pm;READY'; setlab 3 'agent:pm;READY'; setlab 4 'agent:reviewer;READY'
c0=$(creates); run; run; check "#3·#4 새 create 합" 2 $(( $(creates)-c0 )); rows 3; rows 4
claim_done 3; claim_done 4; c0=$(creates); run; run; check "#3·#4 끝난 뒤 추가 create" 0 $(( $(creates)-c0 ))
echo "## 결과: FAIL $FAILS"; kill $GHPID
