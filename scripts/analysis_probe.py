"""기존 Windows Chrome 디코더로 원본 영상 프레임을 읽는 무설치 측정 러너 (WSL에서 실행).

순서: 포트 확인 → scripts/serve_local.py(127.0.0.1) 기동 → Chrome headless(임시 별도 프로필)
→ Windows PowerShell 5.1로 CDP 연결 → analysis/browser/frame_probe.js 주입 → 식 평가
→ 결과 JSON 저장 → Chrome/서버 종료, 임시 프로필 삭제.

WSL2 NAT에서는 WSL이 Chrome의 CDP 포트에 직접 닿지 않으므로 Windows 쪽 PowerShell이 CDP를 다룬다.
사용 예:
  python3 scripts/analysis_probe.py capabilities
  python3 scripts/analysis_probe.py characterize --quarter 1 --start 20 --end 100
  python3 scripts/analysis_probe.py burst --quarter 1 --start 40 --count 13
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / 'analysis' / 'work'
PROBE_JS = ROOT / 'analysis' / 'browser' / 'frame_probe.js'
POWERSHELL = '/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe'
CHROME = '/mnt/c/Program Files/Google/Chrome/Application/chrome.exe'
SERVER_PORT = 8765
CDP_PORT = 9223
# 실행마다 고유 프로필을 이 루트 아래에 만든다. 정리는 이번 실행이 만든 고유 경로만 한다.
TEMP_ROOT_WIN = r'C:\Users\user\AppData\Local\Temp'
TEMP_ROOT_WSL = Path('/mnt/c/Users/user/AppData/Local/Temp')
PROFILE_PREFIX = 'lollolfc-analysis-probe-'
RUNS_ROOT = WORK / '_runs'
RUN_LOG = WORK / 'probe-runs.jsonl'
ANALYSIS_PORT = 8766
LAST_NETWORK = None
# 평가 계약의 비공개 후보 구간. 개발 측 측정에서 열지 않는다.
FORBIDDEN = [(300.0, 310.0), (600.0, 610.0)]

PS_TEMPLATE = r'''
$ProgressPreference='SilentlyContinue';$ErrorActionPreference='Stop'
$ProbeJs=[IO.File]::ReadAllText('__PROBE__',[Text.Encoding]::UTF8)
$Expr=[IO.File]::ReadAllText('__EXPR__',[Text.Encoding]::UTF8)
$Out='__OUT__'
$ver=$null;for($i=0;$i -lt 40 -and -not $ver;$i++){try{$ver=(Invoke-WebRequest -UseBasicParsing http://127.0.0.1:__CDP__/json/version).Content}catch{Start-Sleep -Milliseconds 250}}
if(-not $ver){throw 'CDP not reachable'}
$verObj=$ver|ConvertFrom-Json
$bws=New-Object System.Net.WebSockets.ClientWebSocket
$bws.ConnectAsync([Uri]$verObj.webSocketDebuggerUrl,[Threading.CancellationToken]::None).Wait()
$b=[Text.Encoding]::UTF8.GetBytes('{"id":1,"method":"Browser.getBrowserCommandLine"}');$bws.SendAsync([ArraySegment[byte]]$b,'Text',$true,[Threading.CancellationToken]::None).Wait()
$buf=New-Object byte[] 1048576;$r=$bws.ReceiveAsync([ArraySegment[byte]]$buf,[Threading.CancellationToken]::None).Result;$cmd=[Text.Encoding]::UTF8.GetString($buf,0,$r.Count)
if(-not $cmd.Contains('__RUNID__')){throw ('CDP browser is not this run''s browser: '+$cmd.Substring(0,[Math]::Min(300,$cmd.Length)))}
$pages=@(((Invoke-WebRequest -UseBasicParsing http://127.0.0.1:__CDP__/json/list).Content|ConvertFrom-Json)|Where-Object{$_.type -eq 'page' -and $_.url -eq 'about:blank'})
if($pages.Count -ne 1){throw ('expected exactly one about:blank page, got '+$pages.Count)}
$page=$pages[0]
$ws=New-Object System.Net.WebSockets.ClientWebSocket
$ws.ConnectAsync([Uri]$page.webSocketDebuggerUrl,[Threading.CancellationToken]::None).Wait()
$script:id=0
function Cdp([string]$json){
 $script:id++;$my=$script:id;$msg=$json.Replace('"id":0','"id":'+$my)
 $b=[Text.Encoding]::UTF8.GetBytes($msg);$ws.SendAsync([ArraySegment[byte]]$b,'Text',$true,[Threading.CancellationToken]::None).Wait()
 while($true){$buf=New-Object byte[] 4194304;$ms=New-Object IO.MemoryStream
  do{$r=$ws.ReceiveAsync([ArraySegment[byte]]$buf,[Threading.CancellationToken]::None).Result;$ms.Write($buf,0,$r.Count)}while(-not $r.EndOfMessage)
  $text=[Text.Encoding]::UTF8.GetString($ms.ToArray());if($text.StartsWith('{"id":'+$my+',')){return $text}
  if($text.Contains('"method":"Network.requestWillBeSent"') -or $text.Contains('"method":"Network.loadingFailed"')){$m=[regex]::Match($text,'"url":"([^"]*)"');$f=[regex]::Match($text,'"errorText":"([^"]*)"');$m2=[regex]::Match($text,'"method":"(Network\.[A-Za-z]+)"');$script:net.Add($m2.Groups[1].Value+"`t"+$m.Groups[1].Value+"`t"+$f.Groups[1].Value)}}
}
$script:net=New-Object System.Collections.Generic.List[string]
function JsStr([string]$s){return ($s|ConvertTo-Json -Compress)}
Cdp '{"id":0,"method":"Network.enable"}'|Out-Null
$navTries=0
do{$navTries++
 Cdp '{"id":0,"method":"Page.navigate","params":{"url":"http://127.0.0.1:__PORT__/__analysis_probe"}}'|Out-Null
 Start-Sleep -Seconds 2
 $loc=Cdp '{"id":0,"method":"Runtime.evaluate","params":{"expression":"location.href","returnByValue":true}}'
}while(-not $loc.Contains('http://127.0.0.1:__PORT__/__analysis_probe') -and $navTries -lt 5)
$script:net.Add("navigation`t$navTries`t"+$(if($loc.Contains('http://127.0.0.1:__PORT__/')){'ok'}else{'failed'}))
Cdp ('{"id":0,"method":"Runtime.evaluate","params":{"expression":'+(JsStr $ProbeJs)+',"returnByValue":true}}')|Out-Null
$res=Cdp ('{"id":0,"method":"Runtime.evaluate","params":{"expression":'+(JsStr $Expr)+',"awaitPromise":true,"returnByValue":true}}')
[IO.File]::WriteAllText($Out,$res,(New-Object Text.UTF8Encoding($false)))
[IO.File]::WriteAllLines('__NET__',$script:net.ToArray(),(New-Object Text.UTF8Encoding($false)))
$b=[Text.Encoding]::UTF8.GetBytes('{"id":2,"method":"Browser.close"}');try{$bws.SendAsync([ArraySegment[byte]]$b,'Text',$true,[Threading.CancellationToken]::None).Wait()}catch{}
'done'
'''


APP_TEMPLATE = r'''
$ProgressPreference='SilentlyContinue';$ErrorActionPreference='Stop'
$Expr=[IO.File]::ReadAllText('__EXPR__',[Text.Encoding]::UTF8)
$OutDir='__OUTDIR__'
$ver=$null;for($i=0;$i -lt 40 -and -not $ver;$i++){try{$ver=(Invoke-WebRequest -UseBasicParsing http://127.0.0.1:__CDP__/json/version).Content}catch{Start-Sleep -Milliseconds 250}}
if(-not $ver){throw 'CDP not reachable'}
$verObj=$ver|ConvertFrom-Json
$bws=New-Object System.Net.WebSockets.ClientWebSocket
$bws.ConnectAsync([Uri]$verObj.webSocketDebuggerUrl,[Threading.CancellationToken]::None).Wait()
$b=[Text.Encoding]::UTF8.GetBytes('{"id":1,"method":"Browser.getBrowserCommandLine"}');$bws.SendAsync([ArraySegment[byte]]$b,'Text',$true,[Threading.CancellationToken]::None).Wait()
$buf=New-Object byte[] 1048576;$r=$bws.ReceiveAsync([ArraySegment[byte]]$buf,[Threading.CancellationToken]::None).Result;$cmd=[Text.Encoding]::UTF8.GetString($buf,0,$r.Count)
if(-not $cmd.Contains('__RUNID__')){throw 'CDP browser is not this run''s browser'}
$pages=@(((Invoke-WebRequest -UseBasicParsing http://127.0.0.1:__CDP__/json/list).Content|ConvertFrom-Json)|Where-Object{$_.type -eq 'page' -and $_.url -eq 'about:blank'})
if($pages.Count -ne 1){throw ('expected exactly one about:blank page, got '+$pages.Count)}
$ws=New-Object System.Net.WebSockets.ClientWebSocket
$ws.ConnectAsync([Uri]$pages[0].webSocketDebuggerUrl,[Threading.CancellationToken]::None).Wait()
$script:id=0;$script:net=New-Object System.Collections.Generic.List[string]
function Cdp([string]$json){
 $script:id++;$my=$script:id;$msg=$json.Replace('"id":0','"id":'+$my)
 $b=[Text.Encoding]::UTF8.GetBytes($msg);$ws.SendAsync([ArraySegment[byte]]$b,'Text',$true,[Threading.CancellationToken]::None).Wait()
 while($true){$buf=New-Object byte[] 4194304;$ms=New-Object IO.MemoryStream
  do{$r=$ws.ReceiveAsync([ArraySegment[byte]]$buf,[Threading.CancellationToken]::None).Result;$ms.Write($buf,0,$r.Count)}while(-not $r.EndOfMessage)
  $text=[Text.Encoding]::UTF8.GetString($ms.ToArray());if($text.StartsWith('{"id":'+$my+',')){return $text}
  if($text.Contains('"method":"Network.requestWillBeSent"')){$m=[regex]::Match($text,'"url":"([^"]*)"');$script:net.Add("Network.requestWillBeSent`t"+$m.Groups[1].Value)}}
}
function JsStr([string]$s){return ($s|ConvertTo-Json -Compress)}
Cdp '{"id":0,"method":"Network.enable"}'|Out-Null
foreach($w in @(__WIDTHS__)){
 Cdp ('{"id":0,"method":"Emulation.setDeviceMetricsOverride","params":{"width":'+$w+',"height":__HEIGHT__,"deviceScaleFactor":1,"mobile":__MOBILE__}}')|Out-Null
 if('__MOBILE__' -eq 'true'){Cdp '{"id":0,"method":"Emulation.setTouchEmulationEnabled","params":{"enabled":true,"maxTouchPoints":5}}'|Out-Null}
 $tries=0;do{$tries++;Cdp '{"id":0,"method":"Page.navigate","params":{"url":"http://127.0.0.1:__PORT__/__APPQ__"}}'|Out-Null;Start-Sleep -Seconds 3;$loc=Cdp '{"id":0,"method":"Runtime.evaluate","params":{"expression":"location.href","returnByValue":true}}'}while(-not $loc.Contains('http://127.0.0.1:__PORT__/') -and $tries -lt 5)
 $res=Cdp ('{"id":0,"method":"Runtime.evaluate","params":{"expression":'+(JsStr $Expr)+',"awaitPromise":true,"returnByValue":true}}')
 # 선택: 점검 식이 {__input:[...]}를 돌려주면 신뢰된 입력(CDP Input)을 보내고 window.__checkContinue()로 이어 간다.
 $stage=0
 while($stage -lt 20){
  $v=($res|ConvertFrom-Json).result.result.value
  if(-not $v -or -not $v.__input){break}
  Cdp '{"id":0,"method":"Emulation.setFocusEmulationEnabled","params":{"enabled":true}}'|Out-Null
  foreach($ev in $v.__input){
   if($ev.kind -eq 'key'){
    $p=@{type='keyDown';key=$ev.key;code=$ev.code;windowsVirtualKeyCode=[int]$ev.vk;nativeVirtualKeyCode=[int]$ev.vk};if($ev.text){$p.text=$ev.text};if($ev.modifiers){$p.modifiers=[int]$ev.modifiers}
    Cdp ('{"id":0,"method":"Input.dispatchKeyEvent","params":'+($p|ConvertTo-Json -Compress)+'}')|Out-Null
    $p.type='keyUp';$p.Remove('text')
    Cdp ('{"id":0,"method":"Input.dispatchKeyEvent","params":'+($p|ConvertTo-Json -Compress)+'}')|Out-Null
   }elseif($ev.kind -eq 'click'){
    foreach($t in @('mouseMoved','mousePressed','mouseReleased')){$p=@{type=$t;x=[double]$ev.x;y=[double]$ev.y;button='left';clickCount=1};if($t -eq 'mouseMoved'){$p.button='none';$p.clickCount=0}
     Cdp ('{"id":0,"method":"Input.dispatchMouseEvent","params":'+($p|ConvertTo-Json -Compress)+'}')|Out-Null}
   }elseif($ev.kind -eq 'dblclick'){   # #38: 신뢰된 두 번 누르기(clickCount 1→2)
    $p=@{type='mouseMoved';x=[double]$ev.x;y=[double]$ev.y;button='none'};Cdp ('{"id":0,"method":"Input.dispatchMouseEvent","params":'+($p|ConvertTo-Json -Compress)+'}')|Out-Null
    foreach($c in 1,2){foreach($t in 'mousePressed','mouseReleased'){$p=@{type=$t;x=[double]$ev.x;y=[double]$ev.y;button='left';clickCount=$c};Cdp ('{"id":0,"method":"Input.dispatchMouseEvent","params":'+($p|ConvertTo-Json -Compress)+'}')|Out-Null}}
   }elseif($ev.kind -eq 'drag'){   # #33: 신뢰된 마우스 끌기 x,y → x2,y2 (steps번 나눠 이동)
    $n=[int]$ev.steps;if($n -lt 1){$n=8}
    $p=@{type='mouseMoved';x=[double]$ev.x;y=[double]$ev.y;button='none'};Cdp ('{"id":0,"method":"Input.dispatchMouseEvent","params":'+($p|ConvertTo-Json -Compress)+'}')|Out-Null
    $p=@{type='mousePressed';x=[double]$ev.x;y=[double]$ev.y;button='left';buttons=1;clickCount=1};Cdp ('{"id":0,"method":"Input.dispatchMouseEvent","params":'+($p|ConvertTo-Json -Compress)+'}')|Out-Null
    for($i=1;$i -le $n;$i++){$x=[double]$ev.x+([double]$ev.x2-[double]$ev.x)*$i/$n;$y=[double]$ev.y+([double]$ev.y2-[double]$ev.y)*$i/$n
     $p=@{type='mouseMoved';x=$x;y=$y;button='left';buttons=1};Cdp ('{"id":0,"method":"Input.dispatchMouseEvent","params":'+($p|ConvertTo-Json -Compress)+'}')|Out-Null;Start-Sleep -Milliseconds 16}
    $p=@{type='mouseReleased';x=[double]$ev.x2;y=[double]$ev.y2;button='left';buttons=0;clickCount=1};Cdp ('{"id":0,"method":"Input.dispatchMouseEvent","params":'+($p|ConvertTo-Json -Compress)+'}')|Out-Null
   }elseif($ev.kind -eq 'touchdrag' -or $ev.kind -eq 'tap'){   # #33: 신뢰된 터치(누르기만 하면 tap)
    $x2=$ev.x;$y2=$ev.y;$n=0;if($ev.kind -eq 'touchdrag'){$x2=$ev.x2;$y2=$ev.y2;$n=[int]$ev.steps;if($n -lt 1){$n=8}}
    Cdp ('{"id":0,"method":"Input.dispatchTouchEvent","params":'+(@{type='touchStart';touchPoints=@(@{x=[double]$ev.x;y=[double]$ev.y})}|ConvertTo-Json -Compress -Depth 4)+'}')|Out-Null
    for($i=1;$i -le $n;$i++){$x=[double]$ev.x+([double]$x2-[double]$ev.x)*$i/$n;$y=[double]$ev.y+([double]$y2-[double]$ev.y)*$i/$n
     Cdp ('{"id":0,"method":"Input.dispatchTouchEvent","params":'+(@{type='touchMove';touchPoints=@(@{x=$x;y=$y})}|ConvertTo-Json -Compress -Depth 4)+'}')|Out-Null;Start-Sleep -Milliseconds 16}
    Cdp ('{"id":0,"method":"Input.dispatchTouchEvent","params":'+(@{type='touchEnd';touchPoints=@()}|ConvertTo-Json -Compress -Depth 4)+'}')|Out-Null
   }
   if($ev.wait){Start-Sleep -Milliseconds ([int]$ev.wait)}
  }
  $res=Cdp '{"id":0,"method":"Runtime.evaluate","params":{"expression":"window.__checkContinue()","awaitPromise":true,"returnByValue":true}}'
  $stage++
 }
 [IO.File]::WriteAllText("$OutDir\check-$w.json",$res,(New-Object Text.UTF8Encoding($false)))
 $lm=(Cdp '{"id":0,"method":"Page.getLayoutMetrics"}'|ConvertFrom-Json).result.cssContentSize
 $h=[Math]::Min(6000,[Math]::Ceiling($lm.height))
 Cdp ('{"id":0,"method":"Emulation.setDeviceMetricsOverride","params":{"width":'+$w+',"height":'+$h+',"deviceScaleFactor":1,"mobile":__MOBILE__}}')|Out-Null
 Start-Sleep -Milliseconds 600
 $shot=(Cdp '{"id":0,"method":"Page.captureScreenshot","params":{"format":"png"}}'|ConvertFrom-Json).result.data
 [IO.File]::WriteAllBytes("$OutDir\shot-$w.png",[Convert]::FromBase64String($shot))
}
[IO.File]::WriteAllLines("$OutDir\network.tsv",$script:net.ToArray(),(New-Object Text.UTF8Encoding($false)))
$b=[Text.Encoding]::UTF8.GetBytes('{"id":2,"method":"Browser.close"}');try{$bws.SendAsync([ArraySegment[byte]]$b,'Text',$true,[Threading.CancellationToken]::None).Wait()}catch{}
'done'
'''


def release_query(release='', rels=()):
    """#47 기능 스위치 점검: --release live|dev, --rel 기능=상태 → 앱 주소 질의(release=…&rel_기능=상태)"""
    parts = []
    if release:
        if release not in ('live', 'dev'): raise SystemExit('--release는 live 또는 dev')
        parts.append('release=' + release)
    for r in rels:
        m = re.fullmatch(r'([a-z0-9-]{1,40})=(live|experimental|hidden)', r)
        if not m: raise SystemExit('--rel 형식: 기능=live|experimental|hidden (예 game-events=hidden)')
        parts.append(f'rel_{m.group(1)}={m.group(2)}')
    return '&'.join(parts)


def run_app_check(expr_path: Path, out_dir: Path, widths=(1440, 900, 480), cdp_port=CDP_PORT, app_port=SERVER_PORT, mobile=False, height=1000, app_query='', labels_test=False, release=''):
    """앱(serve_local, 8765)을 폭별로 열어 점검 식을 실행하고 전체 페이지를 캡처한다. 고유 임시 프로필·외부 차단·자기 프로세스만 정리."""
    run_id = time.strftime('%Y%m%dT%H%M%S') + '-' + uuid.uuid4().hex[:8]
    log = {'run_id': run_id, 'expr': f'appcheck {expr_path.name} {widths}', 'started': time.strftime('%Y-%m-%dT%H:%M:%S%z')}
    if [p for p in (app_port, cdp_port) if not port_free(p)] or windows_listeners([app_port, cdp_port]):
        raise SystemExit('포트 사용 중. 다른 프로세스를 종료하지 않는다.')
    profile_name = PROFILE_PREFIX + run_id
    profile_win, profile_wsl = TEMP_ROOT_WIN + '\\' + profile_name, TEMP_ROOT_WSL / profile_name
    out_dir.mkdir(parents=True, exist_ok=True)
    if app_query and not re.fullmatch(r'[A-Za-z0-9_=&-]{1,60}', app_query):   # #36: 예 dev=1(개발 모드). 따옴표·공백 금지
        raise SystemExit('--app-query 형식 오류')
    if release: app_query = '&'.join(x for x in (app_query, release) if x)   # #47: release_query()로 검사한 질의
    log['app_query'] = app_query
    server_env = None
    if labels_test:   # #36 후속: 채점 점검은 시험 정답 폴더로만(실제 analysis/work/labels에 쓰지 않음)
        tdir = out_dir / 'labels-test'
        if tdir.exists():
            shutil.rmtree(tdir)
        tdir.mkdir(parents=True)
        (tdir / 'TEST_LABELS').write_text('appcheck 시험 정답 폴더(#36). 실제 정답 아님.\n', encoding='utf-8')
        for h in (ROOT / 'analysis/work/labels').glob('holdout*.json'):
            shutil.copy2(h, tdir / h.name)
        server_env = dict(os.environ, LOLLOLFC_LABELS_DIR=str(tdir))
        log['labels_dir'] = str(tdir)
    ps = (APP_TEMPLATE.replace('__MOBILE__', 'true' if mobile else 'false').replace('__HEIGHT__', str(int(height))).replace('__EXPR__', winpath(expr_path)).replace('__OUTDIR__', winpath(out_dir)).replace('__CDP__', str(cdp_port))
          .replace('__APPQ__', ('?' + app_query) if app_query else '').replace('__PORT__', str(app_port)).replace('__RUNID__', run_id).replace('__WIDTHS__', ','.join(map(str, widths))))
    server = chrome = None
    try:
        server = subprocess.Popen([sys.executable, '-u', str(ROOT / 'scripts' / 'serve_local.py')] + (['--port', str(app_port)] if app_port != SERVER_PORT else []), cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=server_env)
        for attempt in range(40):
            try:
                urllib.request.urlopen(f'http://127.0.0.1:{app_port}/api/videos', timeout=1).read(); break
            except OSError:
                time.sleep(.25)
        else:
            raise SystemExit(f'서버 준비 실패 server.poll()={server.poll()}')
        chrome = subprocess.Popen([CHROME, '--headless=new', '--enable-automation', f'--remote-debugging-port={cdp_port}', '--remote-allow-origins=*',
                                   f'--user-data-dir={profile_win}', '--no-first-run', '--no-default-browser-check', '--mute-audio',
                                   '--autoplay-policy=no-user-gesture-required', '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1' + (YT_EXCLUDE if ALLOW_YOUTUBE else ''), 'about:blank'],
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        proc = powershell(ps, timeout=900)
        if proc.returncode != 0:
            raise SystemExit('PowerShell/CDP 실패: ' + proc.stderr.decode('cp949', 'replace')[-2000:])
        net = [l.split('\t') for l in (out_dir / 'network.tsv').read_text(encoding='utf-8-sig').splitlines() if l.strip()]
        log['external_requests'] = sum(1 for n in net if len(n) > 1 and not n[1].startswith(('http://127.0.0.1', 'data:', 'blob:', 'about:')))
        log['result'] = 'ok'
        return log
    except BaseException as error:
        log['result'] = f'error: {str(error)[:300]}'
        raise
    finally:
        time.sleep(1)
        log['stopped_own_chrome_pids'] = stop_own_chrome(run_id)
        if chrome and chrome.poll() is None:
            chrome.terminate()
        if server:
            server.terminate()
            try:
                server.wait(5)
            except subprocess.TimeoutExpired:
                server.kill()
        time.sleep(1)
        safe_remove(profile_wsl, TEMP_ROOT_WSL, run_id, log, 'profile_cleanup')
        log['finished'] = time.strftime('%Y-%m-%dT%H:%M:%S%z')
        with RUN_LOG.open('a', encoding='utf-8') as f:
            f.write(json.dumps(log, ensure_ascii=False) + '\n')


def port_free(port):
    with socket.socket() as sock:
        sock.settimeout(.3)
        return sock.connect_ex(('127.0.0.1', port)) != 0


def powershell(script: str, timeout=120):
    enc = base64.b64encode(script.encode('utf-16-le')).decode()
    return subprocess.run([POWERSHELL, '-NoProfile', '-NonInteractive', '-EncodedCommand', enc],
                          capture_output=True, timeout=timeout)


def windows_listeners(ports):
    """Windows 쪽에서 해당 포트를 LISTEN 중인 (port, pid) 목록. 읽기 전용."""
    ps = ("$ProgressPreference='SilentlyContinue';Get-NetTCPConnection -State Listen -ErrorAction SilentlyContinue | "
          f"Where-Object {{ @({','.join(map(str, ports))}) -contains $_.LocalPort }} | ForEach-Object {{ \"$($_.LocalPort) $($_.OwningProcess)\" }}")
    out = powershell(ps).stdout.decode('cp949', 'replace').split()
    return [(int(out[i]), int(out[i + 1])) for i in range(0, len(out) - 1, 2)]


def stop_own_chrome(run_id):
    """명령줄에 이번 실행 고유 ID가 있는 chrome.exe만 종료한다."""
    ps = ("$ProgressPreference='SilentlyContinue';Get-CimInstance Win32_Process -Filter \"Name='chrome.exe'\" | "
          f"Where-Object {{ $_.CommandLine -like '*{run_id}*' }} | ForEach-Object {{ Stop-Process -Id $_.ProcessId -ErrorAction SilentlyContinue; $_.ProcessId }}")
    return powershell(ps).stdout.decode('cp949', 'replace').split()


def safe_remove(path: Path, root: Path, must_contain: str, log: dict, key: str):
    """이번 실행이 만든 고유 경로만, 허용 루트 바로 아래이고 고유 ID를 포함할 때만 삭제한다."""
    try:
        resolved, root_resolved = path.resolve(), root.resolve()
        if resolved.parent != root_resolved or must_contain not in resolved.name:
            log[key] = f'보존(검사 불일치): {resolved}'
            return
        if not resolved.exists():
            log[key] = f'없음: {resolved}'
            return
        shutil.rmtree(resolved)
        log[key] = f'삭제(이번 실행 생성): {resolved}'
    except OSError as error:
        log[key] = f'삭제 실패, 보존: {path} ({error})'


def winpath(p: Path) -> str:
    return subprocess.check_output(['wslpath', '-w', str(p)], text=True).strip()


# #64 원스FC 밖 영상(--video): 1280x720 캔버스에 줄여 그리고 25fps 격자 프레임을 쓴다(frame_probe.js open). 평가 보호 구간은 원스FC 시각이라 적용하지 않는다.
OTHER_FRAME = {'width': 1280, 'height': 720, 'maxGap': 0.07}   # maxGap: 원본 프레임 간격 최대 40/600초 + 여유
FRAME = [None]


def video_name(quarter, video=None):
    if video:
        p = (ROOT / 'video' / video).resolve()
        if not p.is_relative_to((ROOT / 'video').resolve()) or not p.is_file():
            raise SystemExit(f'video/ 아래 파일이 아니다: {video}')
        FRAME[0] = OTHER_FRAME
        return video
    inv = json.loads((ROOT / 'docs' / 'video-inventory.json').read_text(encoding='utf-8-sig'))
    return next(v['name'] for v in inv if f' {quarter}Q ' in v['name'])


# #40 YouTube 링크 재생 점검 전용(--allow-youtube): 재생에 필요한 YouTube 도메인만 이름 풀이를 허용한다. 기본은 모든 외부 차단 그대로
ALLOW_YOUTUBE = False
YT_EXCLUDE = ''.join(f', EXCLUDE {h}' for h in ('www.youtube.com', 'youtube.com', 'www.youtube-nocookie.com', '*.googlevideo.com', 'i.ytimg.com', 's.ytimg.com', 'yt3.ggpht.com', 'fonts.gstatic.com', 'www.gstatic.com', 'jnn-pa.googleapis.com'))
ALLOWED = set()   # --allow-validation 1 일 때만 (300.0, 310.0) 추가(1Q–4Q detect). holdout은 어떤 옵션으로도 열지 않는다.


def validation_allowance(allow, quarter, mode):
    """--allow-validation 판정. 1 + 쿼터 1–4 + detect일 때만 (300,310)을 연다. holdout (600,610)은 절대 열지 않는다."""
    if not allow:
        return set()
    # PM 결정: 1Q(2026-11-16), 2Q–4Q 확장(2026-11-18, qitem-20261118012836). 독립 평가 산출 전용.
    if allow != 1 or quarter not in (1, 2, 3, 4) or mode != 'detect':
        raise SystemExit('--allow-validation 1 은 1Q–4Q detect에서만 쓸 수 있다.')
    return {(300.0, 310.0)}


def check_interval(t0, t1):
    if FRAME[0]:
        return
    for a, b in FORBIDDEN:
        if (a, b) in ALLOWED:
            continue
        if t0 < b and t1 > a:
            raise SystemExit(f'구간 [{t0},{t1})는 평가 후보 [{a},{b})와 겹쳐 열지 않는다.')


RUN_PORT = [SERVER_PORT]   # --server-port로 바꾼다(사용자 앱 서버가 8765를 쓸 때)


def run_eval(expr: str, out: Path, timeout=1800, server_script='serve_local.py', port=None, server_args=()):
    port = port or RUN_PORT[0]
    if FRAME[0]:
        expr = f'(probe.setFrame({json.dumps(FRAME[0])}),{expr})'
    run_id = time.strftime('%Y%m%dT%H%M%S') + '-' + uuid.uuid4().hex[:8]
    log = {'run_id': run_id, 'expr': expr[:300], 'started': time.strftime('%Y-%m-%dT%H:%M:%S%z')}
    busy = [p for p in (port, CDP_PORT) if not port_free(p)]
    win_busy = windows_listeners([port, CDP_PORT])
    if busy or win_busy:
        raise SystemExit(f'포트 사용 중 (WSL {busy}, Windows {win_busy}). 다른 프로세스를 종료하지 않는다.')
    profile_name = PROFILE_PREFIX + run_id
    profile_win, profile_wsl = TEMP_ROOT_WIN + '\\' + profile_name, TEMP_ROOT_WSL / profile_name
    run_dir = RUNS_ROOT / run_id
    if profile_wsl.exists() or run_dir.exists():
        raise SystemExit('고유 경로가 이미 존재해 중단한다: ' + str(profile_wsl if profile_wsl.exists() else run_dir))
    run_dir.mkdir(parents=True)
    log['created'] = {'run_dir': str(run_dir), 'profile': profile_win}
    expr_file, raw, net = run_dir / 'expr.js', run_dir / 'cdp-result.json', run_dir / 'network.tsv'
    server = chrome = None
    try:
        expr_file.write_text(expr, encoding='utf-8')
        ps = (PS_TEMPLATE.replace('__PROBE__', winpath(PROBE_JS)).replace('__EXPR__', winpath(expr_file))
              .replace('__OUT__', winpath(raw)).replace('__CDP__', str(CDP_PORT)).replace('__PORT__', str(port))
              .replace('__RUNID__', run_id).replace('__NET__', winpath(run_dir) + '\\network.tsv'))
        server = subprocess.Popen([sys.executable, '-u', str(ROOT / 'scripts' / server_script)] + (['--port', str(port)] if port != SERVER_PORT else []) + list(server_args), cwd=ROOT,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        log['server_pid'] = server.pid
        for attempt in range(40):
            try:
                urllib.request.urlopen(f'http://127.0.0.1:{port}/api/videos', timeout=1).read(); break
            except OSError:
                time.sleep(.25)
        else:
            raise SystemExit(f'WSL 쪽 서버 준비 확인 실패(40회). server.poll()={server.poll()}')
        log['wsl_server_ready_attempts'] = attempt + 1
        chrome = subprocess.Popen([CHROME, '--headless=new', '--enable-automation', f'--remote-debugging-port={CDP_PORT}',
                                   '--remote-allow-origins=*', f'--user-data-dir={profile_win}', '--no-first-run',
                                   '--no-default-browser-check', '--mute-audio',
                                   '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1', 'about:blank'],
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        started = time.time()
        proc = powershell(ps, timeout=timeout)
        elapsed = time.time() - started
        if proc.returncode != 0 or not raw.exists():
            raise SystemExit('PowerShell/CDP 실패: ' + proc.stdout.decode('cp949', 'replace')[-2000:] + proc.stderr.decode('cp949', 'replace')[-2000:])
        msg = json.loads(raw.read_text(encoding='utf-8'))
        result = msg.get('result', {})
        if 'exceptionDetails' in result or 'error' in msg:
            raise SystemExit('페이지 예외: ' + json.dumps(result.get('exceptionDetails') or msg.get('error'), ensure_ascii=False)[:3000])
        log['result'] = 'ok'
        network = [line.split('\t') for line in net.read_text(encoding='utf-8-sig').splitlines() if line.strip()] if net.exists() else None
        log['network_events'] = None if network is None else len(network)
        log['external_requests'] = None if network is None else sum(1 for n in network if n[0] == 'Network.requestWillBeSent' and len(n) > 1 and not n[1].startswith(('http://127.0.0.1', 'data:', 'blob:', 'about:')))
        global LAST_NETWORK
        LAST_NETWORK = network
        return result['result'].get('value'), elapsed
    except BaseException as error:
        log['result'] = f'error: {str(error)[:500]}'
        try:
            log['network_on_error'] = net.read_text(encoding='utf-8-sig').splitlines()[:40] if net.exists() else None
        except OSError:
            pass
        raise
    finally:
        time.sleep(1)
        log['stopped_own_chrome_pids'] = stop_own_chrome(run_id)
        if chrome and chrome.poll() is None:
            chrome.terminate()
        if server:
            server.terminate()
            try:
                server.wait(5)
            except subprocess.TimeoutExpired:
                server.kill()
        time.sleep(1)
        safe_remove(profile_wsl, TEMP_ROOT_WSL, run_id, log, 'profile_cleanup')
        safe_remove(run_dir, RUNS_ROOT, run_id, log, 'run_dir_cleanup')
        log['finished'] = time.strftime('%Y-%m-%dT%H:%M:%S%z')
        with RUN_LOG.open('a', encoding='utf-8') as f:
            f.write(json.dumps(log, ensure_ascii=False) + '\n')


def save_jpegs(items, folder: Path, prefix):
    folder.mkdir(parents=True, exist_ok=True)
    for it in items:
        b64 = it.pop('b64')
        name = f"{prefix}_f{it.get('requestedIndex', it.get('index')):06d}.jpg"
        (folder / name).write_bytes(base64.b64decode(b64))
        it['file'] = str((folder / name).relative_to(ROOT))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('mode', choices=['capabilities', 'characterize', 'burst', 'crop', 'detect', 'turfring', 'sheet', 'colors', 'feats', 'judgecheck', 'appcheck', 'roidetect'])
    ap.add_argument('--quarter', type=int, choices=[1, 2, 3, 4])
    ap.add_argument('--video', default='', help='#64 원스FC 밖 영상: video/ 아래 경로(예 261206_01/WIZZ6811.MOV). 1280x720·25fps 격자로 읽는다')
    ap.add_argument('--start', type=float)
    ap.add_argument('--end', type=float)
    ap.add_argument('--count', type=int, default=13)
    ap.add_argument('--frame', type=int, help='crop: 프레임 index')
    ap.add_argument('--rect', action='append', default=[], help='crop: x,y,w,h (원본 픽셀)')
    ap.add_argument('--zoom', type=int, default=6)
    ap.add_argument('--reviewer-tuning', action='store_true', help='detect: reviewer가 공개한 q*-tuning-*.png도 처리')
    ap.add_argument('--overlay-every', type=int, default=50)
    ap.add_argument('--provider', default='webgpu', choices=['webgpu', 'wasm'])
    ap.add_argument('--normalize', action='store_true')
    ap.add_argument('--items', help='turfring: [{index, points:[[x,y,size]]}] JSON 파일')
    ap.add_argument('--out', help='turfring: 결과 JSON 경로')
    ap.add_argument('--cdp-port', type=int, default=CDP_PORT, help='appcheck: 다른 실행과 겹치지 않는 CDP 포트')
    ap.add_argument('--allow-youtube', action='store_true', help='appcheck: #40 YouTube 재생 도메인만 외부 이름 풀이 허용(기본 차단)')
    ap.add_argument('--allow-validation', type=int, default=0, help='1 = 1Q–4Q validation [300,310) 처리 허용(detect, 독립 평가 산출 전용). holdout은 항상 금지')
    ap.add_argument('--check-script', default='tests/app_board_check.js', help='appcheck: 실행할 점검 식 파일')
    ap.add_argument('--check-arg', default='', help='appcheck: 점검 식의 __CHECK_ARG__ 자리에 넣을 JSON 값')
    ap.add_argument('--widths', default='1440,900,480', help='appcheck: 폭 목록')
    ap.add_argument('--mobile', action='store_true', help='appcheck: 모바일·터치 에뮬레이션(pointer:coarse 확인용, #27)')
    ap.add_argument('--height', type=int, default=1000, help='appcheck: 뷰포트 높이(기본 1000, #27 비교 배치 확인은 844)')
    ap.add_argument('--region', default='', help='feats: 상체 측정 영역 박스 비율 x0,x1,y0,y1(기본 .25,.75,.18,.48)')
    ap.add_argument('--server-port', type=int, default=SERVER_PORT, help='serve_local 기반 측정 모드의 서버 포트(기본 8765)')
    ap.add_argument('--labels-test', action='store_true', help='appcheck: 서버를 시험 정답 폴더(--out/labels-test, TEST_LABELS 표식)로 띄운다. 채점 점검은 이것 없이 돌지 않는다(#36)')
    ap.add_argument('--app-query', default='', help='appcheck: 앱 주소 뒤에 붙일 질의(예: dev=1 → /?dev=1, #36 개발 모드)')
    ap.add_argument('--classes', default='sports_ball', help='roidetect: 남길 종류(쉼표, 예 person,sports_ball). #45')
    ap.add_argument('--release', default='', help='appcheck: #47 기능 스위치 설정 live(release.json 그대로) | dev(숨김 기능도 실험으로). 없으면 서버 폴더 설정')
    ap.add_argument('--rel', action='append', default=[], help='appcheck: #47 기능 상태 덮어쓰기 기능=live|experimental|hidden (여러 번)')
    ap.add_argument('--app-port', type=int, default=SERVER_PORT, help='appcheck: 점검용 앱 서버 포트(8765를 사용자 앱이 쓰고 있을 때 다른 포트)')
    ap.add_argument('--keep-raw', action='store_true', help='detect: NMS 전 공 후보 보존(진단용)')
    ap.add_argument('--frame-step', type=int, default=1, help='detect: 프레임 간격(공 5fps 표본이면 5)')
    ap.add_argument('--with-motion', action='store_true', help='detect: 같은 디코드에서 프레임별 카메라 움직임도 계산')
    ap.add_argument('--seed-prev', action='store_true', help='detect: 시작 직전 프레임으로 움직임 기준을 잡는다(청크 이어 붙이기)')
    ap.add_argument('--detect-out', help='detect: 결과 폴더를 직접 지정(일괄 처리용)')
    ap.add_argument('--min-score', type=float, default=0.05)
    ap.add_argument('--modes', default='full,tile2x2', help='detect: 입력 방식 목록(full,tile2x2,sq560,sq420)')
    ap.add_argument('--wasm-files', default='jsep', choices=['jsep', 'default'], help='detect: 승인된 jsep 파일 명시 지정(기본)')
    ap.add_argument('--step', type=int, default=5, help='측정 간격(프레임)')
    ap.add_argument('--save-every', type=int, default=50, help='JPEG 저장 간격(프레임)')
    a = ap.parse_args()
    RUN_PORT[0] = a.server_port
    global ALLOW_YOUTUBE
    ALLOW_YOUTUBE = a.allow_youtube
    ALLOWED.update(validation_allowance(a.allow_validation, a.quarter, a.mode))
    if a.mode == 'appcheck':
        expr = ROOT / a.check_script
        text = expr.read_text(encoding='utf-8')
        if a.check_arg or '__CHECK_LIB__' in text:
            if a.check_arg:
                json.loads(a.check_arg)
                text = text.replace('__CHECK_ARG__', a.check_arg)
            # 점검 공통 도우미(tests/check_lib.js, #49)를 식으로 넣는다
            text = text.replace('__CHECK_LIB__', (ROOT / 'tests' / 'check_lib.js').read_text(encoding='utf-8').strip())
            Path(a.out).mkdir(parents=True, exist_ok=True)
            gen = Path(a.out).resolve() / 'check-expr.js'
            gen.write_text(text, encoding='utf-8')
            expr = gen
        log = run_app_check(expr, Path(a.out).resolve(), widths=tuple(int(w) for w in a.widths.split(',')), cdp_port=a.cdp_port, app_port=a.app_port, mobile=a.mobile, height=a.height, app_query=a.app_query, labels_test=a.labels_test, release=release_query(a.release, a.rel))
        print(json.dumps(log, ensure_ascii=False))
        for f in sorted(Path(a.out).glob('check-*.json')):
            msg = json.loads(f.read_text(encoding='utf-8'))
            r = msg.get('result', {})
            print(f.name, json.dumps(r.get('result', {}).get('value') or r.get('exceptionDetails'), ensure_ascii=False)[:3000])
        return
    if a.mode == 'judgecheck':
        # 판정 도구 점검: 반드시 시험용 판정 폴더(--out)를 쓴다. 실제 qa/human-judgments에는 쓰지 않는다.
        test_dir = Path(a.out).resolve()
        if test_dir.is_relative_to((ROOT / 'qa').resolve()):
            raise SystemExit('시험 판정 폴더는 qa/ 밖이어야 한다')
        test_dir.mkdir(parents=True, exist_ok=True)
        expr = (ROOT / 'tests' / 'analysis' / 'judge_browser_check.js').read_text(encoding='utf-8')
        value, elapsed = run_eval(expr, WORK, server_script='analysis_serve.py', port=ANALYSIS_PORT, server_args=('--judgments-dir', str(test_dir)))
        for b, r in value['bundles'].items():
            for k in ('shot', 'shotBefore', 'shotNoBoxes'):
                if k in r:
                    (test_dir / f'judge_{b}_{k}.jpg').write_bytes(base64.b64decode(r.pop(k)))
        (test_dir / 'judgecheck.json').write_text(json.dumps(value, ensure_ascii=False, indent=1), encoding='utf-8')
        print(json.dumps(value, ensure_ascii=False, indent=1)); print('network', LAST_NETWORK and [n for n in LAST_NETWORK if n[0] == 'Network.requestWillBeSent' and not n[1].startswith(('http://127.0.0.1', 'data:', 'blob:'))])
        return
    if a.mode == 'capabilities':
        value, elapsed = run_eval('probe.capabilities()', WORK / 'capabilities.json')
        (WORK / 'capabilities.json').write_text(json.dumps(value, ensure_ascii=False, indent=1), encoding='utf-8')
        print(json.dumps(value, ensure_ascii=False, indent=1))
        return
    name = video_name(a.quarter, a.video)
    if a.mode == 'detect':
        check_interval(a.start, a.end)
        reviewer = []
        if a.reviewer_tuning:
            man = json.loads((ROOT / 'qa' / 'vision-accuracy' / 'manifest.json').read_text(encoding='utf-8-sig'))
            for smp in man['samples'] + man.get('phase0b_samples_extension', []):
                if smp.get('split') != 'tuning':
                    continue
                rel = smp['image_path']
                reviewer.append({'url': '/' + rel, 'image_path': rel, 'sha256': smp['image_sha256'], 'quarter': smp['quarter'],
                                 'video_path': smp['video_path'], 'decoded_pts_s': smp['decoded_pts_s'],
                                 'pts_ticks': round(smp['decoded_pts_s'] * 12800), 'overlay': rel.endswith('-30.png')})
        cfg = {'video': name, 'quarter': a.quarter, 'startIndex': round(a.start * 25), 'endIndex': round(a.end * 25),
               'modes': a.modes.split(','), 'overlayEvery': a.overlay_every, 'reviewer': reviewer,
               'provider': a.provider, 'normalize': a.normalize, 'wasmFiles': a.wasm_files, 'keepRaw': a.keep_raw, 'minScore': a.min_score,
               'step': a.frame_step, 'withMotion': a.with_motion,
               'seedIndex': (round(a.start * 25) - 1) if a.seed_prev and round(a.start * 25) > 0 else None, 'frame': FRAME[0]}
        if cfg['seedIndex'] is not None:
            check_interval(cfg['seedIndex'] / 25, cfg['seedIndex'] / 25 + .04)
        expr = f"(async()=>{{const m=await import('/analysis/browser/detect_run.mjs');return await m.experiment({json.dumps(cfg, ensure_ascii=False)});}})()"
        t0 = time.time()
        value, elapsed = run_eval(expr, WORK, timeout=5400, server_script='analysis_serve.py', port=ANALYSIS_PORT)
        out_dir = Path(a.detect_out).resolve() if a.detect_out else WORK / 'detect' / time.strftime('%Y%m%dT%H%M%S')
        out_dir.mkdir(parents=True, exist_ok=True)
        for k, ov in enumerate(value.pop('overlays', [])):
            tag = f"{ov['kind']}_{ov.get('index', Path(ov.get('image', 'x')).stem)}_{ov['mode']}"
            (out_dir / f'overlay_{tag}.jpg').write_bytes(base64.b64decode(ov.pop('b64')))
        value['wallSeconds'] = round(elapsed, 1)
        value['network'] = LAST_NETWORK
        t1 = time.time()
        (out_dir / 'detections.json').write_text(json.dumps(value, ensure_ascii=False), encoding='utf-8')
        value['saveSeconds'] = round(time.time() - t1, 2)
        (out_dir / 'run-meta.json').write_text(json.dumps({k: value.get(k) for k in ('load', 'warmupFirstRunMs', 'secondRunMs', 'normalization', 'normalizeUsed', 'wallSeconds', 'saveSeconds', 'startedIso', 'finishedIso', 'ballRule', 'ignoreRegions')}, ensure_ascii=False, indent=1), encoding='utf-8')
        print(out_dir.relative_to(ROOT))
        print(json.dumps({'load': value.get('load'), 'frames': len(value.get('frames', [])), 'reviewer': len(value.get('reviewerFrames', [])),
                          'normalization': value.get('normalization'), 'warmup': value.get('warmupFirstRunMs'), 'second': value.get('secondRunMs'),
                          'wall': value['wallSeconds'], 'network_events': None if LAST_NETWORK is None else len(LAST_NETWORK)}, ensure_ascii=False, indent=1))
        return
    if a.mode == 'roidetect':   # #22 E: 프레임별 지정 영역만 검출(--items [{index, rois:[{x,y,w,h}]}], --detect-out 폴더)
        items = json.loads(Path(a.items).read_text(encoding='utf-8'))
        for it in items:
            check_interval(it['index'] / 25, it['index'] / 25 + .04)
        cfg = {'video': name, 'quarter': a.quarter, 'provider': a.provider, 'wasmFiles': a.wasm_files, 'minScore': a.min_score, 'items': items, 'classes': a.classes.split(',')}
        expr = f"(async()=>{{const m=await import('/analysis/browser/detect_run.mjs');return await m.roiRun({json.dumps(cfg, ensure_ascii=False)});}})()"
        value, elapsed = run_eval(expr, WORK, timeout=7200, server_script='analysis_serve.py', port=ANALYSIS_PORT)
        out_dir = Path(a.detect_out).resolve() if a.detect_out else WORK / 'roidetect' / time.strftime('%Y%m%dT%H%M%S')
        out_dir.mkdir(parents=True, exist_ok=True)
        value['wallSeconds'] = round(elapsed, 1); value['network'] = LAST_NETWORK
        (out_dir / 'detections.json').write_text(json.dumps(value, ensure_ascii=False), encoding='utf-8')
        print(out_dir.relative_to(ROOT), json.dumps({'load': (value.get('load') or {}).get('ok'), 'frames': len(value.get('frames', [])), 'aligned': sum(f.get('aligned', False) for f in value.get('frames', [])), 'wall': value['wallSeconds'],
                                                   'network_events': None if LAST_NETWORK is None else len(LAST_NETWORK)}, ensure_ascii=False))
        return
    if a.mode == 'colors':
        items = json.loads(Path(a.items).read_text(encoding='utf-8'))
        for it in items:
            check_interval(it['index'] / 25, it['index'] / 25 + .04)
        value, elapsed = run_eval(f'probe.boxColors({json.dumps(name)},{json.dumps(items)})', WORK)
        Path(a.out).write_text(json.dumps({'wallSeconds': round(elapsed, 1), 'rows': value}, ensure_ascii=False), encoding='utf-8')
        print(a.out, len(value), 'frames', 'aligned', sum(r['aligned'] for r in value))
        return
    if a.mode == 'feats':   # 팀 구분용 상체 색 특징(analysis/team_colors.py가 items를 만든다)
        items = json.loads(Path(a.items).read_text(encoding='utf-8'))
        for it in items:
            check_interval(it['index'] / 25, it['index'] / 25 + .04)
        value, elapsed = run_eval(f'probe.boxFeats({json.dumps(name)},{json.dumps(items)},{json.dumps([float(v) for v in a.region.split(",")] if a.region else None)})', WORK, timeout=7200, port=8768)  # 8765는 사용자 앱 서버가 쓸 수 있어 피한다
        Path(a.out).write_text(json.dumps({'wallSeconds': round(elapsed, 1), 'rows': value}, ensure_ascii=False), encoding='utf-8')
        print(a.out, len(value), 'frames', 'aligned', sum(r['aligned'] for r in value), 'wall', round(elapsed, 1))
        return
    if a.mode == 'sheet':
        items = json.loads(Path(a.items).read_text(encoding='utf-8'))
        for it in items:
            check_interval(it['index'] / 25, it['index'] / 25 + .04)
        value, elapsed = run_eval(f'probe.sheet({json.dumps(name)},{json.dumps(items)})', WORK)
        Path(a.out).write_bytes(base64.b64decode(value.pop('b64')))
        Path(a.out).with_suffix('.json').write_text(json.dumps(value, ensure_ascii=False, indent=1), encoding='utf-8')
        print(a.out, len(value['meta']), 'cells', 'aligned', sum(m['aligned'] for m in value['meta']))
        return
    if a.mode == 'turfring':
        items = json.loads(Path(a.items).read_text(encoding='utf-8'))
        for it in items:
            check_interval(it['index'] / 25, it['index'] / 25 + .04)
        value, elapsed = run_eval(f'probe.turfRing({json.dumps(name)},{json.dumps(items)})', WORK)
        Path(a.out).write_text(json.dumps({'wallSeconds': round(elapsed, 1), 'rows': value}, ensure_ascii=False), encoding='utf-8')
        print(a.out, len(value), 'frames', round(elapsed, 1), 's')
        return
    if a.mode == 'crop':
        t = a.frame / 25
        check_interval(t, t + .04)
        rects = [[int(v) for v in r.split(',')] for r in a.rect]
        value, _ = run_eval(f'probe.crop({json.dumps(name)},{a.frame},{json.dumps(rects)},{a.zoom})', WORK)
        folder = WORK / 'crops'
        folder.mkdir(parents=True, exist_ok=True)
        for c in value.pop('crops'):
            x, y, w, h = c['rect']
            path = folder / f'q{a.quarter}_f{a.frame:06d}_{x}_{y}_{w}x{h}.png'
            path.write_bytes(base64.b64decode(c['b64']))
            print(path.relative_to(ROOT))
        print(json.dumps(value))
        return
    if a.mode == 'characterize':
        check_interval(a.start, a.end)
        expr = f'probe.characterize({json.dumps(name)},{a.start},{a.end},{a.step},{a.save_every})'
        value, elapsed = run_eval(expr, WORK)
        save_jpegs(value['saved'], WORK / 'frames' / f'q{a.quarter}', f'q{a.quarter}')
        value['wallSeconds'] = round(elapsed, 1)
        out = WORK / f'characterize_q{a.quarter}_{int(a.start)}_{int(a.end)}.json'
        out.write_text(json.dumps(value, ensure_ascii=False, indent=1), encoding='utf-8')
        print(out.relative_to(ROOT), len(value['rows']), 'rows', len(value['saved']), 'jpegs', value['elapsedMs'], 'ms')
    else:
        end = a.start + a.count / 25
        check_interval(a.start, end)
        expr = f'probe.burst({json.dumps(name)},{a.start},{a.count})'
        value, elapsed = run_eval(expr, WORK)
        save_jpegs(value, WORK / 'bursts' / f'q{a.quarter}_{a.start:g}', f'q{a.quarter}')
        out = WORK / f'burst_q{a.quarter}_{a.start:g}.json'
        out.write_text(json.dumps(value, ensure_ascii=False, indent=1), encoding='utf-8')
        print(out.relative_to(ROOT), len(value), 'frames', 'aligned', sum(1 for v in value if v['aligned']))


if __name__ == '__main__':
    main()
