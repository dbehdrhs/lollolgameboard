"""분석 실험 전용 loopback 서버. 앱 서버(scripts/serve_local.py)를 바꾸지 않고 그 영상 처리만 재사용한다.

제공 경로(읽기 전용, 127.0.0.1만):
- /video/*.mp4            : serve_local과 같은 Range 처리
- /api/videos             : serve_local과 같음
- /analysis/models/**     : 승인된 모델·런타임 파일
- /analysis/browser/**    : 검출 페이지 모듈
- /qa/vision-accuracy/frames/q*-tuning-*.png : reviewer가 공개한 tuning 프레임만 (validation/holdout·annotations 거부)
- /analysis/judge/** : 사람 판정 도구(공개 항목 목록 포함). items-meta-*·.py는 제공하지 않는다(판정 편향 방지)
- GET/POST /api/judgments : 사람 판정 기록 읽기·저장. 저장은 판정 폴더(기본 qa/human-judgments) 안의
  <묶음 이름>-<세션 날짜>.json 한 곳에만, 형식 검증 통과 시에만 쓴다.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import mimetypes
import re
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location('serve_local', ROOT / 'scripts' / 'serve_local.py')
serve_local = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(serve_local)
import sys  # noqa: E402
sys.path.insert(0, str(ROOT))
from analysis.judge import judgments as J  # noqa: E402

JUDGMENTS_DIR = J.DEFAULT_JUDGMENTS_DIR
MAX_BODY = 1_000_000

STATIC = {
    '/analysis/models/': ROOT / 'analysis' / 'models',
    '/analysis/browser/': ROOT / 'analysis' / 'browser',
    '/qa/vision-accuracy/frames/': ROOT / 'qa' / 'vision-accuracy' / 'frames',
    '/analysis/judge/': ROOT / 'analysis' / 'judge',
}
TUNING_FRAME = re.compile(r'q[1-4]-tuning-\d+(\.\d+)?\.png')
TYPES = {'.html': 'text/html; charset=utf-8', '.css': 'text/css', '.mjs': 'text/javascript', '.js': 'text/javascript', '.wasm': 'application/wasm',
         '.onnx': 'application/octet-stream', '.json': 'application/json', '.png': 'image/png'}


def resolve_static(path: str):
    """요청 경로 → 허용된 파일 경로, 아니면 None."""
    for prefix, base in STATIC.items():
        if path.startswith(prefix):
            rel = path[len(prefix):]
            if not rel or any(p in ('', '.', '..') or p.startswith('.') for p in rel.split('/')):
                return None
            if base.name == 'frames' and not TUNING_FRAME.fullmatch(rel):
                return None
            if base.name == 'judge' and ((rel.startswith('items/') and not rel.rsplit('/', 1)[-1].startswith('items-public-'))
                                         or rel.rsplit('/', 1)[-1].startswith('items-meta') or rel.endswith(('.py', '.pyc'))
                                         or rel.startswith('__pycache__') or not rel.endswith(('.html', '.mjs', '.js', '.css', '.json'))):
                return None
            candidate = (base / rel).resolve()
            if candidate.is_relative_to(base.resolve()) and candidate.is_file():
                return candidate
            return None
    return None


class Handler(serve_local.Handler):
    server_version = 'LollolAnalysis/1.0'

    def _json(self, code, obj):
        data = json.dumps(obj, ensure_ascii=False).encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(data))); self.send_header('Cache-Control', 'no-store')
        self.end_headers(); self.wfile.write(data)

    def do_POST(self):
        if urlsplit(self.path).path != '/api/judgments':
            self.send_error(405); return
        try:
            length = int(self.headers.get('Content-Length', '0'))
            if length <= 0 or length > MAX_BODY:
                raise ValueError('요청 크기 오류')
            doc = json.loads(self.rfile.read(length).decode('utf-8'))
            path = J.save(doc, JUDGMENTS_DIR)
            self._json(200, {'ok': True, 'file': str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else path.name,
                             'judged': len(doc['judgments'])})
        except (ValueError, KeyError, TypeError, json.JSONDecodeError, OSError) as error:
            self._json(400, {'ok': False, 'error': str(error)[:2000]})

    def end_headers(self):
        # cross-origin 격리: wasm 다중 스레드(SharedArrayBuffer)를 쓰기 위해 필요하다. 모든 자원이 같은 출처다.
        self.send_header('Cross-Origin-Opener-Policy', 'same-origin')
        self.send_header('Cross-Origin-Embedder-Policy', 'require-corp')
        self.send_header('Cross-Origin-Resource-Policy', 'same-origin')
        super().end_headers()

    def serve(self, head):
        path = unquote(urlsplit(self.path).path)
        if '\\' in path or '\x00' in path:
            self.send_error(404); return
        if path == '/api/videos' or path.startswith('/video/'):
            return super().serve(head)
        if path == '/api/judgments':
            bundle = parse_qs(urlsplit(self.path).query).get('bundle', [''])[0]
            try:
                return self._json(200, {'ok': True, 'doc': J.latest(bundle, JUDGMENTS_DIR)})
            except (ValueError, OSError) as error:
                return self._json(400, {'ok': False, 'error': str(error)})
        if path == '/analysis/judge':
            # 끝 슬래시가 없으면 상대 경로 모듈(./judge.mjs)이 깨지므로 슬래시 주소로 이동시킨다(쿼리 유지).
            query = urlsplit(self.path).query
            self.send_response(301); self.send_header('Location', '/analysis/judge/' + (f'?{query}' if query else ''))
            self.send_header('Content-Length', '0'); self.end_headers(); return
        if path == '/analysis/judge/':
            path = '/analysis/judge/index.html'
        if path == '/__analysis_probe':
            data = b'<!doctype html><meta charset="utf-8"><title>analysis</title>'
            self.send_response(200); self.send_header('Content-Type', 'text/html; charset=utf-8')
            self.send_header('Content-Length', str(len(data))); self.end_headers()
            if not head: self.wfile.write(data)
            return
        file = resolve_static(path)
        if file is None:
            self.send_error(404); return
        data = file.read_bytes()
        self.send_response(200)
        self.send_header('Content-Type', TYPES.get(file.suffix, mimetypes.guess_type(file.name)[0] or 'application/octet-stream'))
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
    ap.add_argument('--port', type=int, default=8766)
    ap.add_argument('--judgments-dir', help='판정 저장 폴더(시험용). 기본 qa/human-judgments')
    a = ap.parse_args()
    global JUDGMENTS_DIR
    if a.judgments_dir:
        JUDGMENTS_DIR = Path(a.judgments_dir).resolve()
    try:
        server = ThreadingHTTPServer(('127.0.0.1', a.port), Handler)
    except OSError as error:
        print(f'127.0.0.1:{a.port} 포트를 열 수 없습니다({error}). 판정 도구가 이미 실행 중일 수 있습니다. '
              f'브라우저에서 http://127.0.0.1:{a.port}/analysis/judge/ 가 열리면 그대로 쓰면 됩니다. '
              '다른 프로그램이 이 포트를 쓰고 있다면 그 프로그램을 끄거나 개발 담당에게 알려 주세요.', flush=True)
        raise SystemExit(1)
    print(f'analysis server http://127.0.0.1:{a.port}', flush=True)
    server.serve_forever()


if __name__ == '__main__':
    main()
