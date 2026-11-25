"""다른 호스트 역할: 받은 요청을 모두 기록(토큰이 왔는지)."""
import json,os,sys
from http.server import BaseHTTPRequestHandler,HTTPServer
E=os.environ['E2E']; TOK=os.environ.get('EXPECT_TOKEN','')
class H(BaseHTTPRequestHandler):
    def log_message(self,*a): pass
    def do_GET(self):
        a=self.headers.get('Authorization','')
        open(os.path.join(E,'foreign.log'),'a').write(json.dumps({'p':self.path,'token_sent':bool(TOK) and TOK in a,'auth_present':bool(a)})+'\n')
        b=b'{"number":1,"labels":[],"title":"x","body":"","state":"open"}'; self.send_response(200); self.send_header('Content-Length',str(len(b))); self.end_headers(); self.wfile.write(b)
HTTPServer(('0.0.0.0',int(sys.argv[1])),H).serve_forever()
