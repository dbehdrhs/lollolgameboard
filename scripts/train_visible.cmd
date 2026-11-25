@echo off
rem Opens training in a VISIBLE console window (user instruction 2026-11-19).
rem Usage (from Windows):  scripts\train_visible.cmd trial_train.py 1
rem Usage (from WSL):      cmd.exe /c start "" "C:\...\scripts\train_visible.cmd" trial_train.py 1
rem Script path is relative to analysis\work\train. Output: window + analysis\work\train\<script>-<time>.log
chcp 65001 >nul
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0train_visible.ps1" %*
echo.
echo Training process finished (exit %ERRORLEVEL%). Log is in analysis\work\train\
pause
