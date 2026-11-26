#!/bin/bash
# [2026-11-26 규칙 개정(PM #24 댓글 09:52Z) 뒤 기대 변경] 합 2→4: 답 유무와 무관하게 해제+역할+READY면 배정(#2·#3도 1). #5(교체 전에 끝난 변화)는 여전히 0.
# R5. 업그레이드 경계의 answer_floor: 옛 바이너리(OLD_BIN, #19 운영본 사본)로 돌다가 보류 중에 새 바이너리로 교체.
#   #1 보류 중(교체 전)에 사용자 답 → 교체 → 해제 + READY            기대 1
#   #2 보류 중, 답 없음(에이전트 표식 댓글만) → 교체 → 답 없이 해제   기대 0
#   #3 보류 전에 단 사용자 댓글만 있음 → 교체 → 답 없이 해제          기대 0
#   #4 보류 없이 교체 → 교체 뒤 부착·답·해제                          기대 1
#   #5 교체 전에 부착·답·해제가 끝남(옛 바이너리 때는 회차 없음) → 교체  기대 0(기준선으로 소비)
source "$(dirname "$0")/lib_r.sh"; NEW_BIN=$ORCH_BIN; ORCH_BIN=${OLD_BIN:?}; setup r5 18955
gh_init '1|READY;agent:dev' '2|READY;agent:dev' '3|READY;agent:dev' '4|READY;agent:dev' '5|READY;agent:dev'; start_gh
run; for n in 1 2 3 4 5; do claim_done $n; done
say 3 '사용자 메모(보류 전)' >/dev/null
for n in 1 2 3; do setlab $n 'agent:dev;READY;needs-user'; done
say 2 '**[dev]** 질문: A/B?' >/dev/null; say 1 '**[dev]** 질문: A/B?' >/dev/null; say 1 'A로 진행' >/dev/null
setlab 5 'agent:dev;READY;needs-user'; say 5 '답 5' >/dev/null; setlab 5 'agent:dev;READY'
run; c0=$(creates); run; echo "    옛 바이너리 폴링 새 create $(( $(creates)-c0 ))"
step "교체: $(sha256sum "$NEW_BIN"|cut -c1-12)"; ORCH_BIN=$NEW_BIN; c0=$(creates); run; check "교체 직후 새 create" 0 $(( $(creates)-c0 )); st 5
for n in 1 2 3; do setlab $n 'agent:dev;READY'; done
setlab 4 'agent:dev;READY;needs-user'; say 4 '답 4' >/dev/null; setlab 4 'agent:dev;READY'
c0=$(creates); run; run; check "해제 뒤 새 create 합(#1~#4)" 4 $(( $(creates)-c0 )); for n in 1 2 3 4 5; do rows $n; st $n; done
echo "## 결과: FAIL $FAILS"; kill $GHPID
