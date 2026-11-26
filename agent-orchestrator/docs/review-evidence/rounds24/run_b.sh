#!/bin/bash
# B. pm handoff와 라벨 신호의 중복 방지(늦게 보인 쪽 확인은 착수 표시 없이 READY가 남은 채로 끝낸 뒤 — 가장 불리한 경우): 댓글→라벨, 라벨이 먼저 보임(댓글 지연), 동시, 사건 지연, 진행 중 라벨 변경
source "$(dirname "$0")/lib.sh"; setup b 18942
gh_init '1|READY;agent:dev' '2|READY;agent:dev' '3|READY;agent:dev' '4|READY;agent:dev' '5|READY;agent:dev'; start_gh
step(){ echo "## $*"; }
run; for n in 1 2 3 4 5; do q=$(cur $n); setrow $q in-progress; done; run

step "#1 pm handoff(댓글 → 라벨): row가 진행 중일 때 인계, 끝난 뒤 폴링"
PMH --issue 1 --to reviewer --note x1; run; setrow $(cur 1) done; c0=$(creates); run; run; check "#1 새 create" 1 $(( $(creates)-c0 )); rows 1
claim_done 1; run; run; check "#1 리뷰 끝난 뒤에도 row 수" 2 $(nrows 1)

step "#2 라벨이 먼저 보이고 인계 댓글은 다음 폴링에 보임"
setrow $(cur 2) done; run; PMH --issue 2 --to reviewer --note x2; hide c $(lastc 2)
c0=$(creates); run; check "#2 라벨 신호로 새 create" 1 $(( $(creates)-c0 )); rows 2
unhide c $(lastc 2); run; setrow $(cur 2) done; run; c0=$(creates); run; run; check "#2 늦게 보인 댓글로 추가 create" 0 $(( $(creates)-c0 )); rows 2; st 2

step "#3 동시 도착(댓글·라벨 모두 보임)"
setrow $(cur 3) done; run; PMH --issue 3 --to reviewer --note x3; c0=$(creates); run; run; check "#3 새 create" 1 $(( $(creates)-c0 )); rows 3
claim_done 3; run; check "#3 끝난 뒤 row 수" 2 $(nrows 3)

step "#4 인계 댓글은 보이고 라벨 사건이 늦게 보임"
setrow $(cur 4) done; run; PMH --issue 4 --to reviewer --note x4; e=$(lastev 4 labeled agent:reviewer); hide e $e
c0=$(creates); run; check "#4 댓글로 새 create" 1 $(( $(creates)-c0 )); unhide e $e; setrow $(cur 4) done; run; c0=$(creates); run; run; check "#4 늦은 사건으로 추가 create" 0 $(( $(creates)-c0 )); rows 4

step "#5 진행 중에 사람이 라벨을 바꿈 → 끝날 때까지 0, 끝난 뒤 1"
setlab 5 'agent:reviewer;READY'; c0=$(creates); run; run; check "#5 진행 중 새 create" 0 $(( $(creates)-c0 )); st 5
setrow $(cur 5) done; c0=$(creates); run; run; check "#5 끝난 뒤 새 create" 1 $(( $(creates)-c0 )); rows 5

echo "## 로그 round_created"; cat $W/logs/* | python3 -c "
import json,sys
for l in sys.stdin:
    d=json.loads(l)
    if d['event']=='round_created': f=d['fields']; print('   ',d['issue'],f.get('via'),'comment',f.get('comment_id','-'),'event',f.get('event_id','-'),f['qitem_id'][-14:])"
echo "## 결과: FAIL $FAILS"; kill $GHPID
