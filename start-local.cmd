@echo off
echo LollolFC local app: http://127.0.0.1:8765
echo Keep this window open. Press Ctrl+C to stop.
wsl.exe -d Ubuntu -u userh --cd "%~dp0." --exec python3 -u scripts/serve_local.py
if errorlevel 1 pause
