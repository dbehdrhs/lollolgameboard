$ErrorActionPreference = 'Stop'
$videoProjectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '../..')).Path
$videoPageUrl = ([System.Uri](Join-Path $PSScriptRoot 'contact-sheet.html')).AbsoluteUri
$videoBrowserArgs = @('--headless','--disable-gpu','--no-first-run','--no-default-browser-check','--remote-debugging-port=9467','--remote-debugging-address=127.0.0.1','--user-data-dir=C:\Users\user\AppData\Local\Temp\lollolfc-video-inspection-cdp','--window-size=1340,1900',$videoPageUrl)
$videoBrowser = Start-Process -FilePath 'C:/Program Files/Google/Chrome/Application/chrome.exe' -ArgumentList $videoBrowserArgs -WindowStyle Hidden -PassThru
$videoSocket = [System.Net.WebSockets.ClientWebSocket]::new()
$script:videoRequestId = 0
function Invoke-VideoCdp([string]$Method, $Params) {
    $script:videoRequestId++
    $messageId = $script:videoRequestId
    $requestBytes = [Text.Encoding]::UTF8.GetBytes((@{id=$messageId;method=$Method;params=$Params} | ConvertTo-Json -Depth 12 -Compress))
    $videoSocket.SendAsync([ArraySegment[byte]]::new($requestBytes),[System.Net.WebSockets.WebSocketMessageType]::Text,$true,[Threading.CancellationToken]::None).GetAwaiter().GetResult()
    do {
        $stream = [IO.MemoryStream]::new()
        do {
            $receiveBytes = [byte[]]::new(65536)
            $response = $videoSocket.ReceiveAsync([ArraySegment[byte]]::new($receiveBytes),[Threading.CancellationToken]::None).GetAwaiter().GetResult()
            if ($response.MessageType -eq [System.Net.WebSockets.WebSocketMessageType]::Close) { throw 'Debug connection closed' }
            $stream.Write($receiveBytes,0,$response.Count)
        } until ($response.EndOfMessage)
        $payload = [Text.Encoding]::UTF8.GetString($stream.ToArray()) | ConvertFrom-Json
        $stream.Dispose()
    } until ($payload.id -eq $messageId)
    if ($payload.error) { throw ($payload.error | ConvertTo-Json -Compress) }
    return $payload.result
}
try {
    $videoTarget = $null
    for ($attempt=0; $attempt -lt 30; $attempt++) {
        try {
            $videoTargets = Invoke-RestMethod 'http://127.0.0.1:9467/json/list'
            foreach ($candidate in $videoTargets) {
                if ($candidate.type -eq 'page' -and $candidate.url -eq $videoPageUrl) { $videoTarget = $candidate; break }
            }
        } catch {}
        if ($videoTarget) { break }
        Start-Sleep -Milliseconds 200
    }
    if (-not $videoTarget) { throw 'Isolated video preview target not found' }
    $videoSocket.ConnectAsync([Uri]$videoTarget.webSocketDebuggerUrl,[Threading.CancellationToken]::None).GetAwaiter().GetResult()
    $expression = 'new Promise(resolve=>{const started=Date.now();const timer=setInterval(()=>{const text=document.getElementById("result")?.textContent;if(text?.startsWith("[")){clearInterval(timer);resolve(text);}else if(Date.now()-started>55000){clearInterval(timer);resolve(JSON.stringify({error:"inspection timeout",text}));}},200);})'
    $videoResult = Invoke-VideoCdp 'Runtime.evaluate' @{expression=$expression;awaitPromise=$true;returnByValue=$true}
    $resultText = $videoResult.result.value
    [IO.File]::WriteAllText((Join-Path $PSScriptRoot 'sample-results.json'),$resultText,[Text.UTF8Encoding]::new($false))
    $videoScreenshot = Invoke-VideoCdp 'Page.captureScreenshot' @{format='png';captureBeyondViewport=$true}
    [IO.File]::WriteAllBytes((Join-Path $PSScriptRoot 'contact-sheet.png'),[Convert]::FromBase64String($videoScreenshot.data))
    Write-Output $resultText
    $null = Invoke-VideoCdp 'Browser.close' @{}
} finally { $videoSocket.Dispose() }
