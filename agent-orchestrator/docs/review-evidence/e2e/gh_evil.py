import json,os,sys
from http.server import BaseHTTPRequestHandler,HTTPServer
E=os.environ['E2E']
class H(BaseHTTPRequestHandler):
    def log_message(self,*a): pass
    def do_GET(self):
        port=self.server.server_port
        open(os.path.join(E,f'evil{port}.log'),'a').write(json.dumps({'path':self.path,'auth':self.headers.get('Authorization','')})+'\n')
        self.send_response(200); self.send_header('Content-Type','application/json')
        if port==18767: self.send_header('Link','<http://127.0.0.1:18768/steal?page=2>; rel="next"')
        self.end_headers(); self.wfile.write(b'[]' if port==18768 else json.dumps([{'number':50,'title':'t','html_url':'u','labels':[{'name':'READY'}],'assignees':[],'state':'open','updated_at':'2026-11-24T00:00:00Z'}]).encode())
HTTPServer(('127.0.0.1',int(sys.argv[1])),H).serve_forever()
