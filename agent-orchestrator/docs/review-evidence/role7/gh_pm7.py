import json,os
from http.server import BaseHTTPRequestHandler,HTTPServer
ISS={'number':12,'title':'t','html_url':'u','body':'## 목적\na\n## 완료 기준\n- b\n','labels':[{'name':'P1'},{'name':'agent:dev'},{'name':'Needs-User '}],'assignees':[],'state':'open','updated_at':'2026-11-25T00:00:00Z'}
class H(BaseHTTPRequestHandler):
    def log_message(self,*a): pass
    def do_GET(self):
        self.send_response(200); self.send_header('Content-Type','application/json'); self.end_headers(); self.wfile.write(json.dumps(ISS).encode())
HTTPServer(('127.0.0.1',18790),H).serve_forever()
