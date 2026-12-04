"""#56 실시간 R1 측정 전용 loopback 서버(개발용). 앱 서버(scripts/serve_local.py)는 바꾸지 않는다.

앱 링크 재생(#40) 탭이 자기 탭을 화면 공유로 받아 같은 탭에서 검출하려면 두 가지가 한 출처에 있어야 한다.
- 앱(/, /app/**, /video/**, /api/videos): serve_local과 같은 처리
- 검출 모델과 모듈(/analysis/models/**, /analysis/browser/**): analysis_serve와 같은 허용 목록
analysis_serve.py는 COEP require-corp를 보내 YouTube iframe이 막히므로 이 서버는 COOP/COEP를 보내지 않는다.
WebGPU 실행에는 cross-origin 격리가 필요 없다(wasm 다중 스레드만 못 쓴다). 127.0.0.1만, 읽기 전용.
사용: python3 scripts/realtime_serve.py [--port 8768]
"""
from __future__ import annotations

import argparse
import importlib.util
import mimetypes
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location('analysis_serve', ROOT / 'scripts' / 'analysis_serve.py')
AS = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(AS)

PORT = 8768
ANALYSIS_PREFIXES = ('/analysis/models/', '/analysis/browser/')


class Handler(AS.serve_local.Handler):
    server_version = 'LollolRealtime/1.0'

    def serve(self, head):
        path = unquote(urlsplit(self.path).path)
        if not path.startswith(ANALYSIS_PREFIXES):
            return super().serve(head)
        file = AS.resolve_static(path)
        if file is None:
            self.send_error(404)
            return
        data = file.read_bytes()
        self.send_response(200)
        self.send_header('Content-Type', AS.TYPES.get(file.suffix, mimetypes.guess_type(file.name)[0] or 'application/octet-stream'))
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.end_headers()
        if not head:
            try:
                self.wfile.write(data)
            except (BrokenPipeError, ConnectionResetError):
                pass

    def log_message(self, fmt, *args):
        pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--port', type=int, default=PORT)
    a = ap.parse_args()
    server = ThreadingHTTPServer(('127.0.0.1', a.port), Handler)
    print(f'http://127.0.0.1:{a.port}/?dev=1  (Ctrl+C로 종료)', flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == '__main__':
    main()
