"""탭 녹화(A 방식) 가능성 확인 spike 러너 (작업 qitem-20261117022302-c5bc332da45e5527). 기능 구현이 아니다.

- 새 임시 Chrome 프로필(사용자 프로필 미사용)만 쓴다. 끝나면 이 실행이 만든 프로필만 지운다(크기 기록).
- 탭 선택은 실행 옵션(--auto-accept-this-tab-capture)으로 자동 수락한다. 설치·다운로드 없음.
- 로컬 원본은 analysis_serve.py(127.0.0.1, 읽기 전용 Range 제공)로 재생만 한다. 원본 파일을 바꾸거나 복사하지 않는다.
- 녹화는 MediaRecorder 결과를 CDP로 꺼내 analysis/work/tab-capture/ 에만 저장한다.
- 외부 접속은 --allow-external 일 때만 허용한다(예제 YouTube 재생 확인 전용).

PowerShell이 CDP를 다룬다(WSL2 NAT에서 WSL → Windows Chrome CDP 포트 직접 접속 불가, analysis_probe와 같은 이유).
사용:
  python3 scripts/tab_capture_spike.py steps <steps.json> [--allow-external] [--headed]
steps.json: [{"nav": url}, {"viewport": [w, h]}, {"eval": js, "out": name?, "gesture": true?}, {"sleep": ms},
             {"save": {"count": js, "chunk": "js with %d", "file": name}}]
결과는 --out 폴더(기본 analysis/work/tab-capture/_run)에 저장한다.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
import urllib.request
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import analysis_probe as AP  # noqa: E402  (포트·정리·PowerShell 도우미만 재사용, 동작 변경 없음)

ROOT = AP.ROOT
OUT_ROOT = ROOT / 'analysis' / 'work' / 'tab-capture'
CDP_PORT = 9225
WINDOW = (1304, 932)   # 헤드리스 new 창 안쪽은 가로 24·세로 155px 작고, 탭 공유 중 안내줄이 세로 58px를 더 차지한다 → 녹화 중 안쪽 1280x720. CDP 화면 에뮬레이션은 탭 녹화 표면을 바꾸지 않으므로 쓰지 않는다

PS = r'''
$ProgressPreference='SilentlyContinue';$ErrorActionPreference='Stop'
$Steps=[IO.File]::ReadAllText('__STEPS__',[Text.Encoding]::UTF8)|ConvertFrom-Json
$OutDir='__OUTDIR__'
$ver=$null;for($i=0;$i -lt 60 -and -not $ver;$i++){try{$ver=(Invoke-WebRequest -UseBasicParsing http://127.0.0.1:__CDP__/json/version).Content}catch{Start-Sleep -Milliseconds 250}}
if(-not $ver){throw 'CDP not reachable'}
$verObj=$ver|ConvertFrom-Json
$bws=New-Object System.Net.WebSockets.ClientWebSocket
$bws.ConnectAsync([Uri]$verObj.webSocketDebuggerUrl,[Threading.CancellationToken]::None).Wait()
$b=[Text.Encoding]::UTF8.GetBytes('{"id":1,"method":"Browser.getBrowserCommandLine"}');$bws.SendAsync([ArraySegment[byte]]$b,'Text',$true,[Threading.CancellationToken]::None).Wait()
$buf=New-Object byte[] 1048576;$r=$bws.ReceiveAsync([ArraySegment[byte]]$buf,[Threading.CancellationToken]::None).Result;$cmd=[Text.Encoding]::UTF8.GetString($buf,0,$r.Count)
if(-not $cmd.Contains('__RUNID__')){throw 'CDP browser is not this run''s browser'}
$pages=@(((Invoke-WebRequest -UseBasicParsing http://127.0.0.1:__CDP__/json/list).Content|ConvertFrom-Json)|Where-Object{$_.type -eq 'page'})
if($pages.Count -lt 1){throw 'no page'}
$ws=New-Object System.Net.WebSockets.ClientWebSocket
$ws.ConnectAsync([Uri]$pages[0].webSocketDebuggerUrl,[Threading.CancellationToken]::None).Wait()
$script:id=0;$script:net=New-Object System.Collections.Generic.List[string]
function Cdp([string]$json){
 $script:id++;$my=$script:id;$msg=$json.Replace('"id":0','"id":'+$my)
 $b=[Text.Encoding]::UTF8.GetBytes($msg);$ws.SendAsync([ArraySegment[byte]]$b,'Text',$true,[Threading.CancellationToken]::None).Wait()
 while($true){$buf=New-Object byte[] 4194304;$ms=New-Object IO.MemoryStream
  do{$r=$ws.ReceiveAsync([ArraySegment[byte]]$buf,[Threading.CancellationToken]::None).Result;$ms.Write($buf,0,$r.Count)}while(-not $r.EndOfMessage)
  $text=[Text.Encoding]::UTF8.GetString($ms.ToArray());if($text.StartsWith('{"id":'+$my+',')){return $text}
  if($text.Contains('"method":"Network.requestWillBeSent"')){$m=[regex]::Match($text,'"url":"([^"]{0,200})');$script:net.Add("Network.requestWillBeSent`t"+$m.Groups[1].Value)}}
}
function JsStr([string]$s){return ($s|ConvertTo-Json -Compress)}
function Eval([string]$expr,[bool]$gesture){$g=if($gesture){'true'}else{'false'};return Cdp ('{"id":0,"method":"Runtime.evaluate","params":{"expression":'+(JsStr $expr)+',"awaitPromise":true,"returnByValue":true,"userGesture":'+$g+'}}')}
Cdp '{"id":0,"method":"Network.enable"}'|Out-Null
Cdp '{"id":0,"method":"Page.enable"}'|Out-Null
$k=0
foreach($s in $Steps){$k++
 if($s.nav){Cdp ('{"id":0,"method":"Page.navigate","params":{"url":'+(JsStr $s.nav)+'}}')|Out-Null;Start-Sleep -Seconds 3}
 elseif($s.viewport){Cdp ('{"id":0,"method":"Emulation.setDeviceMetricsOverride","params":{"width":'+$s.viewport[0]+',"height":'+$s.viewport[1]+',"deviceScaleFactor":1,"mobile":false}}')|Out-Null}
 elseif($s.sleep){Start-Sleep -Milliseconds $s.sleep}
 elseif($s.shot){$d=(Cdp '{"id":0,"method":"Page.captureScreenshot","params":{"format":"png"}}'|ConvertFrom-Json).result.data;[IO.File]::WriteAllBytes("$OutDir\$($s.shot)",[Convert]::FromBase64String($d))}
 elseif($s.eval){$res=Eval $s.eval ([bool]$s.gesture);$name=if($s.out){$s.out}else{"step-$k.json"};[IO.File]::WriteAllText("$OutDir\$name",$res,(New-Object Text.UTF8Encoding($false)))}
 elseif($s.push){$bytes=[IO.File]::ReadAllBytes("$OutDir\$($s.push)");$ch=2097152;Eval 'self.__tcin=[];1' $false|Out-Null
  for($o=0;$o -lt $bytes.Length;$o+=$ch){$n=[Math]::Min($ch,$bytes.Length-$o);$b64=[Convert]::ToBase64String($bytes,$o,$n);Eval ('self.__tcin.push("'+$b64+'");1') $false|Out-Null}}
 elseif($s.save){$n=[int](((Eval $s.save.count $false)|ConvertFrom-Json).result.result.value);$fs=[IO.File]::Create("$OutDir\$($s.save.file)")
  for($i=0;$i -lt $n;$i++){$v=((Eval ($s.save.chunk -f $i) $false)|ConvertFrom-Json).result.result.value;$bytes=[Convert]::FromBase64String($v);$fs.Write($bytes,0,$bytes.Length)}
  $fs.Close()}
}
[IO.File]::WriteAllLines("$OutDir\network.tsv",$script:net.ToArray(),(New-Object Text.UTF8Encoding($false)))
$b=[Text.Encoding]::UTF8.GetBytes('{"id":2,"method":"Browser.close"}');try{$bws.SendAsync([ArraySegment[byte]]$b,'Text',$true,[Threading.CancellationToken]::None).Wait()}catch{}
'done'
'''


def dir_size(p: Path):
    return sum(f.stat().st_size for f in p.rglob('*') if f.is_file()) if p.exists() else 0


SERVERS = {'analysis': ('analysis_serve.py', 8766, '/api/videos'), 'yt-sync': ('yt_sync_serve.py', 8767, '/api/videos'),   # yt-sync: COEP 없는 2번 방식 확인 페이지 서버
           'realtime': ('realtime_serve.py', 8768, '/api/videos')}   # #56: 앱 + 검출 모델 같은 출처, COEP 없음


def run(steps_path: Path, out_dir: Path, allow_external=False, headed=False, timeout=3600, extra_flags=(), serve='analysis', allow_youtube=False):
    run_id = time.strftime('%Y%m%dT%H%M%S') + '-tc-' + uuid.uuid4().hex[:8]
    script, port, ready = SERVERS[serve]
    log = {'run_id': run_id, 'steps': str(steps_path.name), 'serve': serve, 'allow_external': allow_external, 'headed': headed, 'started': time.strftime('%Y-%m-%dT%H:%M:%S%z')}
    if [p for p in (port, CDP_PORT) if not AP.port_free(p)] or AP.windows_listeners([port, CDP_PORT]):
        raise SystemExit('포트 사용 중. 다른 프로세스를 종료하지 않는다.')
    profile_name = AP.PROFILE_PREFIX + run_id
    profile_win, profile_wsl = AP.TEMP_ROOT_WIN + '\\' + profile_name, AP.TEMP_ROOT_WSL / profile_name
    out_dir.mkdir(parents=True, exist_ok=True)
    out_dir = out_dir.resolve()
    if not out_dir.is_relative_to(OUT_ROOT.resolve()):
        raise SystemExit('녹화·결과는 analysis/work/tab-capture/ 아래에만 둔다')
    ps = (PS.replace('__STEPS__', AP.winpath(steps_path.resolve())).replace('__OUTDIR__', AP.winpath(out_dir))
          .replace('__CDP__', str(CDP_PORT)).replace('__RUNID__', run_id))
    server = chrome = None
    try:
        server = subprocess.Popen([sys.executable, '-u', str(ROOT / 'scripts' / script)], cwd=ROOT,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(40):
            try:
                urllib.request.urlopen(f'http://127.0.0.1:{port}{ready}', timeout=1).read(); break
            except OSError:
                time.sleep(.25)
        flags = [AP.CHROME, f'--remote-debugging-port={CDP_PORT}', '--remote-allow-origins=*', f'--user-data-dir={profile_win}',
                 '--no-first-run', '--no-default-browser-check', '--mute-audio', '--autoplay-policy=no-user-gesture-required',
                 '--auto-accept-this-tab-capture', '--enable-automation']
        flags += (['--window-position=-3000,0'] if headed else ['--headless=new']) + [f'--window-size={WINDOW[0]},{WINDOW[1]}']   # headed: 화면 밖 위치(사용자 화면을 가리지 않게)
        if not allow_external:   # --allow-youtube: analysis_probe와 같은 YouTube 재생 도메인만 이름 풀이 허용(#56)
            flags.append('--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1' + (AP.YT_EXCLUDE if allow_youtube else ''))
        flags += list(extra_flags) + ['about:blank']
        chrome = subprocess.Popen(flags, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        t0 = time.time()
        proc = AP.powershell(ps, timeout=timeout)
        log['seconds'] = round(time.time() - t0, 1)
        if proc.returncode != 0:
            raise SystemExit('PowerShell/CDP 실패: ' + proc.stdout.decode('cp949', 'replace')[-1500:] + proc.stderr.decode('cp949', 'replace')[-1500:])
        net = [l.split('\t') for l in (out_dir / 'network.tsv').read_text(encoding='utf-8-sig').splitlines() if l.strip()]
        ext = [n[1] for n in net if len(n) > 1 and not n[1].startswith(('http://127.0.0.1', 'data:', 'blob:', 'about:'))]
        log['external_requests'] = len(ext)
        log['external_hosts'] = sorted({u.split('/')[2] for u in ext if '://' in u})[:40]
        log['result'] = 'ok'
        return log
    except BaseException as error:
        log['result'] = f'error: {str(error)[:600]}'
        raise
    finally:
        time.sleep(1)
        log['stopped_own_chrome_pids'] = AP.stop_own_chrome(run_id)
        if chrome and chrome.poll() is None:
            chrome.terminate()
        if server:
            server.terminate()
            try:
                server.wait(5)
            except subprocess.TimeoutExpired:
                server.kill()
        time.sleep(2)
        log['profile_bytes_before_cleanup'] = dir_size(profile_wsl)
        AP.safe_remove(profile_wsl, AP.TEMP_ROOT_WSL, run_id, log, 'profile_cleanup')
        log['finished'] = time.strftime('%Y-%m-%dT%H:%M:%S%z')
        with (OUT_ROOT / 'runs.jsonl').open('a', encoding='utf-8') as f:
            f.write(json.dumps(log, ensure_ascii=False) + '\n')
        print(json.dumps(log, ensure_ascii=False))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('mode', choices=['steps'])
    ap.add_argument('steps')
    ap.add_argument('--out', default=str(OUT_ROOT / '_run'))
    ap.add_argument('--allow-external', action='store_true')
    ap.add_argument('--headed', action='store_true')
    ap.add_argument('--allow-youtube', action='store_true', help='YouTube 재생 도메인만 허용(#56). --allow-external은 모든 외부 허용')
    ap.add_argument('--timeout', type=int, default=3600)
    ap.add_argument('--serve', choices=sorted(SERVERS), default='analysis')
    ap.add_argument('--chrome-flag', action='append', default=[], help='추가 Chrome 실행 옵션(예: --auto-select-tab-capture-source-by-title=TCSRC)')
    a = ap.parse_args()
    OUT_ROOT.mkdir(parents=True, exist_ok=True)
    run(Path(a.steps), Path(a.out), a.allow_external, a.headed, a.timeout, extra_flags=a.chrome_flag, serve=a.serve, allow_youtube=a.allow_youtube)


if __name__ == '__main__':
    main()
