#!/bin/bash
# D. 운영 업그레이드 기준선: #19 운영 바이너리(OLD_BIN, 기본 bin/orchestrator.prev-e9b74540)로 state를 만든 뒤 새 바이너리로 교체
source "$(dirname "$0")/lib.sh"; NEW=$ORCH_BIN; OLD=${OLD_BIN:-$AO/bin/orchestrator.prev-e9b74540}; ORCH_BIN=$OLD; setup d 18944
gh_init '1|READY;agent:dev' '2|READY;agent:dev' '3|READY;agent:dev' '4|READY;agent:dev' '5|READY;agent:dev'; start_gh
step(){ echo "## $*"; }
step "옛 바이너리 $(sha256sum "$OLD"|cut -c1-12): 배정과 이력 만들기"
run; for n in 1 2 4 5; do claim_done $n; done; q=$(cur 3); setrow $q in-progress; run
# M1 needs-user 부착·답·해제가 옛 바이너리 때 끝남(READY 있음)
setlab 1 'agent:dev;READY;needs-user'; say 1 '답' >/dev/null; setlab 1 'agent:dev;READY'
# M2 사람이 라벨만 reviewer로 바꿈(옛 바이너리는 무시)
setlab 2 'agent:reviewer;READY'
# M3 row 진행 중(#22 같은 경우)
# M4 v2 인계 댓글이 달렸지만 아직 소비 안 됨(#19 동작 유지 확인: 1개 생겨야 함)
PMH --issue 4 --to reviewer --note m4; hide c $(lastc 4)
# M5 needs-user 보류 중(#21 같은 경우), 사용자 답은 이미 달림
setlab 5 'agent:dev;READY;needs-user'; say 5 '사용자 답: 1안' >/dev/null
run; run; echo "    옛 바이너리 row 수: #1 $(nrows 1) #2 $(nrows 2) #3 $(nrows 3) #4 $(nrows 4) #5 $(nrows 5)"; unhide c $(lastc 4)
cp "$W/state/state.json" "$W/state.old.json"
step "교체: 새 바이너리 $(sha256sum "$NEW"|cut -c1-12)"; ORCH_BIN=$NEW
c0=$(creates); run; run; run; check "교체 뒤 run 3회 새 create(#4 인계 댓글만)" 1 $(( $(creates)-c0 ))
for n in 1 2 3 4 5; do rows $n; st $n; done
python3 -c "
import json;s=json.load(open('$W/state/state.json'))['issues']
for k,e in sorted(s.items()): print('    ',k,'event_seen_id',e.get('event_seen_id'),'event_marked',e.get('event_marked'),'gen',e['generation'])"
step "교체 뒤 사람의 동작은 정상 반영"
setrow $(cur 3) done; setlab 3 'agent:reviewer;READY'; c0=$(creates); run; run; check "#3(교체 때 진행 중) 라벨 변경 새 create" 1 $(( $(creates)-c0 ))
setlab 5 'agent:dev;READY'; c0=$(creates); run; run; check "#5 needs-user 해제(답은 교체 전) 새 create" 1 $(( $(creates)-c0 ))
setlab 2 'READY'; setlab 2 'agent:reviewer;READY'; c0=$(creates); run; check "#2 reviewer 라벨 다시 붙임 새 create" 1 $(( $(creates)-c0 ))
for n in 2 3 5; do rows $n; done
grep -ah '"event_baseline"' "$W"/logs/*.jsonl | python3 -c "
import json,sys
for l in sys.stdin: d=json.loads(l); print('    log event_baseline',d['issue'],d['fields'].get('event_seen_id'))"
echo "## 결과: FAIL $FAILS"; kill $GHPID
