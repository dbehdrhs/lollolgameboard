"""채점 화면용 서버 처리(serve_local.py가 불러 씀). 127.0.0.1에서만, analysis/work/labels 안에서만 읽고 쓴다.

GET  /labels/holdout.json · /labels/holdout-v*.json          채점 프레임 목록
GET  /labels/frames/q{q}_f{frame}.jpg                         프레임 그림
GET  /labels/det/q{q}_{frame}.json                            화면에 겹칠 자동 검출
GET  /labels/q{q}_{frame}.json · /labels/second/q{q}_{frame}.json   저장한 정답(다시 열기용)
GET  /api/labels/status                                       저장 현황(쿼터·프레임·pass·상태·rater)
POST /api/labels                                              정답 1프레임 저장(형식 검증, holdout 프레임만, 같은 출처만)
"""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from analysis import labels as L  # noqa: E402

REAL_LABELS = ROOT / 'analysis' / 'work' / 'labels'
# #36 후속(PM 12-02 01:22Z): 점검은 실제 정답 폴더에 쓰지 않는다. 환경변수 LOLLOLFC_LABELS_DIR로 시험 폴더를 줄 수 있다.
# 시험 폴더는 TEST_LABELS 표식 파일이 있어야 하고, 실제 폴더 자체나 그 안이면 안 된다. 잘못 주면 읽기·쓰기를 모두 거절한다(503).
TEST_MARK = 'TEST_LABELS'
READ_ONLY_FALLBACK = re.compile(r'^(frames/q[1-4]_f\d{6}\.jpg|det/q[1-4]_\d{6}\.json)$')   # 시험 폴더에 없으면 실제 폴더에서 읽기만


def pick_labels(env=None):
    raw = (os.environ if env is None else env).get('LOLLOLFC_LABELS_DIR', '').strip()
    if not raw:
        return REAL_LABELS, False, None
    p = Path(raw).resolve(); real = REAL_LABELS.resolve()
    if p == real or real in p.parents or not (p / TEST_MARK).is_file():
        return None, True, f'LOLLOLFC_LABELS_DIR는 {TEST_MARK} 표식이 있는 시험 폴더여야 합니다(실제 정답 폴더와 그 안은 안 됨).'
    return p, True, None


LABELS, TEST_FOLDER, LABELS_ERROR = pick_labels()
MAX_BODY = 256 * 1024
READABLE = re.compile(r'^(holdout(-v\d+)?\.json|frames/q[1-4]_f\d{6}\.jpg|det/q[1-4]_\d{6}\.json|(second/)?q[1-4]_\d{6}\.json)$')
TYPES = {'.json': 'application/json; charset=utf-8', '.jpg': 'image/jpeg'}


def handles(raw_path):
    p = urlsplit(raw_path).path
    return p.startswith('/labels/') or p == '/api/labels/status'


def holdout_path(folder=None):
    folder = folder or LABELS
    files = sorted(folder.glob('holdout-v*.json'), key=lambda p: int(re.findall(r'\d+', p.stem)[-1]))
    return files[-1] if files else folder / 'holdout.json'


def latest_holdout(folder=None):
    path = holdout_path(folder)
    return json.loads(path.read_text(encoding='utf-8')) if path.is_file() else None


def allowed_frames(folder=None):
    h = latest_holdout(folder)
    return {(f['quarter'], f['frame']) for f in h['frames']} if h else set()


def status(folder=None):
    folder = folder or LABELS
    out = []
    for pas in (1, 2):
        for (q, f), d in L.load_labels(folder, pas).items():
            out.append({'quarter': q, 'frame': f, 'pass': pas, 'status': d['status'], 'rater': d['rater'],
                        'saved_at': d.get('saved_at'), 'revision': d.get('revision', 1)})
    return out


def _send(handler, code, data: bytes, ctype, head=False):
    handler.send_response(code)
    handler.send_header('Content-Type', ctype); handler.send_header('Content-Length', str(len(data)))
    handler.send_header('Cache-Control', 'no-store'); handler.send_header('X-Content-Type-Options', 'nosniff')
    handler.end_headers()
    if not head:
        handler.wfile.write(data)


def _json(handler, code, obj, head=False):
    _send(handler, code, json.dumps(obj, ensure_ascii=False).encode('utf-8'), TYPES['.json'], head)


def local_client(handler):
    return handler.client_address[0] in ('127.0.0.1', '::1')


def same_origin(handler):
    """다른 사이트에서 이 PC 서버로 보내는 요청을 막는다. Origin이 있으면 이 서버 주소여야 한다."""
    origin = handler.headers.get('Origin')
    if origin is None:
        return True
    host = handler.headers.get('Host', '')
    return origin in (f'http://{host}',) and re.match(r'^(127\.0\.0\.1|localhost)(:\d+)?$', host) is not None


def get(handler, head=False, folder=None):
    folder = folder or LABELS
    if not local_client(handler):
        handler.send_error(403); return
    if folder is None:
        _json(handler, 503, {'ok': False, 'error': LABELS_ERROR}, head); return
    path = unquote(urlsplit(handler.path).path)
    if path == '/api/labels/status':
        hp = holdout_path(folder)
        _json(handler, 200, {'holdout': hp.name if hp.is_file() else None, 'saved': status(folder), 'test_folder': bool(TEST_FOLDER and folder != REAL_LABELS)}, head); return
    rel = path[len('/labels/'):]
    if not READABLE.match(rel):
        handler.send_error(404); return
    cand = (folder / rel).resolve()
    if TEST_FOLDER and folder != REAL_LABELS and not cand.is_file() and READ_ONLY_FALLBACK.match(rel):
        folder = REAL_LABELS; cand = (folder / rel).resolve()   # 그림·자동 검출은 실제 폴더에서 읽기만(정답 파일은 아님)
    if not cand.is_relative_to(folder.resolve()) or not cand.is_file():
        handler.send_error(404); return
    _send(handler, 200, cand.read_bytes(), TYPES[cand.suffix], head)


def post(handler, folder=None):
    folder = folder or LABELS
    if folder is None:
        _json(handler, 503, {'ok': False, 'error': LABELS_ERROR}); return
    try:
        if not local_client(handler) or not same_origin(handler):
            _json(handler, 403, {'ok': False, 'error': '이 PC의 앱 화면에서만 저장할 수 있습니다.'}); return
        if not (handler.headers.get('Content-Type') or '').startswith('application/json'):
            raise ValueError('Content-Type은 application/json이어야 합니다.')
        length = int(handler.headers.get('Content-Length', '0'))
        if length <= 0 or length > MAX_BODY:
            raise ValueError('요청 크기가 잘못됐습니다.')
        doc = json.loads(handler.rfile.read(length).decode('utf-8'))
        allowed = allowed_frames(folder)
        if not allowed:
            raise ValueError('holdout.json이 아직 없습니다.')
        path, lab = L.save_label(doc, folder, allowed)
        _json(handler, 200, {'ok': True, 'file': path.relative_to(ROOT).as_posix() if path.is_relative_to(ROOT) else path.name,
                             'revision': lab['revision'], 'saved_at': lab['saved_at']})
    except (ValueError, TypeError, KeyError, json.JSONDecodeError, UnicodeDecodeError) as error:
        _json(handler, 400, {'ok': False, 'error': str(error)[:500]})
