@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  py -3 -m venv .venv || goto failed
)
".venv\Scripts\python.exe" -c "import PySide6.QtWidgets" 2>nul || (
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto failed
)
".venv\Scripts\python.exe" reporter\dashboard.py %*
if errorlevel 1 goto failed
exit /b 0
:failed
echo Check Python and the setup instructions in README.md.
pause
exit /b 1
