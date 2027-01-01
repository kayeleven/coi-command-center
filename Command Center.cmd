@echo off
setlocal
cd /d "%~dp0"
set "check=import sys; sys.exit(0 if (3,9) <= sys.version_info[:2] < (3,14) and sys.maxsize > 2**32 else 1)"
if exist ".venv" goto validate
for %%V in (3.12 3.11 3.13 3.10 3.9) do (
  py -%%V -c "%check%" >nul 2>&1
  if not errorlevel 1 (
    py -%%V -m venv .venv || goto incompatible
    goto validate
  )
)
echo Install 64-bit Python 3.12 or 3.11 with the Windows Python launcher and try again.
goto failed

:validate
if not exist ".venv\Scripts\python.exe" goto incompatible
".venv\Scripts\python.exe" -c "%check%" >nul 2>&1 || goto incompatible
".venv\Scripts\python.exe" -c "import PySide6.QtWidgets" 2>nul || (
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto failed
)
".venv\Scripts\python.exe" reporter\dashboard.py %*
if errorlevel 1 goto failed
exit /b 0
:incompatible
echo The local .venv is incomplete or incompatible. It needs 64-bit Python 3.9 through 3.13.
echo Close Command Center, rename .venv to .venv-backup or .venv-backup2 if needed, then run this launcher again.
:failed
echo Check Python and the setup instructions in README.md.
pause
exit /b 1
