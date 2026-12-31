@echo off
cd /d "%~dp0"
where py >nul 2>&1
if errorlevel 1 (
  python coi.py --gui
) else (
  py -3 coi.py --gui
)
if errorlevel 1 (
 echo Install Python 3.9 or newer with Tcl/Tk, then retry.
 pause
)
