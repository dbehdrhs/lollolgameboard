#!/bin/bash
# H. 운영 업그레이드 경로: 현재 운영 9f2eeaf0(시각 기준 state)으로 상태를 만든 뒤 e9b74540으로 교체
source "$(dirname "$0")/lib.sh"; ORCH_BIN=orchestrator setup h 18839
gh_init '1|READY;agent:dev' '2|READY;agent:dev' '3|READY;agent:dev' '4|READY;agent:dev'; start_gh
echo "phase1 orchestrator $(md5sum "$E2E/orchestrator"|cut -c1-8)"; run; sleep 1.2
# M1 옛 바이너리가 이미 소비한 인계(회차 2 생성됨, 그 row 진행 중)
setrow $(cur 1) done; PMH --issue 1 --to reviewer --note m1; run; rows 1
# M2 row done + 인계 댓글이 달렸지만 옛 바이너리는 아직 폴링 안 함(미소비)
setrow $(cur 2) done; PMH --issue 2 --to reviewer --note m2
# M3 옛 바이너리에서 인계 뒤 수동 redispatch(시각 기준선) → r1 진행 중
setrow $(cur 3) done; PMH --issue 3 --to reviewer --note m3; O redispatch 3 >/dev/null 2>&1; run; rows 3
# M4 회차 2 row가 끝났고 새 인계도 없음
setrow $(cur 4) done; PMH --issue 4 --to reviewer --note m4; run; setrow $(cur 4) done; rows 4
echo "## 교체: e9b74540"; cp "$H/../../../bin/orchestrator.new" "$E2E/orchestrator"; echo "phase2 orchestrator $(md5sum "$E2E/orchestrator"|cut -c1-8)"
c0=$(creates); run; run; run; echo "    교체 뒤 run 3회 새 create=$(( $(creates)-c0 )) (기대 1: M2만)"
for n in 1 2 3 4; do rows $n; st $n; done
echo "## M3의 r1 row done → 이미 소비된 인계로 또 생기지 않나"; setrow $(cur 3) done; c0=$(creates); run; run; echo "    새 create=$(( $(creates)-c0 ))"; rows 3
echo "## M1 회차 row done 뒤 새 인계 → 1개"; setrow $(cur 1) done; sleep 1.2; PMH --issue 1 --to dev --note m1b; c0=$(creates); run; run; echo "    새 create=$(( $(creates)-c0 ))"; rows 1
grep -ah handoff_watermark "$E2E"/logs/*.jsonl | python3 -c "
import json,sys
for l in sys.stdin: d=json.loads(l); print('    log',d['issue'],d.get('msg','')[:60],d['fields'].get('seen_id'))"
kill $GHPID
