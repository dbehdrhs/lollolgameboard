#!/bin/bash
# A. 라벨만으로 Dev→Reviewer→Dev, needs-user 재개(같은 좌석), 답 없는 해제, 에이전트 표식 댓글, 조회 사이 needs-user 왕복
source "$(dirname "$0")/lib.sh"; setup a 18941
gh_init '1|READY;agent:dev;P1' '2|READY;agent:dev' '3|READY;agent:dev' '4|READY;agent:dev'; start_gh
step(){ echo "## $*"; }
step "회차1 배정(4개 이슈)"; run; for n in 1 2 3 4; do rows $n; done

step "#1 라벨만: 착수→끝 → 사람이 agent:reviewer + READY"; claim_done 1; labels 1
setlab 1 'agent:reviewer;READY;P1'; c0=$(creates); run; run; check "#1 회차2(rev) 새 create" 1 $(( $(creates)-c0 )); rows 1; st 1
step "#1 리뷰 착수→끝 → 사람이 agent:dev + READY"; claim_done 1
setlab 1 'agent:dev;READY;P1'; c0=$(creates); run; run; check "#1 회차3(dev) 새 create" 1 $(( $(creates)-c0 )); rows 1; st 1
claim_done 1; run; check "#1 전체 row 수(dev,rev,dev)" 3 $(nrows 1)

step "#2 needs-user → (보류 폴링) → 사용자 답 → 해제 + READY (같은 좌석 dev)"
q=$(cur 2); setrow $q in-progress; run; say 2 '**[dev]** 질문: 1안/2안?' >/dev/null; setlab 2 'agent:dev;progress;needs-user'; setrow $q done; run
setlab 2 'agent:dev;READY;needs-user'; run; st 2
say 2 '1,2 진행' >/dev/null; setlab 2 'agent:dev;READY'; c0=$(creates); run; run; check "#2 재개 새 create" 1 $(( $(creates)-c0 )); rows 2; st 2
claim_done 2; run; run; check "#2 재개 회차 끝난 뒤 추가 create 없음(row 수)" 2 $(nrows 2)

step "#3 답 없이 needs-user만 해제 + 에이전트 표식 댓글들(답 아님)"
claim_done 3; setlab 3 'agent:dev;READY;needs-user'
say 3 '**[PM]** 확인 요청' >/dev/null; say 3 '[reviewer] 메모' >/dev/null; say 3 $'본문\n<!-- agent-comment -->' >/dev/null; say 3 '**인계** 메모' >/dev/null
setlab 3 'agent:dev;READY'; c0=$(creates); run; run; check "#3 답 없는 해제 새 create" 0 $(( $(creates)-c0 )); st 3
step "#3 해제 뒤에 단 답은 세지 않음 → 다시 붙였다 답 달고 떼면 재개"
say 3 '답: 2안' >/dev/null; c0=$(creates); run; check "#3 해제 뒤 답 새 create" 0 $(( $(creates)-c0 ))
setlab 3 'agent:dev;READY;needs-user'; say 3 '답: 2안으로 진행' >/dev/null; setlab 3 'agent:dev;READY'; c0=$(creates); run; run; check "#3 재부착·답·해제 새 create" 1 $(( $(creates)-c0 )); rows 3

step "#4 두 폴링 사이에 needs-user 부착·답·해제가 모두 일어남"
claim_done 4; setlab 4 'agent:dev;progress;needs-user'; say 4 '[dev] 질문' >/dev/null; say 4 '사용자 답' >/dev/null; setlab 4 'agent:dev;READY'
c0=$(creates); run; run; check "#4 새 create" 1 $(( $(creates)-c0 )); rows 4; st 4

echo "## 회차 목록 #1"; O status --issue 1 --json | python3 -c "
import json,sys
for r in json.load(sys.stdin)[0]['rounds']: print('   ',r['n'],r['via'],r.get('prev_seat','-'),'→',r['seat'],r['qitem_id'][-12:],'event',r.get('event_id','-'),'comment',r.get('comment_id','-'),'signal_at',r.get('signal_at','-'))"
echo "## 요청 토큰 종류"; python3 -c "
import json,collections;c=collections.Counter((json.loads(l)['m'],json.loads(l)['tok']) for l in open('$W/req.log'));print('   ',dict(c))"
echo "## 로그 이벤트"; cat $W/logs/* | grep -oE '"event":"(round_[a-z]+|event_baseline|handoff_watermark|signals_failed|label_sync)"' | sort | uniq -c
echo "## 결과: FAIL $FAILS"; kill $GHPID
