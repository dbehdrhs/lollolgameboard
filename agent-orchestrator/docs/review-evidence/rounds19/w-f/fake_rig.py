#!/usr/bin/env python3
"""가짜 rig: 행은 $E2E/rows.json에. 모드는 $E2E/mode(create에만 적용): normal | lost | hang | down | down_all"""
import json,os,sys,time
E=os.environ['E2E']; db=os.path.join(E,'rows.json'); a=sys.argv[1:]
rows=json.load(open(db)) if os.path.exists(db) else {}
mode=open(os.path.join(E,'mode')).read().strip() if os.path.exists(os.path.join(E,'mode')) else 'normal'
with open(os.path.join(E,'calls.log'),'a') as f: f.write(json.dumps({'args':a[:2]+[x for x in a if x.startswith('qitem')][:1],'mode':mode,'token_in_env':'ORCH_GITHUB_TOKEN' in os.environ,'seat':os.environ.get('OPENRIG_SESSION_NAME')})+'\n')
def save(): json.dump(rows,open(db,'w'))
if a[:2]==['queue','show']:
    if mode=='down_all': print('connect ECONNREFUSED'); sys.exit(1)
    q=a[2]
    if q in rows: print(json.dumps(rows[q])); sys.exit(0)
    print(json.dumps({'error':'qitem_not_found','hint':'x'})); sys.exit(1)
if a[:2]==['queue','create']:
    if mode in ('down','down_all'): print('connect ECONNREFUSED 127.0.0.1'); sys.exit(1)
    g=lambda k:a[a.index(k)+1] if k in a else None
    q=g('--id'); body=sys.stdin.read()
    if q in rows:
        r=rows[q]
        if r['destinationSession']!=g('--destination') or r['sourceSession']!=g('--source'):
            print(json.dumps({'error':'qitem_id_reuse'})); sys.exit(1)
    else:
        rows[q]={'qitemId':q,'state':'pending','destinationSession':g('--destination'),'sourceSession':g('--source'),'priority':g('--priority'),'closureReason':None,'body':body,'summary':g('--summary')}
        save()
    if mode=='lost': print('{"qitemId": "trunc'); sys.exit(1)
    if mode=='hang': time.sleep(30)
    print(json.dumps(rows[q])); sys.exit(0)
print('unexpected',a); sys.exit(3)
