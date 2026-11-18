"""2번 방식(YouTube IFrame 재생기 시각 → 작전판 동기화) 확인 페이지 전용 loopback 서버.
작업 qitem-20261117044206-e75a0ab9dd5eb835 spike. 기능 구현이 아니며 앱 서버(scripts/serve_local.py)는 바꾸지 않는다.

analysis_serve.py는 wasm 다중 스레드 때문에 COEP require-corp를 보내는데, 그 헤더가 있으면 YouTube iframe이 막힌다.
그래서 이 서버는 COOP/COEP 없이 아래 경로만 읽기 전용으로 준다(127.0.0.1만):
- /analysis/yt-sync/**          : 확인 페이지
- /analysis/browser/frame_probe.js : 원본 프레임 서명용(기존 모듈, 변경 없음)
- /app/auto/*.json, /app/auto_overlay.mjs : 이미 만든 작전판 결과(읽기만)
- /video/*.mp4, /api/videos     : serve_local과 같은 Range 처리(원본은 읽기만)
사용: python3 scripts/yt_sync_serve.py [--port 8767]  → http://127.0.0.1:8767/analysis/yt-sync/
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
serve_local = AS.serve_local

PORT = 8767
YT_DIR = ROOT / 'analysis' / 'yt-sync'
AUTO_DIR = ROOT / 'app' / 'auto'
FILES = {'/analysis/browser/frame_probe.js': ROOT / 'analysis' / 'browser' / 'frame_probe.js',
         '/app/auto_overlay.mjs': ROOT / 'app' / 'auto_overlay.mjs'}


def resolve(path: str):
    """요청 경로 → 허용된 파일, 아니면 None."""
    if path in FILES:
        return FILES[path]
    if path == '/analysis/yt-sync/':
        path = '/analysis/yt-sync/index.html'
    for prefix, base, exts in (('/analysis/yt-sync/', YT_DIR, ('.html', '.mjs', '.js', '.css')), ('/app/auto/', AUTO_DIR, ('.json',))):
        if path.startswith(prefix):
            rel = path[len(prefix):]
            if not rel or '/' in rel or rel.startswith('.') or not rel.endswith(exts):
                return None
            candidate = (base / rel).resolve()
            return candidate if candidate.is_relative_to(base.resolve()) and candidate.is_file() else None
    return None


class Handler(serve_local.Handler):
    server_version = 'LollolYtSync/1.0'

    def serve(self, head):
        path = unquote(urlsplit(self.path).path)
        if '\\' in path or '\x00' in path:
            self.send_error(404); return
        if path == '/api/videos' or path.startswith('/video/'):
            return super().serve(head)
        if path == '/analysis/yt-sync':
            self.send_response(301); self.send_header('Location', '/analysis/yt-sync/'); self.send_header('Content-Length', '0'); self.end_headers(); return
        file = resolve(path)
        if file is None:
            self.send_error(404); return
        data = file.read_bytes()
        self.send_response(200)
        self.send_header('Content-Type', AS.TYPES.get(file.suffix, mimetypes.guess_type(file.name)[0] or 'application/octet-stream'))
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-store'); self.send_header('X-Content-Type-Options', 'nosniff')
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
    print(f'http://127.0.0.1:{a.port}/analysis/yt-sync/  (Ctrl+C로 종료)', flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == '__main__':
    main()
