"""가짜 GitHub: $E2E/issues.json 목록을 2개씩 페이지로 낸다. Authorization 헤더 기록."""
import json,os,sys
from http.server import BaseHTTPRequestHandler,HTTPServer
from urllib.parse import urlparse,parse_qs
E=os.environ['E2E']
class H(BaseHTTPRequestHandler):
    def log_message(self,*a): pass
    def do_GET(self):
        u=urlparse(self.path); q=parse_qs(u.query)
        open(os.path.join(E,'gh.log'),'a').write(json.dumps({'path':u.path,'q':q,'auth':self.headers.get('Authorization','')[:12]})+'\n')
        items=json.load(open(os.path.join(E,'issues.json'))); page=int(q.get('page',['1'])[0]); per=2
        chunk=items[(page-1)*per:page*per]
        self.send_response(200); self.send_header('Content-Type','application/json')
        if page*per<len(items):
            port=self.server.server_port; self.send_header('Link',f'<http://127.0.0.1:{port}{u.path}?state=open&labels=READY&per_page={per}&page={page+1}>; rel="next"')
        self.end_headers(); self.wfile.write(json.dumps(chunk).encode())
HTTPServer(('127.0.0.1',int(sys.argv[1])),H).serve_forever()
