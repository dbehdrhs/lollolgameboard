#!/bin/bash
# 인계 뒤 흐름: 운영 bin/orchestrator·bin/pm 복사본, 임시 state, 가짜 GitHub(상태 공유)·가짜 rig. 실제 큐·GitHub·운영 state 없음.
H=$(cd "$(dirname "$0")" && pwd); export E2E=$H/w-orch; rm -rf "$E2E"; mkdir -p "$E2E"
cp "$H/../../../bin/orchestrator" "$H/../../../bin/pm" "$H/../e2e/fake_rig.py" "$E2E/"; echo normal > "$E2E/mode"
echo "orchestrator sha256 $(sha256sum "$E2E/orchestrator"|cut -c1-16)  pm $(sha256sum "$E2E/pm"|cut -c1-16)"
export EXPECT_TOKEN=ghp_FAKEreviewTOKEN_9f3k2xQ FOREIGN_PORT=18822; P=18821
cat > "$E2E/config.json" <<C
{"repos":["OWNER/REPO"],"github_api":"http://127.0.0.1:$P","token_env":"ORCH_GITHUB_TOKEN","assignee_seats":{},
 "role_label_seats":{"agent:dev":"dev@rig","agent:reviewer":"rev@rig","agent:pm":"pm@rig"},
 "source_session":"orch-src@rig","rig_bin":"$E2E/fake_rig.py","state_dir":"$E2E/state","log_dir":"$E2E/logs","github_timeout":"5s","rig_timeout":"2s","max_attempts":3,"backoff_base":"100ms","backoff_max":"200ms"}
C
python3 - <<'P'
import json,os
L=lambda *a:[{'name':x} for x in a]
iss={'1':L('READY','agent:dev','P1'),'2':L('READY','agent:dev','agent:reviewer','P1')}
iss={k:{'number':int(k),'title':f'i{k}','body':'b','state':'open','html_url':'u','updated_at':'2026-11-25T00:00:00Z','assignees':[],'labels':v} for k,v in iss.items()}
json.dump({'issues':iss,'comments':{}},open(os.path.join(os.environ['E2E'],'gh.json'),'w'))
P
python3 "$H/fake_gh_h.py" $P & G=$!; sleep 0.5
O(){ (cd "$E2E" && env -u OPENRIG_SESSION_NAME -u RIGGED_SESSION_NAME ORCH_GITHUB_TOKEN=x ./orchestrator -config "$E2E/config.json" "$@"); }
PM(){ (cd "$E2E" && env -u OPENRIG_SESSION_NAME -u RIGGED_SESSION_NAME GITHUB_PM_TOKEN=$EXPECT_TOKEN ./pm handoff --repo OWNER/REPO --api http://127.0.0.1:$P "$@") 2>&1 | sed 's/^/    pm: /'; }
creates(){ grep -c '"create"' "$E2E/calls.log" 2>/dev/null || echo 0; }
rows(){ python3 -c "import json;r=json.load(open('$E2E/rows.json'));[print('    row',k[-12:],v['destinationSession'],v['state']) for k,v in sorted(r.items())]"; }
setrow(){ python3 - "$1" "$2" <<'P'
import json,os,sys;p=os.path.join(os.environ['E2E'],'rows.json');r=json.load(open(p))
for k,v in r.items():
    if k.endswith(sys.argv[1]): v['state']=sys.argv[2]
json.dump(r,open(p,'w'))
P
}
st(){ O status 2>&1 | grep -E "#$1 " | awk '{print "    status",$1,$2,$3,$5,$7,$9,$10,$11,$12}'; }
labels(){ python3 -c "import json;print('    labels#$1',[l['name'] for l in json.load(open('$E2E/gh.json'))['issues']['$1']['labels']])"; }

echo "## A. 중간 상태(역할 2개)는 배정하지 않는다: #2는 처음부터 agent:dev+agent:reviewer"
O run --once >/dev/null 2>&1; echo "    creates=$(creates)"; st 1; st 2
echo "## B. #1 dev에 배정된 상태(row pending)에서 인계 dev→reviewer. 라벨 제거를 실패시켜 역할 2개로 멈춤"
echo del_label_500 > "$E2E/fault"; PM --issue 1 --to reviewer --note "구현 끝. 남은 일: 독립 검증" --apply; labels 1
c0=$(creates); O run --once >/dev/null 2>&1; echo "    run 뒤 새 create=$(( $(creates)-c0 ))"; st 1
echo "    redispatch(이전 row pending=열림):"; O redispatch 1 2>&1 | sed 's/^/      /'; echo "      exit=${PIPESTATUS[0]}"
echo "## C. 인계 재실행으로 라벨 완료 → 그래도 열린 row가 있으면 자동 재배정 없음, redispatch 거부"
PM --issue 1 --to reviewer --note "구현 끝. 남은 일: 독립 검증" --apply; labels 1
c0=$(creates); O run --once >/dev/null 2>&1; echo "    run 뒤 새 create=$(( $(creates)-c0 ))"
for s in in-progress parked blocked; do setrow -1 $s; O run --once >/dev/null 2>&1; O redispatch 1 >"$E2E/o" 2>&1; echo "    row=$s → redispatch exit=$? $(cut -c1-110 "$E2E/o")"; done
echo "## D. 이전 row가 terminal(done)이 된 뒤 redispatch → 새 좌석(rev)에 1번만"
setrow -1 done; O run --once >/dev/null 2>&1; st 1
O redispatch 1 2>&1 | sed 's/^/    /'
c0=$(creates); O run --once >/dev/null 2>&1; O run --once >/dev/null 2>&1; O run --once >/dev/null 2>&1; echo "    run 3회 뒤 새 create=$(( $(creates)-c0 ))"; rows; st 1
echo "    redispatch 다시(새 row pending):"; O redispatch 1 >"$E2E/o" 2>&1; echo "      exit=$? $(cut -c1-120 "$E2E/o")"
echo "## E. 중간 상태에서 redispatch: 새 row(r1)를 done, 라벨을 역할 2개로 만든 뒤 redispatch → run"
setrow -r1 done; O run --once >/dev/null 2>&1
python3 - <<'P'
import json,os;p=os.path.join(os.environ['E2E'],'gh.json');s=json.load(open(p));s['issues']['1']['labels'].append({'name':'agent:pm'});json.dump(s,open(p,'w'))
P
labels 1; O redispatch 1 2>&1 | sed 's/^/    /'; c0=$(creates); O run --once >/dev/null 2>&1; echo "    run 뒤 새 create=$(( $(creates)-c0 ))"; st 1
echo "    역할 하나(agent:pm)로 고친 뒤:"; python3 - <<'P'
import json,os;p=os.path.join(os.environ['E2E'],'gh.json');s=json.load(open(p));s['issues']['1']['labels']=[x for x in s['issues']['1']['labels'] if x['name']!='agent:reviewer'];json.dump(s,open(p,'w'))
P
c0=$(creates); O run --once >/dev/null 2>&1; O run --once >/dev/null 2>&1; echo "    run 2회 뒤 새 create=$(( $(creates)-c0 ))"; rows; st 1
echo "## 가짜 rig 호출의 좌석 환경변수(실제 큐로 새지 않음)"; python3 -c "import json,collections;print('   ',collections.Counter((json.loads(l)['args'][1],json.loads(l)['seat'],json.loads(l)['token_in_env']) for l in open('$E2E/calls.log')))"
kill $G
