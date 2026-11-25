import json,os,sys
from http.server import BaseHTTPRequestHandler,HTTPServer
B='## 목적\na\n## 완료 기준\n- b\n'
C={1:([' agent:DEV ','agent:pm','P1'],[]),2:(['Agent:Dev ','p2'],['gh-x']),3:(['agent:dev'],[]),4:([' p0 ','P1','agent:dev'],[]),5:(['agent: dev','P1'],[]),6:(['P1'],['a','b']),7:(['agent:dev','P1','READY '],[])}
class H(BaseHTTPRequestHandler):
    def log_message(self,*a): pass
    def do_GET(self):
        n=int(self.path.rstrip('/').split('/')[-1]); l,a=C[n]
        self.send_response(200); self.send_header('Content-Type','application/json'); self.end_headers()
        self.wfile.write(json.dumps({'number':n,'title':'t','html_url':'u','body':B,'labels':[{'name':x} for x in l],'assignees':[{'login':x} for x in a],'state':'open','updated_at':'2026-11-25T00:00:00Z'}).encode())
HTTPServer(('127.0.0.1',18791),H).serve_forever()
