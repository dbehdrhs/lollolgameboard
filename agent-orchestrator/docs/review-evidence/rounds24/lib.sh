# #24 시나리오 공통: 가짜 GitHub(사건 포함) + 가짜 rig + 임시 state. 실제 GitHub·큐·운영 state는 쓰지 않는다.
# 실행 파일은 복사하지 않고 경로로 실행한다(이 폴더에 바이너리를 두지 않는다).
#   ORCH_BIN  검증할 orchestrator (기본: bin/orchestrator.new)
#   PM_BIN    pm 도구 (기본: bin/pm)
#   WROOT     작업 폴더 상위(기본: mktemp -d)
#   NO_WRITE  값이 있으면 쓰기 토큰 없이(운영처럼 READY→progress 동기화 꺼짐) 돈다
H=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
AO=$(cd "$H/../../.." && pwd)
ORCH_BIN=${ORCH_BIN:-$AO/bin/orchestrator.new}; PM_BIN=${PM_BIN:-$AO/bin/pm}; WROOT=${WROOT:-$(mktemp -d)}
export RT=rt_FAKE_read_7Qz WT=wt_FAKE_write_9Kp PT=pt_FAKE_pm_3Lm
setup(){ export W=$WROOT/w-$1; P=$2; rm -rf "$W"; mkdir -p "$W"; echo normal > "$W/mode"
  cat > "$W/config.json" <<C
{"repos":["OWNER/REPO"],"github_api":"http://127.0.0.1:$P","token_env":"ORCH_GITHUB_TOKEN","write_token_env":"ORCH_GITHUB_WRITE_TOKEN","assignee_seats":{},
 "role_label_seats":{"agent:dev":"dev@rig","agent:reviewer":"rev@rig","agent:pm":"pm@rig"},
 "source_session":"orch-src@rig","rig_bin":"$W/fake_rig","state_dir":"$W/state","log_dir":"$W/logs","github_timeout":"5s","rig_timeout":"2s","max_attempts":3,"backoff_base":"100ms","backoff_max":"200ms"}
C
  if [ -n "$NO_WRITE" ]; then python3 -c "import json,sys;p=sys.argv[1];c=json.load(open(p));c.pop('write_token_env',None);json.dump(c,open(p,'w'))" "$W/config.json"; fi
  printf '#!/bin/sh\nE2E="%s" exec python3 "%s" "$@"\n' "$W" "$H/../e2e/fake_rig.py" > "$W/fake_rig"; chmod +x "$W/fake_rig"
  echo "쓰기 토큰: ${NO_WRITE:+없음(NO_WRITE)}${NO_WRITE:-있음}"; echo "orchestrator $(sha256sum "$ORCH_BIN"|cut -c1-12) ($ORCH_BIN)  pm $(sha256sum "$PM_BIN"|cut -c1-12)"
}
gh_init(){ python3 - "$@" <<'P'
import json,os,sys,time,datetime
s={'issues':{},'comments':{},'events':{},'hidden_c':[],'hidden_e':[],'repo_labels':['READY','agent:dev','agent:reviewer','agent:pm','P1','needs-user'],'next_cid':7000000000,'next_eid':100,'clock':int(time.time())}
def tick():
    s['clock']+=1; return datetime.datetime.fromtimestamp(s['clock'],datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
for spec in sys.argv[1:]:
    n,labs=spec.split('|'); ls=[l for l in labs.split(';') if l]
    s['issues'][n]={'number':int(n),'title':f'i{n}','body':'b','state':'open','html_url':f'https://github.com/OWNER/REPO/issues/{n}','updated_at':'2026-11-25T00:00:00Z','assignees':[],'labels':ls}
    for l in ls: s['next_eid']+=1; s['events'].setdefault(n,[]).append({'id':s['next_eid'],'event':'labeled','label':{'name':l},'created_at':tick()})
    s['issues'][n]['updated_at']=datetime.datetime.fromtimestamp(s['clock'],datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
json.dump(s,open(os.path.join(os.environ['W'],'gh.json'),'w'))
P
}
start_gh(){ python3 "$H/fake_gh24.py" $P & GHPID=$!; sleep 0.5; }
O(){ (cd "$W" && env -u OPENRIG_SESSION_NAME -u RIGGED_SESSION_NAME ORCH_GITHUB_TOKEN=$RT ORCH_GITHUB_WRITE_TOKEN=$WT "$ORCH_BIN" -config "$W/config.json" "$@"); }
# 폴링은 5분 간격이다: 폴링 전에 가짜 GitHub 시계를 61초 넘긴다(신호 묶음 유예 60초 밖).
# 한 묶음 안의 폴링(사람이 라벨·댓글을 바꾸는 도중의 폴링)은 run_now 로 한다.
run(){ _gh gap 61; O run --once >"$W/run.out" 2>&1; }
run_now(){ O run --once >"$W/run.out" 2>&1; }
PMH(){ (cd "$W" && env -u OPENRIG_SESSION_NAME -u RIGGED_SESSION_NAME GITHUB_PM_TOKEN=$PT "$PM_BIN" handoff --repo OWNER/REPO --api http://127.0.0.1:$P --apply "$@") >"$W/pm.out" 2>&1; echo "    pm handoff $*"; }
_gh(){ python3 - "$@" <<'P'
import json,os,sys,time,datetime
p=os.path.join(os.environ['W'],'gh.json'); s=json.load(open(p)); a=sys.argv[1:]
def tick():
    s['clock']=max(s['clock']+1,int(time.time())); return datetime.datetime.fromtimestamp(s['clock'],datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
if a[0]=='setlab':   # 사람이 GitHub 화면에서 라벨을 고친다: 바뀐 만큼 사건을 남긴다
    n=a[1]; new=[l for l in a[2].split(';') if l]; old=s['issues'][n]['labels']
    for l in old:
        if l.lower() not in [x.lower() for x in new]: s['next_eid']+=1; s['events'].setdefault(n,[]).append({'id':s['next_eid'],'event':'unlabeled','label':{'name':l},'created_at':tick()})
    for l in new:
        if l.lower() not in [x.lower() for x in old]: s['next_eid']+=1; s['events'].setdefault(n,[]).append({'id':s['next_eid'],'event':'labeled','label':{'name':l},'created_at':tick()})
    s['issues'][n]['labels']=new; s['issues'][n]['updated_at']=datetime.datetime.fromtimestamp(s['clock'],datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
elif a[0]=='say':
    s['next_cid']+=1; t=tick(); s['comments'].setdefault(a[1],[]).append({'id':s['next_cid'],'body':a[2],'created_at':t}); s['issues'][a[1]]['updated_at']=t; print(s['next_cid'])
elif a[0]=='gap': s['clock']+=int(a[1])
elif a[0]=='hide': s['hidden_'+a[1]].append(int(a[2]))
elif a[0]=='unhide': s['hidden_'+a[1]].remove(int(a[2]))
elif a[0]=='lastev':   # n kind label → 가장 최근 사건 ID
    print(max([e['id'] for e in s['events'].get(a[1],[]) if e['event']==a[2] and e['label']['name'].lower()==a[3].lower()] or [0]))
elif a[0]=='lastc': print(max([c['id'] for c in s['comments'].get(a[1],[])] or [0]))
elif a[0]=='labels': print('    labels#'+a[1],s['issues'][a[1]]['labels'])
json.dump(s,open(p,'w'))
P
}
setlab(){ _gh setlab "$1" "$2"; }
say(){ _gh say "$1" "$2"; }
hide(){ _gh hide "$1" "$2"; }; unhide(){ _gh unhide "$1" "$2"; }
lastev(){ _gh lastev "$1" "$2" "$3"; }; lastc(){ _gh lastc "$1"; }
labels(){ _gh labels "$1"; }
fault(){ echo "$1" >> "$W/fault"; }
cur(){ O status --issue $1 --json 2>/dev/null | python3 -c "import json,sys;d=json.load(sys.stdin);d=d[0] if isinstance(d,list) else d;print(d.get('qitem_id') or '')"; }
setrow(){ python3 - "$1" "$2" <<'P'
import json,os,sys;p=os.path.join(os.environ['W'],'rows.json');r=json.load(open(p));r[sys.argv[1]]['state']=sys.argv[2];json.dump(r,open(p,'w'))
P
}
claim_done(){ local q; q=$(cur $1); setrow $q in-progress; run; setrow $q done; run; }
nrows(){ python3 - "$1" <<'P'
import json,os,sys
p=os.path.join(os.environ['W'],'rows.json'); r=json.load(open(p)) if os.path.exists(p) else {}
print(len([k for k in r if k.split('-gh-owner-repo-')[1].split('-')[1]==sys.argv[1]]))
P
}
rows(){ python3 - "$1" <<'P'
import json,os,sys
p=os.path.join(os.environ['W'],'rows.json'); r=json.load(open(p)) if os.path.exists(p) else {}; n=sys.argv[1]
ks=[k for k in r if k.split('-gh-owner-repo-')[1].split('-')[1]==n]
print(f'    rows#{n} ({len(ks)}):',', '.join(f"{k.split('-'+n,1)[1] or '(base)'}→{r[k]['destinationSession'].split('@')[0]}:{r[k]['state']}" for k in ks))
P
}
st(){ O status --issue $1 --json 2>/dev/null | python3 -c "
import json,sys;d=json.load(sys.stdin)[0];r=(d.get('rounds') or [{}])[-1]
print('    status #%s %s round=%s via=%s seat=%s queue=%s wait=%s'%(d['number'],d['state'],r.get('n'),r.get('via'),d.get('seat'),d.get('queue_state'),d.get('wait') or d.get('reason') or '-'))"; }
creates(){ local c; c=$(grep -c '"create"' "$W/calls.log" 2>/dev/null); echo ${c:-0}; }
check(){ # check 이름 기대 실제
  if [ "$2" = "$3" ]; then echo "    [OK] $1: $3 (기대 $2)"; else echo "    [FAIL] $1: $3 (기대 $2)"; FAILS=$((FAILS+1)); fi; }
FAILS=0
