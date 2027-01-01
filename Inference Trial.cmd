@echo off
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" -X utf8 reporter\inference_trial.py %*
) else (
  py -3 -X utf8 reporter\inference_trial.py %*
)
set "result=%errorlevel%"
pause
exit /b %result%
