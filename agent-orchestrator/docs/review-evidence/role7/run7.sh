#!/bin/bash
# reviewer 역할 라벨 라우팅 e2e. 인자: 시험할 바이너리 이름. 실제 큐·GitHub 없음.
R=$(dirname "$0"); cd "$R"; B=$1; export E2E=$R/w-$B; rm -rf $E2E; mkdir -p $E2E; cp fake_rig.py $E2E/; echo normal > $E2E/mode; PORT=$2
cat > $E2E/config.json <<C
{"repos":["OWNER/REPO"],"github_api":"http://127.0.0.1:$PORT","token_env":"ORCH_GITHUB_TOKEN","assignee_seats":{"gh-dev":"dev@rig","gh-rev":"rev@rig"},
 "role_label_seats":{"agent:dev":"dev@rig","agent:reviewer":"rev@rig","agent:pm":"pm@rig"},
 "source_session":"orch-src@rig","rig_bin":"$E2E/fake_rig.py","state_dir":"$E2E/state","log_dir":"$E2E/logs","github_timeout":"5s","rig_timeout":"2s","max_attempts":3,"backoff_base":"100ms","backoff_max":"200ms"}
C
iss(){ python3 - "$@" <<'P'
import json,os,sys
out=[]
for spec in sys.argv[1:]:
    n,assg,labs=spec.split('|')
    out.append({'number':int(n),'title':f'i{n}','html_url':'u','body':'b','updated_at':'2026-11-25T00:00:00Z','state':'open',
      'labels':[{'name':l} for l in labs.split(';') if l],'assignees':[{'login':a} for a in assg.split(',') if a]})
json.dump(out,open(os.path.join(os.environ['E2E'],'issues.json'),'w'))
P
}
O(){ env -u OPENRIG_SESSION_NAME -u RIGGED_SESSION_NAME ORCH_GITHUB_TOKEN=x ./$B -config $E2E/config.json "$@"; }
(cd $E2E && python3 ../fake_gh.py $PORT) & G=$!; sleep 0.4
echo "### $B"
# 1 역할만 / 2 역할+같은 좌석 담당 / 3 역할+다른 좌석 담당(충돌) / 4 역할+매핑 없는 담당(무시) / 5 역할 2개 / 6 needs-user+역할 충돌(held 먼저)
# 7 READY 없음 / 8 역할 없음+담당 매핑 / 9 역할 없음+매핑 없는 담당 / 10 대소문자·공백 / 11 가운데 공백 / 12 우선순위 충돌 / 13 같은 역할 대소문자 둘 / 14 needs-user(나중에 뗌)
iss '1||READY;agent:dev' '2|gh-dev|READY;agent:dev' '3|gh-dev|READY;agent:reviewer' '4|someone|READY;agent:pm' '5||READY;agent:dev;agent:pm' \
    '6|gh-dev|READY;agent:reviewer;needs-user' '7||agent:dev' '8|gh-rev|READY' '9|someone|READY' '10|| ready ;AGENT:Reviewer ;p1' '11||READY;agent: dev' \
    '12||READY;agent:dev;P0;P1' '13||READY;agent:dev;Agent:Dev' '14||READY;agent:pm;Needs-User'
O run --once --dry-run 2>&1 | grep -vE '^[0-9T:Z-]+ (info|warn)' 
echo '-- run 1'; O run --once 2>&1 | tail -1; python3 -c "import json;r=json.load(open('$E2E/rows.json'));print(' rows',sorted((v['qitemId'][-3:],v['destinationSession'],v['priority']) for v in r.values()))"
O status | awk '{print "  "$1,$2,$3,$4}' | head -16
echo '-- needs-user 뗌(#14), 배정된 #1에 역할 변경+needs-user, #2에 역할 2개'
python3 - <<'P'
import json,os;p=os.path.join(os.environ['E2E'],'issues.json');d=json.load(open(p))
for x in d:
    if x['number']==14: x['labels']=[{'name':'READY'},{'name':'agent:pm'}]
    if x['number']==1: x['labels']=[{'name':'READY'},{'name':'agent:reviewer'},{'name':'needs-user'}]
    if x['number']==2: x['labels']=[{'name':'READY'},{'name':'agent:dev'},{'name':'agent:pm'}]
json.dump(d,open(p,'w'))
P
c0=$(grep -c '"create"' $E2E/calls.log); O run --once 2>&1 | tail -1; echo "  new creates $(( $(grep -c '"create"' $E2E/calls.log)-c0 ))"
O run --once >/dev/null 2>&1; echo "  creates after another run $(( $(grep -c '"create"' $E2E/calls.log)-c0 ))"; O status | grep -E '#1 |#2 |#14 ' | awk '{print "  "$1,$2,$3,$5}'
kill $G
