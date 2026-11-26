#!/bin/bash
# [v4 기대 변경] #5 사람 댓글 1→0: PM v4 결정 1(댓글만으로는 트리거 아님, 좌석 자기 반복 방지). 대신 역할 라벨 재부착 → 1을 확인한다.
# A. (2026-11-26 규칙 개정) 라벨만으로 Dev→Reviewer→Dev, needs-user 해제(답 유무 무관), 같은 좌석 라벨 재부착,
#    에이전트 표식 댓글만으로는 0, 사람 댓글 1, 조회 사이 needs-user 왕복
source "$(dirname "$0")/lib.sh"; setup a 18941
gh_init '1|READY;agent:dev;P1' '2|READY;agent:dev' '3|READY;agent:dev' '4|READY;agent:dev' '5|READY;agent:reviewer'; start_gh
step(){ echo "## $*"; }
step "회차1 배정(5개 이슈)"; run; for n in 1 2 3 4 5; do rows $n; done

step "#1 라벨만: 착수→끝 → 사람이 agent:reviewer + READY"; claim_done 1; labels 1
setlab 1 'agent:reviewer;READY;P1'; c0=$(creates); run; run; check "#1 회차2(rev) 새 create" 1 $(( $(creates)-c0 )); rows 1
step "#1 리뷰 착수→끝 → 사람이 agent:dev + READY"; claim_done 1
setlab 1 'agent:dev;READY;P1'; c0=$(creates); run; run; check "#1 회차3(dev) 새 create" 1 $(( $(creates)-c0 )); rows 1
claim_done 1; run; check "#1 전체 row 수(dev,rev,dev)" 3 $(nrows 1)

step "#2 needs-user → 사용자 답 → 해제 + READY (같은 좌석 dev)"
q=$(cur 2); setrow $q in-progress; run; say 2 '**[dev]** 질문: 1안/2안?' >/dev/null; setlab 2 'agent:dev;progress;needs-user'; setrow $q done; run
setlab 2 'agent:dev;READY;needs-user'; run; st 2
say 2 '1,2 진행' >/dev/null; setlab 2 'agent:dev;READY'; c0=$(creates); run; run; check "#2 재개 새 create" 1 $(( $(creates)-c0 )); rows 2
claim_done 2; run; run; check "#2 착수·끝 뒤 추가 create 없음(row 수)" 2 $(nrows 2)

step "#3 답 없이 needs-user만 해제 + 역할 + READY → 사용자가 정한 대로 배정"
claim_done 3; setlab 3 'agent:dev;READY;needs-user'; say 3 '**[PM]** 확인 요청' >/dev/null; run; st 3
setlab 3 'agent:dev;READY'; c0=$(creates); run; run; check "#3 답 없는 해제 새 create" 1 $(( $(creates)-c0 )); rows 3

step "#4 두 폴링 사이에 needs-user 부착·답·해제 / 같은 좌석으로 라벨만 다시 붙임"
claim_done 4; setlab 4 'agent:dev;progress;needs-user'; say 4 '[dev] 질문' >/dev/null; say 4 '사용자 답' >/dev/null; setlab 4 'agent:dev;READY'
c0=$(creates); run; run; check "#4 왕복 새 create" 1 $(( $(creates)-c0 )); claim_done 4
setlab 4 'READY'; setlab 4 'agent:dev;READY'; c0=$(creates); run; run; check "#4 같은 좌석 라벨 재부착 새 create" 1 $(( $(creates)-c0 )); rows 4

step "#5 row가 READY 그대로 끝남(착수 표시 없음): 에이전트 댓글 → 0, 사람 댓글도 → 0(v4), 역할 라벨 다시 붙임 → 1"
setrow $(cur 5) done; run; say 5 $'**reviewer 검증 완료 → 사용자 확인 요청 (needs-user)**\n판정: 통과' >/dev/null; say 5 $'메모\n<!-- agent-comment -->' >/dev/null
c0=$(creates); run; run; check "#5 에이전트 댓글만 새 create" 0 $(( $(creates)-c0 )); st 5
say 5 '한 번 더 검토해 주세요' >/dev/null; c0=$(creates); run; run; check "#5 사람 댓글 새 create(v4: 댓글은 트리거 아님)" 0 $(( $(creates)-c0 ))
setlab 5 'READY'; setlab 5 'agent:reviewer;READY'; c0=$(creates); run; run; check "#5 역할 라벨 다시 붙임 새 create" 1 $(( $(creates)-c0 )); rows 5
setrow $(cur 5) done; c0=$(creates); run; run; check "#5 다음 회차가 READY 그대로 끝나도 반복 없음" 0 $(( $(creates)-c0 ))

echo "## 회차 목록 #1"; O status --issue 1 --json | python3 -c "
import json,sys
for r in json.load(sys.stdin)[0]['rounds']: print('   ',r['n'],r['via'],r.get('prev_seat','-'),'→',r['seat'],r['qitem_id'][-12:])"
echo "## 요청 토큰 종류"; python3 -c "
import json,collections;c=collections.Counter((json.loads(l)['m'],json.loads(l)['tok']) for l in open('$W/req.log'));print('   ',dict(c))"
echo "## 결과: FAIL $FAILS"; kill $GHPID
