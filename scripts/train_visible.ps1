# Runs a training script in the project-local venv, showing output live in this window
# and also writing it to analysis\work\train\<script>-<timestamp>.log.
# Normally started through scripts\train_visible.cmd (which opens a visible window).
param(
  [Parameter(Mandatory = $true)][string]$Script,
  [Parameter(ValueFromRemainingArguments = $true)]$Rest
)
$ErrorActionPreference = 'Continue'
$root = Split-Path $PSScriptRoot -Parent
$work = Join-Path $root 'analysis\work\train'
$py   = Join-Path $root 'analysis\train\.venv\Scripts\python.exe'
if (-not $Rest) { $Rest = @() }
Set-Location -LiteralPath $work
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$env:PYTHONUNBUFFERED = '1'
$env:PYTHONIOENCODING = 'utf-8'
$name = [IO.Path]::GetFileNameWithoutExtension($Script)
$log  = Join-Path $work ('{0}-{1:yyyyMMdd-HHmmss}.log' -f $name, (Get-Date))
$Host.UI.RawUI.WindowTitle = "lollolfc training: $Script $($Rest -join ' ')"
$t0 = Get-Date
"START $($t0.ToString('yyyy-MM-dd HH:mm:ss'))  cmd: python -u $Script $($Rest -join ' ')  log: $log" | Tee-Object -FilePath $log
& $py -u $Script @Rest 2>&1 | ForEach-Object { "$_" } | Tee-Object -FilePath $log -Append
$code = $LASTEXITCODE
$t1 = Get-Date
"END   $($t1.ToString('yyyy-MM-dd HH:mm:ss'))  exit=$code  elapsed=$([int]($t1 - $t0).TotalMinutes) min" | Tee-Object -FilePath $log -Append
Copy-Item -LiteralPath $log -Destination (Join-Path $work "$name.log") -Force
exit $code
