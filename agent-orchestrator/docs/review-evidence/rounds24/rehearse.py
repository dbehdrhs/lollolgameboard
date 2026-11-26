# 운영 state 사본 + 새 바이너리 + 실제 GitHub(읽기만) + 가짜 rig 리허설. 토큰은 출력하지 않는다.
import json, os, subprocess, sys
R = sys.argv[1]; AO = sys.argv[2]; BIN = os.path.join(AO, 'bin', 'orchestrator.new')
cfg = json.load(open(os.path.join(AO, 'config.json')))
cfg.update(state_dir=os.path.join(R, 'state'), log_dir=os.path.join(R, 'logs'), rig_bin=os.path.join(R, 'fake_rig'),
           write_token_env='', source_session=os.environ['OPENRIG_SESSION_NAME'])
json.dump(cfg, open(os.path.join(R, 'config.json'), 'w'), indent=1)
st = json.load(open(os.path.join(R, 'state', 'state.json')))
rows = {}
for e in st['issues'].values():
    for q in [e.get('qitem_id')] + [r['qitem_id'] for r in e.get('rounds') or []]:
        if q:
            rows.setdefault(q, {'qitemId': q, 'state': 'done', 'destinationSession': e.get('seat'), 'sourceSession': cfg['source_session'], 'closureReason': None})
    if e.get('qitem_id'):
        rows[e['qitem_id']]['state'] = e.get('queue_state') or 'pending'
json.dump(rows, open(os.path.join(R, 'rows.json'), 'w'))
open(os.path.join(R, 'mode'), 'w').write('normal')
with open(os.path.join(R, 'fake_rig'), 'w') as f:
    f.write('#!/bin/sh\nE2E="%s" exec python3 "%s" "$@"\n' % (R, os.path.join(AO, 'docs/review-evidence/e2e/fake_rig.py')))
os.chmod(os.path.join(R, 'fake_rig'), 0o755)
p = subprocess.run(['/mnt/c/Windows/System32/cmd.exe', '/c', 'git credential fill'], input=b'protocol=https\nhost=github.com\n\n', capture_output=True, timeout=60)
cred = dict(l.split('=', 1) for l in p.stdout.decode('utf-8', 'replace').replace('\r', '').splitlines() if '=' in l)
env = dict(os.environ); env['ORCH_GITHUB_TOKEN'] = cred.get('password', '') or sys.exit('no credential')
def O(*a):
    r = subprocess.run([BIN, '-config', os.path.join(R, 'config.json')] + list(a), env=env, capture_output=True, text=True, cwd=R)
    return r.returncode, r.stdout + r.stderr
for i in range(2):
    code, out = O('run', '--once'); print('## run --once #%d exit %d' % (i + 1, code)); print(out.strip())
code, out = O('status'); print('## status exit %d' % code); print(out)
calls = [json.loads(l) for l in open(os.path.join(R, 'calls.log'))] if os.path.exists(os.path.join(R, 'calls.log')) else []
print('## fake rig 호출:', {k: sum(1 for c in calls if c['args'][1] == k) for k in ('create', 'show')})
s2 = json.load(open(os.path.join(R, 'state', 'state.json')))['issues']
print('## state 사본 변화(이벤트 기준선)')
for k, e in sorted(s2.items(), key=lambda x: x[1]['number']):
    print('  #%d %s queue=%s gen=%d rounds=%d event_seen_id=%s event_marked=%s wait=%s' % (e['number'], e['state'], e.get('queue_state'), e['generation'], len(e.get('rounds') or []), e.get('event_seen_id'), e.get('event_marked'), e.get('wait')))
