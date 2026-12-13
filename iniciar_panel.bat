@echo off
cd /d "%~dp0"
if exist venv\Scripts\python.exe (
  set PY=venv\Scripts\python
) else (
  set PY=python
)
start "" cmd /c "timeout /t 2 /nobreak >nul & start http://127.0.0.1:8765"
%PY% -m tradekill.web.server
pause
