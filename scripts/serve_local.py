"""Loopback-only local server for the app, supplied MP4s, and optional YouTube intake."""
import argparse
import json
import mimetypes
import re
import subprocess
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / 'app'
VIDEOS = ROOT / 'video'
YOUTUBE_META = VIDEOS / '.lollolfc-youtube.json'


def inventory():
    metadata = json.loads((ROOT/'docs/video-inventory.json').read_text(encoding='utf-8-sig'))
    result=[]
    for quarter, item in enumerate(metadata, 1):
        path = VIDEOS / item['name']
        if path.is_file():
            result.append(dict(quarter=quarter, name=item['name'], duration=item['duration100ns']/10_000_000,
                               fps=item['frameRate1000']/1000, width=item['width'],height=item['height']))
    if result:
        return result
    if YOUTUBE_META.is_file():
        try:
            item=json.loads(YOUTUBE_META.read_text(encoding='utf-8'))
            path=VIDEOS / item['name']
            if path.is_file():
                return [dict(quarter=1, name=item['name'], duration=item.get('duration', 0),
                             fps=item.get('fps', 0), width=item.get('width', 0), height=item.get('height', 0))]
        except (OSError, ValueError, KeyError, TypeError):
            pass
    return []


def youtube_url(value):
    match=re.fullmatch(r'https?://(?:www\.)?(?:youtube\.com/watch\?v=[A-Za-z0-9_-]{6,}|youtu\.be/[A-Za-z0-9_-]{6,})(?:[^\s]*)', value.strip())
    if not match:
        raise ValueError('YouTube 영상 URL만 입력할 수 있습니다.')
    return value.strip()


def download_youtube(url):
    url=youtube_url(url)
    VIDEOS.mkdir(exist_ok=True)
    try:
        probe=subprocess.run(['yt-dlp','--no-playlist','--dump-single-json','--skip-download',url], cwd=ROOT, capture_output=True, text=True, timeout=120, check=False)
    except FileNotFoundError as error:
        raise RuntimeError('yt-dlp가 설치되어 있지 않습니다. 서버 환경에 yt-dlp를 준비한 뒤 다시 시도해 주세요.') from error
    if probe.returncode != 0:
        raise RuntimeError('YouTube 영상 정보를 가져오지 못했습니다. URL, 공개 상태, 네트워크를 확인해 주세요.')
    try:
        info=json.loads(probe.stdout)
        video_id=str(info['id'])
    except (ValueError, KeyError, TypeError) as error:
        raise RuntimeError('YouTube 영상 정보 형식을 해석하지 못했습니다.') from error
    output=VIDEOS / f'youtube-{video_id}.%(ext)s'
    command=['yt-dlp','--no-playlist','--merge-output-format','mp4','-o',str(output),url]
    try:
        result=subprocess.run(command, cwd=ROOT, capture_output=True, text=True, timeout=3600, check=False)
    except subprocess.TimeoutExpired as error:
        raise RuntimeError('영상 다운로드 시간이 초과되었습니다.') from error
    if result.returncode != 0:
        raise RuntimeError('YouTube 영상 다운로드에 실패했습니다. ffmpeg, 네트워크, 영상 권한을 확인해 주세요.')
    files=sorted(VIDEOS.glob(f'youtube-{video_id}.*'))
    mp4=next((path for path in files if path.suffix.lower()=='.mp4'), None)
    if not mp4 or not mp4.is_file():
        raise RuntimeError('MP4로 저장하지 못했습니다. ffmpeg 설치 상태를 확인해 주세요.')
    item={'name':mp4.name,'duration':float(info.get('duration') or 0),'fps':float(info.get('fps') or info.get('framerate') or 0),
          'width':int(info.get('width') or 0),'height':int(info.get('height') or 0),'title':info.get('title',''),'url':url}
    YOUTUBE_META.write_text(json.dumps(item,ensure_ascii=False,indent=2),encoding='utf-8')
    return item


def select_range(header, size):
    if not header:
        return 0, size-1, False
    match = re.fullmatch(r'bytes=(\d*)-(\d*)', header.strip())
    if not match or not size:
        raise ValueError('range')
    first, last = match.groups()
    if not first:
        if not last or int(last)==0:
            raise ValueError('range')
        start, end = max(0,size-int(last)), size-1
    else:
        start, end = int(first), int(last) if last else size-1
        if start>=size or start>end:
            raise ValueError('range')
        end=min(end,size-1)
    return start,end,True


class Handler(BaseHTTPRequestHandler):
    server_version='LollolLocal/1.0'

    def do_HEAD(self):
        self.serve(True)

    def do_GET(self):
        self.serve(False)

    def do_POST(self):
        if urlsplit(self.path).path != '/api/youtube':
            self.send_error(404);return
        try:
            length=int(self.headers.get('Content-Length','0'))
            if length<=0 or length>16_384: raise ValueError('요청 크기가 잘못됐습니다.')
            body=json.loads(self.rfile.read(length).decode('utf-8'))
            if inventory(): raise RuntimeError('현재 로컬 1Q–4Q 영상이 있어 YouTube 영상을 덮어쓰지 않았습니다. 별도 영상 소스 선택 기능은 아직 지원하지 않습니다.')
            item=download_youtube(body.get('url',''))
            data=json.dumps({'ok':True,'video':item},ensure_ascii=False).encode('utf-8')
            self.send_response(200)
        except (ValueError, RuntimeError, json.JSONDecodeError) as error:
            data=json.dumps({'ok':False,'error':str(error)},ensure_ascii=False).encode('utf-8')
            self.send_response(400)
        self.send_header('Content-Type','application/json; charset=utf-8');self.send_header('Content-Length',str(len(data)));self.send_header('Cache-Control','no-store');self.end_headers();self.wfile.write(data)

    def serve(self, head):
        raw=urlsplit(self.path).path
        path=unquote(raw)
        if '\\' in path or '\x00' in path or any(part.startswith('.') for part in path.split('/') if part):
            self.send_error(404);return
        if path=='/api/videos':
            data=json.dumps(inventory(),ensure_ascii=False).encode('utf-8')
            self.send_response(200);self.send_header('Content-Type','application/json; charset=utf-8')
            self.send_header('Content-Length',str(len(data)));self.send_header('Cache-Control','no-store');self.end_headers()
            if not head:self.wfile.write(data)
            return
        if path=='/':
            candidate=APP/'index.html'; base=APP
        elif path.startswith('/app/'):
            candidate=APP/path[5:];base=APP
            for d in ('auto','auto-v5'):   # #47 라이브 폴더: 생성 자료는 프로젝트 폴더 연결(junction)이라 그 연결 폴더 안인지 본다
                if path.startswith(f'/app/{d}/'):base=APP/d
        elif path.startswith(('/analysis/models/','/analysis/browser/')):   # #60 실시간 분석: 검출 모델·모듈(읽기만)
            base=ROOT/'analysis'/path.split('/')[2];candidate=ROOT/path[1:]
        elif path.startswith('/video/'):
            candidate=VIDEOS/path[7:];base=VIDEOS
            if candidate.suffix.lower() not in ('.mp4','.mov'):self.send_error(404);return   # #23 고정본 휴대폰 녹화(.MOV)
        else:
            self.send_error(404);return
        candidate=candidate.resolve()
        if not candidate.is_relative_to(base.resolve()) or not candidate.is_file():
            self.send_error(404);return
        size=candidate.stat().st_size
        try:start,end,partial=select_range(self.headers.get('Range'),size)
        except ValueError:
            self.send_response(416);self.send_header('Content-Range',f'bytes */{size}');self.send_header('Content-Length','0');self.end_headers();return
        self.send_response(206 if partial else 200)
        content_type='text/javascript' if candidate.suffix=='.mjs' else 'application/wasm' if candidate.suffix=='.wasm' else mimetypes.guess_type(candidate.name)[0] or 'application/octet-stream'
        self.send_header('Content-Type',content_type);self.send_header('Accept-Ranges','bytes')
        self.send_header('Content-Length',str(max(0,end-start+1)))
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Cache-Control','no-store')
        if partial:self.send_header('Content-Range',f'bytes {start}-{end}/{size}')
        self.end_headers()
        if not head:
            try:
                with candidate.open('rb') as file:
                    file.seek(start);remaining=end-start+1
                    while remaining>0:
                        block=file.read(min(262144,remaining))
                        if not block:break
                        self.wfile.write(block);remaining-=len(block)
            except ConnectionError:pass  # client aborted (seek/quarter change); Windows raises ConnectionAbortedError

    # 채점 화면(app/label.html): /labels/**, /api/labels* 는 scripts/label_api.py가 처리한다. 위 원래 처리는 그대로 둔다.
    youtube_post=do_POST

    def do_POST(self):
        if READ_ONLY:self.send_error(403,'read-only server');return   # #47 라이브 서버(--read-only): 자료를 쓰지 않는다
        if urlsplit(self.path).path=='/api/labels':return label_api().post(self)
        self.youtube_post()

    def do_GET(self):
        if label_api().handles(self.path):return label_api().get(self,False)
        self.serve(False)

    def do_HEAD(self):
        if label_api().handles(self.path):return label_api().get(self,True)
        self.serve(True)


_label_api=None
READ_ONLY=False
def label_api():
    global _label_api
    if _label_api is None:
        import importlib.util
        spec=importlib.util.spec_from_file_location('label_api',Path(__file__).resolve().parent/'label_api.py')
        _label_api=importlib.util.module_from_spec(spec);spec.loader.exec_module(_label_api)
    return _label_api


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--port',type=int,default=8765)
    parser.add_argument('--read-only',action='store_true',help='#47 라이브 앱: POST(영상 저장·채점 저장) 거부')
    args=parser.parse_args()
    global READ_ONLY;READ_ONLY=args.read_only
    server=ThreadingHTTPServer(('127.0.0.1',args.port),Handler)
    print(f'Local: http://127.0.0.1:{args.port}',flush=True)
    try:server.serve_forever()
    except KeyboardInterrupt:pass
    finally:server.server_close()


if __name__=='__main__':main()
