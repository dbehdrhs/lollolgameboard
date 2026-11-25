#!/bin/bash
# reviewer e2e: 실제 빌드한 orchestrator + 가짜 GitHub/rig. 실제 큐·GitHub 접근 없음.
S=$(dirname "$0"); export E2E=$S; PORT=18765
cd "$S"; rm -rf state logs rows.json calls.log gh.log mode; echo normal > mode
iss(){ python3 - "$@" <<'P'
import json,sys
out=[]
for spec in sys.argv[1:]:
    n,assg,lab,*pr=spec.split(':')
    d={'number':int(n),'title':f'issue {n}','html_url':f'https://github.example/OWNER/REPO/issues/{n}','body':'body '+n,'updated_at':'2026-11-24T00:00:00Z',
       'labels':[{'name':'READY'}]+([{'name':lab}] if lab else []),'assignees':[{'login':a} for a in assg.split(',') if a],'state':'open'}
    if pr: d['pull_request']={'url':'x'}
    out.append(d)
json.dump(out,open('issues.json','w'))
P
}
cat > config.json <<C
{"repos":["OWNER/REPO"],"github_api":"http://127.0.0.1:$PORT","token_env":"ORCH_GITHUB_TOKEN","assignee_seats":{"gh-dev":"dev@rig","gh-rev":"rev@rig"},
 "source_session":"orch-src@rig","rig_bin":"$S/fake_rig.py","state_dir":"state","log_dir":"logs","github_timeout":"5s","rig_timeout":"2s",
 "max_attempts":3,"backoff_base":"100ms","backoff_max":"200ms","work_timeout":"72h"}
C
python3 fake_gh.py $PORT & GH=$!; sleep 0.5
export ORCH_GITHUB_TOKEN=secret-TOKEN-XYZ
O(){ env -u OPENRIG_SESSION_NAME -u RIGGED_SESSION_NAME ./orch -config config.json "$@"; echo "  [exit $?]"; }
rows(){ python3 -c "import json;r=json.load(open('rows.json'));print('  rows',len(r),sorted(r))" 2>/dev/null || echo '  rows 0'; }
creates(){ grep -c '"create"' calls.log 2>/dev/null; }
st(){ python3 -c "import json;s=json.load(open('state/state.json'));print('  state',{k:(v['state'],v.get('qitem_id'),v.get('attempts'),(v.get('reason') or '')[:60]) for k,v in s['issues'].items()})" 2>/dev/null || ls state; }

echo '## S1 기본: #1 dev P1, #2 담당자 없음, #3 PR, #4 담당자 둘(하나만 매핑), #5 P0+P1 충돌'
iss 1:gh-dev:P1 2::P2 3:gh-dev::pr 4:gh-dev,gh-other: 5:gh-rev:P0 > /dev/null
python3 - <<'P'
import json;d=json.load(open('issues.json'));d[4]['labels'].append({'name':'P1'});json.dump(d,open('issues.json','w'))
P
O run --once; rows; st
python3 -c "import json;r=json.load(open('rows.json'));[print('  row',k,v['priority'],v['destinationSession'],v['sourceSession']) for k,v in r.items()]"
echo '## S2 다시 실행 + 이슈 편집(updated_at·제목 바뀜): 새 row 없어야'
python3 - <<'P'
import json;d=json.load(open('issues.json'));d[0]['updated_at']='2026-11-25T00:00:00Z';d[0]['title']='edited';json.dump(d,open('issues.json','w'))
P
c0=$(creates); O run --once; rows; echo "  new creates $(( $(creates)-c0 ))"
echo '## S3 상태 파일 삭제 후 실행: 같은 --id로만, row 수 그대로'
rm -rf state; c0=$(creates); O run --once; rows; echo "  new creates $(( $(creates)-c0 ))"; grep '"create"' calls.log | tail -1
echo '## S4 응답 유실(commit 후 깨진 출력): #6 dev'
iss 1:gh-dev:P1 6:gh-dev: >/dev/null; echo lost > mode; c0=$(creates); O run --once; echo normal > mode; rows; st; echo "  creates $(( $(creates)-c0 ))"
echo '## S5 시간 초과(commit 후 30초 멈춤, rig_timeout 2s): #7'
iss 1:gh-dev:P1 6:gh-dev: 7:gh-rev: >/dev/null; echo hang > mode; t0=$(date +%s); O run --once; echo "  took $(( $(date +%s)-t0 ))s"; echo normal > mode; rows; st
echo '## S6 데몬 다운(create·show 모두 실패): #8 → failed, retry → 같은 ID'
iss 1:gh-dev:P1 6:gh-dev: 7:gh-rev: 8:gh-dev: >/dev/null; echo down_all > mode; O run --once; st; echo normal > mode
O retry 8; O run --once; rows; st
echo '## S7 동시 실행 2개(hang 모드로 첫 실행을 붙잡음): #9'
iss 1:gh-dev:P1 6:gh-dev: 7:gh-rev: 8:gh-dev: 9:gh-dev: >/dev/null; echo hang > mode
( O run --once > s7a.txt 2>&1 ) & P1=$!; sleep 0.8; O run --once 2>&1 | tail -3; wait $P1; cat s7a.txt | tail -2; echo normal > mode; rows
echo '## S8 관리 좌석 셸에서 source와 다름 → 거절'
OPENRIG_SESSION_NAME=product-reviewer@lollolfc ./orch -config config.json run --once 2>&1 | tail -2; echo "  [exit $?]"
echo '## S9 redispatch: 아직 pending인 row는 거부, done이면 -r1'
O redispatch 1 2>&1 | tail -1
python3 - <<'P'
import json;r=json.load(open('rows.json'));k=[x for x in r if x.endswith('-1')][0];r[k]['state']='done';json.dump(r,open('rows.json','w'))
P
O redispatch 1 2>&1 | tail -1; O run --once; rows
echo '## S10 깨진 상태 파일: 멈추고 덮어쓰지 않음'
cp state/state.json state.bak; printf '{"issues": {broken' > state/state.json; md5a=$(md5sum < state/state.json); O run --once 2>&1 | tail -2; md5b=$(md5sum < state/state.json); [ "$md5a" == "$md5b" ] && echo '  unchanged' || echo '  CHANGED'; cp state.bak state/state.json
echo '## S11 토큰 누출'
echo "  token in logs/state: $(grep -rl 'secret-TOKEN-XYZ' logs state 2>/dev/null | wc -l) files; rig child saw token env: $(grep -c '"token_in_env": true' calls.log); gh auth header: $(head -1 gh.log | python3 -c 'import json,sys;print(json.loads(sys.stdin.read())["auth"])')"
echo '## status'
O status | head -15
kill $GH
