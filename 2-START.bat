@echo off
title FreelanceMate AI backend (keep this window open)
cd /d "%~dp0backend"
where py >nul 2>nul && (set PY=py) || (set PY=python)
echo FreelanceMate backend is starting. Keep this window open while you use the extension.
%PY% -m uvicorn main:app --port 8000
pause
