"""상태 있는 가짜 GitHub(인계 검증용). 상태 $E2E/gh.json, 고장 주입 $E2E/fault(줄마다 하나, 한 번 쓰고 지움).
고장: comment_lost(저장 후 502) comment_drop(저장 후 응답 없이 끊음) add_label_500 del_label_500 list_comments_500 foreign_link redirect_issue
요청 기록 $E2E/req.log(method path auth유무 — 토큰 값은 기록하지 않고 일치 여부만)."""
import json,os,sys
from http.server import BaseHTTPRequestHandler,HTTPServer
from urllib.parse import urlparse,parse_qs,unquote
E=os.environ['E2E']; TOK=os.environ.get('EXPECT_TOKEN','')
def load(): return json.load(open(os.path.join(E,'gh.json')))
def save(s): json.dump(s,open(os.path.join(E,'gh.json'),'w'),ensure_ascii=False)
def fault(name):
    p=os.path.join(E,'fault')
    if not os.path.exists(p): return False
    fs=open(p).read().split()
    if name in fs:
        fs.remove(name); open(p,'w').write('\n'.join(fs)); return True
    return False
class H(BaseHTTPRequestHandler):
    protocol_version='HTTP/1.1'
    def log_message(self,*a): pass
    def rec(self):
        a=self.headers.get('Authorization','')
        open(os.path.join(E,'req.log'),'a').write(json.dumps({'m':self.command,'p':self.path,'auth':('ok' if TOK and a=='Bearer '+TOK else ('none' if not a else 'other'))})+'\n')
    def send(self,code,obj,hdr=None):
        b=json.dumps(obj).encode(); self.send_response(code); self.send_header('Content-Type','application/json'); self.send_header('Content-Length',str(len(b)))
        for k,v in (hdr or {}).items(): self.send_header(k,v)
        self.end_headers(); self.wfile.write(b)
    def body(self):
        n=int(self.headers.get('Content-Length') or 0); return json.loads(self.rfile.read(n) or b'null')
    def parts(self):
        u=urlparse(self.path); return u,[unquote(x) for x in u.path.strip('/').split('/')],parse_qs(u.query)
    def do_GET(self):
        self.rec(); u,p,q=self.parts(); s=load()
        if len(p)==4 and p[3]=='issues':   # 목록(orchestrator)
            return self.send(200,[s['issues'][k] for k in sorted(s['issues'],key=int)])
        n=p[4]
        if len(p)==5:
            if fault('redirect_issue'):
                self.send_response(307); self.send_header('Location',f'http://localhost:{os.environ["FOREIGN_PORT"]}{u.path}'); self.send_header('Content-Length','0'); self.end_headers(); return
            return self.send(200,s['issues'][n])
        if p[5]=='comments':
            if fault('list_comments_500'): return self.send(500,{'message':'boom'})
            per=int(q.get('per_page',['30'])[0]); page=int(q.get('page',['1'])[0]); cs=s['comments'].get(n,[])
            h={}
            if page*per<len(cs):
                host=f'127.0.0.1:{os.environ["FOREIGN_PORT"]}' if fault('foreign_link') else f'127.0.0.1:{self.server.server_port}'
                h['Link']=f'<http://{host}{u.path}?per_page={per}&page={page+1}>; rel="next", <http://x/last>; rel="last"'
            return self.send(200,cs[(page-1)*per:page*per],h)
        self.send(404,{'message':'nf'})
    def do_POST(self):
        self.rec(); u,p,q=self.parts(); s=load(); n=p[4]; b=self.body()
        if p[5]=='comments':
            cs=s['comments'].setdefault(n,[]); cs.append({'id':1000+len(cs),'body':b['body']}); save(s)
            if fault('comment_lost'): return self.send(502,{'message':'Bad Gateway'})
            if fault('comment_drop'): self.close_connection=True; self.wfile.flush(); self.connection.close(); return
            return self.send(201,cs[-1])
        if p[5]=='labels':
            if fault('add_label_500'): return self.send(500,{'message':'label add failed'})
            ls=s['issues'][n]['labels']
            for l in b['labels']:
                if l not in [x['name'] for x in ls]: ls.append({'name':l})
            save(s); return self.send(200,ls)
        self.send(404,{'message':'nf'})
    def do_DELETE(self):
        self.rec(); u,p,q=self.parts(); s=load(); n=p[4]; lab=p[6]
        if fault('del_label_500'): return self.send(500,{'message':'label delete failed'})
        ls=s['issues'][n]['labels']; keep=[x for x in ls if x['name']!=lab]
        if len(keep)==len(ls): return self.send(404,{'message':'Label does not exist'})
        s['issues'][n]['labels']=keep; save(s); return self.send(200,keep)
HTTPServer(('127.0.0.1',int(sys.argv[1])),H).serve_forever()
