"""(리뷰 사본) $W/reverse 가 있으면 사건을 최신→과거 순서로 준다. $W/stale.json {번호: 라벨목록}이 있으면 이슈 목록만 그 라벨로 보인다(목록 조회와 사건 조회 사이의 경합 모사). $W/get_override.json {번호: "404"|"closed"}이면 단건 GET만 그렇게 답한다. 그 밖은 fake_gh24.py와 같다.
#24 검증용 가짜 GitHub. 상태 $W/gh.json(이슈·댓글·사건·서버 시계), 고장 $W/fault(한 번 쓰고 지움).
- 라벨이 바뀔 때마다(orchestrator 라벨 동기화, pm, 사람 setlab) labeled/unlabeled 사건을 남긴다.
- 서버 시각은 항목마다 1초 이상 늘어난다(같은 초 충돌 없음). 로컬 시계와 무관.
- 사건 ID(100부터)와 댓글 ID(7000000000부터)는 서로 다른 번호 공간이다.
- /issues/N/events 는 한 페이지 2개로 나눠 Link rel=next 를 준다. fault events_page2_500 이면 2페이지가 500.
- 라벨·댓글이 바뀌면 이슈 updated_at도 그 서버 시각으로 바뀐다.
- hidden_c / hidden_e 에 든 ID는 아직 안 보인다(API 지연 흉내).
요청 기록 $W/req.log: method path 토큰종류(read/write/pm/none). 토큰 값은 기록하지 않는다."""
import json,os,sys,time,datetime
from http.server import BaseHTTPRequestHandler,HTTPServer
from urllib.parse import urlparse,parse_qs,unquote
W=os.environ['W']; TOK={os.environ['RT']:'read',os.environ['WT']:'write',os.environ['PT']:'pm'}
def load(): return json.load(open(os.path.join(W,'gh.json')))
def save(s): json.dump(s,open(os.path.join(W,'gh.json'),'w'),ensure_ascii=False)
def fault(n):
    p=os.path.join(W,'fault')
    if not os.path.exists(p): return False
    fs=open(p).read().split()
    if n in fs: fs.remove(n); open(p,'w').write('\n'.join(fs)); return True
    return False
def tick(s):
    s['clock']=max(s['clock']+1,int(time.time())); return datetime.datetime.fromtimestamp(s['clock'],datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
def ev(s,n,kind,label):
    t=tick(s); s['next_eid']+=1; s['events'].setdefault(n,[]).append({'id':s['next_eid'],'event':kind,'label':{'name':label},'created_at':t}); s['issues'][n]['updated_at']=t
class H(BaseHTTPRequestHandler):
    protocol_version='HTTP/1.1'
    def log_message(self,*a): pass
    def rec(self):
        a=self.headers.get('Authorization','').replace('Bearer ','')
        open(os.path.join(W,'req.log'),'a').write(json.dumps({'m':self.command,'p':self.path.split('?')[0],'tok':TOK.get(a,'none' if not a else 'other')})+'\n')
    def send(self,code,obj,link=None):
        b=json.dumps(obj).encode(); self.send_response(code); self.send_header('Content-Type','application/json'); self.send_header('Content-Length',str(len(b)))
        if link: self.send_header('Link',link)
        self.end_headers(); self.wfile.write(b)
    def body(self):
        n=int(self.headers.get('Content-Length') or 0); return json.loads(self.rfile.read(n) or b'null')
    def parts(self):
        u=urlparse(self.path); return [unquote(x) for x in u.path.strip('/').split('/')],parse_qs(u.query)
    def iss(self,i): return {**i,'labels':[{'name':l} for l in i['labels']]}
    def do_GET(self):
        self.rec(); p,q=self.parts(); s=load()
        if len(p)==4 and p[3]=='issues':
            lab=q.get('labels',[''])[0].lower()
            st=json.load(open(os.path.join(W,'stale.json'))) if os.path.exists(os.path.join(W,'stale.json')) else {}  # review: 목록만 옛 라벨
            iss=[{**i,'labels':st.get(k,i['labels'])} for k,i in sorted(s['issues'].items(),key=lambda x:int(x[0]))]
            return self.send(200,[self.iss(i) for i in iss if i['state']=='open' and (not lab or lab in [l.lower() for l in i['labels']])])
        n=p[4]
        if len(p)==5:
            go=json.load(open(os.path.join(W,'get_override.json'))) if os.path.exists(os.path.join(W,'get_override.json')) else {}  # review: 단건 GET만 404/닫힘
            o=go.get(n)
            if o=='404': return self.send(404,{'message':'Not Found'})
            if o=='closed': return self.send(200,{**self.iss(s['issues'][n]),'state':'closed'})
            return self.send(200,self.iss(s['issues'][n]))
        if p[5]=='comments':
            if fault('comments_500'): return self.send(500,{'message':'boom'})
            return self.send(200,[c for c in s['comments'].get(n,[]) if c['id'] not in s['hidden_c']])
        if p[5]=='events':
            page=int(q.get('page',['1'])[0]); items=[e for e in s['events'].get(n,[]) if e['id'] not in s['hidden_e']]
            if os.path.exists(os.path.join(W,'reverse')): items=items[::-1]  # review: newest first
            if page==2 and fault('events_page2_500'): return self.send(500,{'message':'events page 2 failed'})
            chunk=items[(page-1)*2:page*2]; port=self.server.server_address[1]
            link=f'<http://127.0.0.1:{port}/repos/{p[1]}/{p[2]}/issues/{n}/events?per_page=2&page={page+1}>; rel="next"' if len(items)>page*2 else None
            return self.send(200,chunk,link)
        self.send(404,{'message':'nf'})
    def do_POST(self):
        self.rec(); p,q=self.parts(); s=load(); b=self.body()
        if len(p)==4 and p[3]=='labels':
            if b['name'].lower() in [x.lower() for x in s['repo_labels']]: return self.send(422,{'message':'Validation Failed','errors':[{'code':'already_exists'}]})
            s['repo_labels'].append(b['name']); save(s); return self.send(201,{'name':b['name']})
        n=p[4]
        if p[5]=='comments':
            s['next_cid']+=1; c={'id':s['next_cid'],'body':b['body'],'created_at':tick(s)}; s['issues'][n]['updated_at']=c['created_at']; s['comments'].setdefault(n,[]).append(c); save(s); return self.send(201,c)
        if p[5]=='labels':
            ls=s['issues'][n]['labels']
            for l in b['labels']:
                if l.lower() not in [x.lower() for x in ls]: ls.append(l); ev(s,n,'labeled',l)
            save(s); return self.send(200,[{'name':l} for l in ls])
        self.send(404,{'message':'nf'})
    def do_DELETE(self):
        self.rec(); p,q=self.parts(); s=load(); n=p[4]; lab=p[6]
        ls=s['issues'][n]['labels']; keep=[x for x in ls if x.lower()!=lab.lower()]
        if len(keep)==len(ls): return self.send(404,{'message':'Label does not exist'})
        s['issues'][n]['labels']=keep; ev(s,n,'unlabeled',[x for x in ls if x.lower()==lab.lower()][0]); save(s); return self.send(200,[{'name':l} for l in keep])
HTTPServer(('127.0.0.1',int(sys.argv[1])),H).serve_forever()
