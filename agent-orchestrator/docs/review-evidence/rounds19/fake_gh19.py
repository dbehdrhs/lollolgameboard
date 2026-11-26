"""#19 검증용 가짜 GitHub(orchestrator와 pm이 상태 공유). 상태 $E2E/gh.json, 고장 $E2E/fault(한 번 쓰고 지움), 시계 지연 $E2E/lag(초).
요청 기록 $E2E/req.log: method path 토큰종류(read/write/pm/none) — 토큰 값은 기록하지 않는다."""
import json,os,sys,time,datetime
from http.server import BaseHTTPRequestHandler,HTTPServer
from urllib.parse import urlparse,parse_qs,unquote
E=os.environ['E2E']; TOK={os.environ['RT']:'read',os.environ['WT']:'write',os.environ['PT']:'pm'}
def load(): return json.load(open(os.path.join(E,'gh.json')))
def save(s): json.dump(s,open(os.path.join(E,'gh.json'),'w'),ensure_ascii=False)
def fault(n):
    p=os.path.join(E,'fault')
    if not os.path.exists(p): return False
    fs=open(p).read().split()
    if n in fs: fs.remove(n); open(p,'w').write('\n'.join(fs)); return True
    return False
def now():
    lag=float(open(os.path.join(E,'lag')).read()) if os.path.exists(os.path.join(E,'lag')) else 0
    return datetime.datetime.fromtimestamp(time.time()-lag,datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
class H(BaseHTTPRequestHandler):
    protocol_version='HTTP/1.1'
    def log_message(self,*a): pass
    def rec(self):
        a=self.headers.get('Authorization','').replace('Bearer ','')
        open(os.path.join(E,'req.log'),'a').write(json.dumps({'m':self.command,'p':self.path.split('?')[0],'tok':TOK.get(a,'none' if not a else 'other')})+'\n')
    def send(self,code,obj):
        b=json.dumps(obj).encode(); self.send_response(code); self.send_header('Content-Type','application/json'); self.send_header('Content-Length',str(len(b))); self.end_headers(); self.wfile.write(b)
    def body(self):
        n=int(self.headers.get('Content-Length') or 0); return json.loads(self.rfile.read(n) or b'null')
    def parts(self):
        u=urlparse(self.path); return [unquote(x) for x in u.path.strip('/').split('/')],parse_qs(u.query)
    def iss(self,i):
        return {**i,'labels':[{'name':l} for l in i['labels']]}
    def do_GET(self):
        self.rec(); p,q=self.parts(); s=load()
        if len(p)==4 and p[3]=='issues':
            lab=q.get('labels',[''])[0].lower()
            return self.send(200,[self.iss(i) for k,i in sorted(s['issues'].items(),key=lambda x:int(x[0])) if i['state']=='open' and (not lab or lab in [l.lower() for l in i['labels']])])
        n=p[4]
        if len(p)==5: return self.send(200,self.iss(s['issues'][n]))
        if p[5]=='comments':
            if fault('comments_500'): return self.send(500,{'message':'boom'})
            since=q.get('since',[''])[0]
            return self.send(200,[c for c in s['comments'].get(n,[]) if not since or c['created_at']>=since])
        self.send(404,{'message':'nf'})
    def do_POST(self):
        self.rec(); p,q=self.parts(); s=load(); b=self.body()
        if len(p)==4 and p[3]=='labels':
            if b['name'].lower() in [x.lower() for x in s['repo_labels']]: return self.send(422,{'message':'Validation Failed','errors':[{'code':'already_exists'}]})
            s['repo_labels'].append(b['name']); save(s); return self.send(201,{'name':b['name']})
        n=p[4]
        if p[5]=='comments':
            s['next_id']+=1; c={'id':s['next_id'],'body':b['body'],'created_at':now()}; s['comments'].setdefault(n,[]).append(c); save(s); return self.send(201,c)
        if p[5]=='labels':
            ls=s['issues'][n]['labels']
            for l in b['labels']:
                if l.lower() not in [x.lower() for x in ls]: ls.append(l)
            save(s); return self.send(200,[{'name':l} for l in ls])
        self.send(404,{'message':'nf'})
    def do_DELETE(self):
        self.rec(); p,q=self.parts(); s=load(); n=p[4]; lab=p[6]
        if fault('remove_label_500'): return self.send(500,{'message':'remove failed'})
        ls=s['issues'][n]['labels']; keep=[x for x in ls if x.lower()!=lab.lower()]
        if len(keep)==len(ls): return self.send(404,{'message':'Label does not exist'})
        s['issues'][n]['labels']=keep; save(s); return self.send(200,[{'name':l} for l in keep])
HTTPServer(('127.0.0.1',int(sys.argv[1])),H).serve_forever()
