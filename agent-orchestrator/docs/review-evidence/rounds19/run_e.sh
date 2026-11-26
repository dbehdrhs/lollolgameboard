#!/bin/bash
# E. 도입 기준선: 옛 바이너리(8a49a62d)가 만든 state 업그레이드. 현재 row를 done으로 두고, 업그레이드 전 v2 인계 댓글이 재실행되지 않는지
source "$(dirname "$0")/lib.sh"; setup e 18836; mkdir -p "$E2E/state"; cp "$H/../handoff/w-orch/state/state.json" "$E2E/state/"; cp "$H/../handoff/w-orch/rows.json" "$E2E/"
python3 - <<'P'
import json,os,datetime
E=os.environ['E2E']; old=json.load(open(os.path.join(E,'../../handoff/w-orch/gh.json')))
iss={k:{**v,'labels':[l['name'] for l in v['labels']],'html_url':f'https://github.com/OWNER/REPO/issues/{k}'} for k,v in old['issues'].items()}
iss['1']['labels']=['READY','P1','agent:reviewer']
now=datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
c={'1':[{'id':7100000001,'body':'업그레이드 전 인계(이미 수동 처리됐다고 가정)\n<!-- pm-handoff: v2 to=agent:reviewer key=aaaaaaaaaaaaaaaa -->','created_at':now}]}
json.dump({'issues':iss,'comments':c,'repo_labels':['READY','agent:dev','agent:reviewer','agent:pm','P1'],'next_id':7100000010},open(os.path.join(E,'gh.json'),'w'))
r=json.load(open(os.path.join(E,'rows.json')))
for k in r: r[k]['state']='done'
json.dump(r,open(os.path.join(E,'rows.json'),'w'))
P
echo "    옛 state 형식: $(python3 -c "import json;s=json.load(open('$E2E/state/state.json'));e=next(iter(s['issues'].values()));print('rounds' in e, 'handoff_baseline_at' in e)") (rounds·baseline 필드 있음?)"
rows 1; start_gh; sleep 1.2; touch "$E2E/calls.log"; c0=$(creates); run; run; run; echo "    업그레이드 뒤 run 3회 새 create=$(( $(creates)-c0 ))"; st 1; st 2
echo "## 업그레이드 뒤의 새 인계 → 자동 회차 1개"; sleep 1.2; PMH --issue 1 --to dev --note after-upgrade; c0=$(creates); run; run; echo "    새 create=$(( $(creates)-c0 ))"; rows 1; st 1
grep -a round_baseline "$E2E"/logs/*.jsonl | head -2 | cut -c1-160 | sed 's/^/    log /'
kill $GHPID
