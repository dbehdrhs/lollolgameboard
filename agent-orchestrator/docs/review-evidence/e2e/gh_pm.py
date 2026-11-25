import json,os,sys
from http.server import BaseHTTPRequestHandler,HTTPServer
L=os.path.join(os.environ['E2E'],'pm.log')
ISS={'number':12,'title':'작전판: x','html_url':'u','body':'## 목적\na\n## 완료 기준\n- b\n','labels':[{'name':'P1'}],'assignees':[{'login':'gh-dev'}],'state':'open','updated_at':'2026-11-24T00:00:00Z'}
class H(BaseHTTPRequestHandler):
    def log_message(self,*a): pass
    def _h(self):
        n=int(self.headers.get('Content-Length') or 0); b=self.rfile.read(n).decode() if n else ''
        open(L,'a').write(json.dumps({'m':self.command,'p':self.path,'auth':bool(self.headers.get('Authorization')),'body':b[:80]})+'\n')
        self.send_response(200 if self.command=='GET' else 201); self.send_header('Content-Type','application/json'); self.end_headers()
        self.wfile.write(json.dumps(ISS if '/issues/12' in self.path and self.command=='GET' else ([ISS] if self.command=='GET' else ISS)).encode())
    do_GET=do_POST=do_PATCH=do_DELETE=_h
HTTPServer(('127.0.0.1',18770),H).serve_forever()
