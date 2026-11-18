@echo off
rem LollolFC judge tool launcher. Uses the default WSL distribution and user, and python3 inside WSL.
set URL=http://127.0.0.1:8766/analysis/judge/
echo LollolFC judge tool: %URL%
echo Keep this window open while judging. Press Ctrl+C to stop.
rem Open the browser a few seconds after the server starts.
start "" /min cmd /c "timeout /t 4 /nobreak >nul & start %URL%"
wsl.exe --cd "%~dp0..\.." --exec python3 -u scripts/analysis_serve.py --port 8766
if errorlevel 1 pause
