# 공통: 운영 bin 복사본 + 가짜 GitHub/rig + 임시 state. 실제 GitHub·큐·운영 state 없음.
H=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
export RT=rt_FAKE_read_7Qz WT=wt_FAKE_write_9Kp PT=pt_FAKE_pm_3Lm
setup(){ export E2E=$H/w-$1; P=$2; rm -rf "$E2E"; mkdir -p "$E2E"
  cp "$H/../../../bin/${ORCH_BIN:-orchestrator}" "$E2E/orchestrator"; cp "$H/../../../bin/pm" "$H/../e2e/fake_rig.py" "$E2E/"; echo normal > "$E2E/mode"
  cat > "$E2E/config.json" <<C
{"repos":["OWNER/REPO"],"github_api":"http://127.0.0.1:$P","token_env":"ORCH_GITHUB_TOKEN","write_token_env":"ORCH_GITHUB_WRITE_TOKEN","assignee_seats":{},
 "role_label_seats":{"agent:dev":"dev@rig","agent:reviewer":"rev@rig","agent:pm":"pm@rig"},
 "source_session":"orch-src@rig","rig_bin":"$E2E/fake_rig.py","state_dir":"$E2E/state","log_dir":"$E2E/logs","github_timeout":"5s","rig_timeout":"2s","max_attempts":3,"backoff_base":"100ms","backoff_max":"200ms"}
C
}
gh_init(){ python3 - "$@" <<'P'
import json,os,sys
iss={}
for spec in sys.argv[1:]:
    n,labs=spec.split('|'); iss[n]={'number':int(n),'title':f'i{n}','body':'b','state':'open','html_url':f'https://github.com/OWNER/REPO/issues/{n}','updated_at':'2026-11-25T00:00:00Z','assignees':[],'labels':[l for l in labs.split(';') if l]}
json.dump({'issues':iss,'comments':{},'repo_labels':['READY','agent:dev','agent:reviewer','agent:pm','P1','needs-user'],'next_id':7000000000},open(os.path.join(os.environ['E2E'],'gh.json'),'w'))
P
}
start_gh(){ python3 "$H/fake_gh19.py" $P & GHPID=$!; sleep 0.5; }
O(){ (cd "$E2E" && env -u OPENRIG_SESSION_NAME -u RIGGED_SESSION_NAME ORCH_GITHUB_TOKEN=$RT ORCH_GITHUB_WRITE_TOKEN=$WT ./orchestrator -config "$E2E/config.json" "$@"); }
run(){ O run --once >"$E2E/run.out" 2>&1; }
PMH(){ (cd "$E2E" && env -u OPENRIG_SESSION_NAME -u RIGGED_SESSION_NAME GITHUB_PM_TOKEN=$PT ./pm handoff --repo OWNER/REPO --api http://127.0.0.1:$P --apply "$@") >"$E2E/pm.out" 2>&1; echo "    pm handoff $*: $(tr '\n' ' ' < "$E2E/pm.out" | cut -c1-120)"; }
comment(){ python3 - "$1" "$2" <<'P'
import json,os,sys,datetime
p=os.path.join(os.environ['E2E'],'gh.json'); s=json.load(open(p)); s['next_id']+=1
s['comments'].setdefault(sys.argv[1],[]).append({'id':s['next_id'],'body':sys.argv[2],'created_at':datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}); json.dump(s,open(p,'w'))
P
}
labels(){ python3 -c "import json;print('    labels#$1',json.load(open('$E2E/gh.json'))['issues']['$1']['labels'])"; }
setlab(){ python3 - "$1" "$2" <<'P'
import json,os,sys
p=os.path.join(os.environ['E2E'],'gh.json'); s=json.load(open(p)); s['issues'][sys.argv[1]]['labels']=[l for l in sys.argv[2].split(';') if l]; json.dump(s,open(p,'w'))
P
}
setiss(){ python3 - "$1" "$2" "$3" <<'P'
import json,os,sys
p=os.path.join(os.environ['E2E'],'gh.json'); s=json.load(open(p)); s['issues'][sys.argv[1]][sys.argv[2]]=sys.argv[3]; json.dump(s,open(p,'w'))
P
}
cur(){ O status --issue $1 --json 2>/dev/null | python3 -c "import json,sys;d=json.load(sys.stdin);d=d[0] if isinstance(d,list) else d;print(d.get('qitem_id') or d.get('QitemID') or '')"; }
setrow(){ python3 - "$1" "$2" <<'P'
import json,os,sys;p=os.path.join(os.environ['E2E'],'rows.json');r=json.load(open(p));r[sys.argv[1]]['state']=sys.argv[2];json.dump(r,open(p,'w'))
P
}
rows(){ python3 - "$1" <<'P'
import json,os,sys
r=json.load(open(os.path.join(os.environ['E2E'],'rows.json'))); n=sys.argv[1]
ks=[k for k in r if k.split('-gh-owner-repo-')[1].split('-')[1]==n]
print(f'    rows#{n} ({len(ks)}):',', '.join(f"{k.split(chr(45)+n,1)[1] or '(base)'}→{r[k][chr(100)+'estinationSession'].split('@')[0]}:{r[k]['state']}" for k in ks))
P
}
st(){ O status 2>&1 | grep -aE "#$1 " | sed 's/  */ /g' | cut -c1-230 | sed 's/^/    status /'; }
creates(){ local c; c=$(grep -c '"create"' "$E2E/calls.log" 2>/dev/null); echo ${c:-0}; }
