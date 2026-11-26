#!/bin/bash
# D. failed 회차 retry, 시계 차이(GitHub created_at이 로컬보다 늦게 찍힘 = 로컬 시계가 앞섬), 도입 기준선(옛 state 업그레이드)
source "$(dirname "$0")/lib.sh"; setup d 18835; gh_init '1|READY;agent:dev' '2|READY;agent:dev' '3|READY;agent:dev'; start_gh
step(){ echo "## $*"; }
run; sleep 1.2
step "#1 rig 다운으로 회차 failed → retry → 같은 ID 1개"; setrow $(cur 1) done; PMH --issue 1 --to reviewer --note a; echo down > "$E2E/mode"; run; echo normal > "$E2E/mode"; O retry 1 2>&1 | tail -1 | sed 's/^/    /'; run; run; rows 1
for LAG in 0.5 30 300; do
  n=$([ $LAG = 0.5 ] && echo 2 || ([ $LAG = 30 ] && echo 3 || echo 4))
  [ $n = 4 ] && { python3 - <<'P'
import json,os;p=os.path.join(os.environ['E2E'],'gh.json');s=json.load(open(p));s['issues']['4']={**s['issues']['2'],'number':4,'html_url':'https://github.com/OWNER/REPO/issues/4','labels':['READY','agent:dev']};json.dump(s,open(p,'w'))
P
run; }
  q=$(cur $n); setrow $q done
  step "#$n 로컬 시계가 GitHub보다 ${LAG}초 앞섬: 배정 몇 초 뒤 인계"; echo $LAG > "$E2E/lag"; sleep 2; PMH --issue $n --to reviewer --note "skew $LAG"; echo 0 > "$E2E/lag"; run; run; rows $n; st $n
  O status --issue $n --json | python3 -c "import json,sys;d=json.load(sys.stdin)[0];print('    dispatched_at',d.get('dispatched_at','')[:19] if d['rounds'][-1]['n']==1 else '-')"
done
kill $GHPID
kill $GHPID 2>/dev/null; true
