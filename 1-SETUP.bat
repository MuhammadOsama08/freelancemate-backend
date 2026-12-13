@echo off
title FreelanceMate AI - Setup
cd /d "%~dp0backend"
where py >nul 2>nul && (set PY=py) || (set PY=python)
echo Installing required packages (needs internet, takes a minute)...
%PY% -m pip install -r requirements.txt
if errorlevel 1 (
  echo.
  echo Setup failed. Please install Python from https://www.python.org/downloads/ and tick "Add python.exe to PATH", then run this file again.
  pause
  exit /b 1
)
if not exist .env copy .env.example .env >nul
echo.
echo Notepad will open now. Paste YOUR OWN key after GEMINI_API_KEY= or GROQ_API_KEY= (no spaces), save and close Notepad.
pause
notepad .env
echo Setup done. Now double-click 2-START.bat
pause
