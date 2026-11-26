#!/bin/bash
# V3 (c) 지연·경합.
#   #1 pm handoff의 라벨 사건이 폴링 3번(각 61초+) 동안 안 보임 → 기대 reviewer 1, 중복 0
#   #2 이슈 목록이 옛 라벨(dev)을 보여 주는데 사건에는 reviewer 부착이 이미 있음(목록 조회와 사건 조회 사이 경합) → 기대: 끝내 reviewer 1, dev 반복 0
#   #3 pm handoff 도중 폴링: v2 댓글(to=reviewer)은 보이고 라벨은 아직 dev → 2초 뒤 라벨 reviewer → 기대: reviewer 1, dev 반복 0
#   #4 pm handoff 라벨 단계 실패 → 2분 뒤 재실행으로 라벨 reviewer → 기대: reviewer 1, dev 반복 0
source "$(dirname "$0")/lib_r.sh"; setup v3 18964; no_write
gh_init '1|READY;agent:dev' '2|READY;agent:dev' '3|READY;agent:dev' '4|READY;agent:dev'; start_gh
run; for n in 1 2 3 4; do claim_done $n; done
V2='<!-- pm-handoff: v2 to=agent:reviewer key=%s -->'
step "#1"; PMH --issue 1 --to reviewer --note v31; for e in $(python3 -c "import json,os;s=json.load(open(os.path.join(os.environ['W'],'gh.json')));print(' '.join(str(e['id']) for e in s['events']['1'] if e['id']>max([0]+[x['id'] for x in s['events']['1'] if x['label']['name']=='agent:dev']) ))"); do hide e $e; done
c0=$(creates); run; run; run; for e in $(python3 -c "import json,os;print(' '.join(map(str,json.load(open(os.path.join(os.environ['W'],'gh.json')))['hidden_e'])))"); do unhide e $e; done
setrow $(cur 1) done; run; run; check "#1 사건 지연 뒤 create" 1 $(( $(creates)-c0 )); rows 1
step "#2"; stale 2 'agent:dev;READY'; setlab 2 'agent:reviewer;READY'; c0=$(creates); run_now; rows 2; stale 2 -; setrow $(cur 2) done; run; run
check "#2 reviewer row 수" 1 $(rows 2 | grep -o '→rev' | wc -l); check "#2 dev 추가 row" 0 $(( $(rows 2 | grep -o '→dev' | wc -l)-1 )); rows 2; st 2
step "#3"; say 3 "$(printf "**인계** agent:dev → agent:reviewer\n\n$V2" 1111111111111111)" >/dev/null; run_now; rows 3; gap 2; setlab 3 'agent:reviewer;READY'; setrow $(cur 3) done; run; run
check "#3 reviewer row 수" 1 $(rows 3 | grep -o '→rev' | wc -l); check "#3 dev 추가 row" 0 $(( $(rows 3 | grep -o '→dev' | wc -l)-1 )); rows 3; st 3
step "#4"; say 4 "$(printf "**인계** agent:dev → agent:reviewer\n\n$V2" 2222222222222222)" >/dev/null; run; rows 4; gap 120; setlab 4 'agent:reviewer;READY'; setrow $(cur 4) done; run; run
check "#4 reviewer row 수" 1 $(rows 4 | grep -o '→rev' | wc -l); check "#4 dev 추가 row" 0 $(( $(rows 4 | grep -o '→dev' | wc -l)-1 )); rows 4; st 4
echo "## 결과: FAIL $FAILS"; kill $GHPID
