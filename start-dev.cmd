@echo off
rem #47 DEV app: run from the project folder (develop work tree)
echo LollolFC DEV app: http://127.0.0.1:8790
echo Keep this window open. Press Ctrl+C to stop.
wsl.exe -d Ubuntu -u userh --cd "%~dp0." --exec python3 -u scripts/serve_local.py --port 8790
if errorlevel 1 pause
