@echo off
rem #47 LIVE app: run from the lollolfc-live folder (main only), read-only (POST refused)
echo LollolFC LIVE app: http://127.0.0.1:8765
echo Keep this window open. Press Ctrl+C to stop.
wsl.exe -d Ubuntu -u userh --cd "%~dp0." --exec python3 -u scripts/serve_local.py --port 8765 --read-only
if errorlevel 1 pause
