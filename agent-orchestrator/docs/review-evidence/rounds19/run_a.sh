#!/bin/bash
# A. 4회차 왕복(개발→리뷰→수정 개발→재리뷰) + 라벨 전환 + 같은 사유 재인계 + 재시도·재시작
source "$(dirname "$0")/lib.sh"; setup a 18832; gh_init '1|READY;agent:dev;P1'; start_gh
echo "orchestrator $(md5sum "$E2E/orchestrator"|cut -c1-8) pm $(md5sum "$E2E/pm"|cut -c1-8)"
step(){ echo "## $*"; }
step "회차1 배정"; run; rows 1; labels 1
for R in "2 reviewer 구현 끝. 남은 일: 독립 검증" "3 dev 리뷰 지적: 경계 처리 수정 필요" "4 reviewer 구현 끝. 남은 일: 독립 검증"; do
  set -- $R; n=$1; to=$2; shift 2; note="$*"; q=$(cur 1)
  step "회차$((n-1)) 착수(claim) → 라벨"; setrow $q in-progress; run; labels 1; st 1
  sleep 1.2; step "회차$((n-1)) 인계 → $to (row는 아직 in-progress)"; PMH --issue 1 --to $to --note "$note"; labels 1; c0=$(creates); run; echo "    새 create=$(( $(creates)-c0 ))"; st 1
  step "회차$((n-1)) row done"; setrow $q done; c0=$(creates); run; run; echo "    run 2회 새 create=$(( $(creates)-c0 ))"; rows 1; st 1
done
step "회차4 착수 → 라벨"; setrow $(cur 1) in-progress; run; labels 1
step "같은 인계 재실행(재시도) + 재시작(run 3회)"; PMH --issue 1 --to reviewer --note "구현 끝. 남은 일: 독립 검증"; setrow $(cur 1) done; c0=$(creates); run; run; run; echo "    새 create=$(( $(creates)-c0 ))"; rows 1
echo "## 회차 목록(status --json rounds)"; O status --issue 1 --json | python3 -c "
import json,sys
for r in json.load(sys.stdin)[0]['rounds']: print('   ',r['n'],r['via'],r.get('prev_seat','-'),'→',r['seat'],r['qitem_id'][-22:],'comment',r.get('comment_id','-'),'to',r.get('to','-'),'label_sync',r.get('label_sync','-'),'queue',r.get('queue_state'))"
echo "## status 표"; O status 2>&1 | head -3 | cut -c1-250
echo "## 쓰기 요청 토큰 종류"; python3 -c "
import json,collections;c=collections.Counter((json.loads(l)['m'],json.loads(l)['tok']) for l in open('$E2E/req.log') if json.loads(l)['m']!='GET');print('   ',dict(c))
g=collections.Counter(json.loads(l)['tok'] for l in open('$E2E/req.log') if json.loads(l)['m']=='GET');print('    GET',dict(g))"
echo "## 로그 이벤트"; cat $E2E/logs/* 2>/dev/null | grep -oE ' (round_[a-z]+|label_sync[a-z_]*) ' | sort | uniq -c
kill $GHPID
