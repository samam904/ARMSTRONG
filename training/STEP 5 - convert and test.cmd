@echo off
setlocal
cd /d "%~dp0"
if not exist "venv-path.txt" (
  echo Run STEP 1 first.
  pause
  exit /b 1
)
set /p PY=<"venv-path.txt"
"%PY%" kit\export.py --role quick || goto :stop
"%PY%" kit\export.py --role main || goto :stop
"%PY%" kit\evaluate.py --role quick || goto :stop
"%PY%" kit\evaluate.py --role main || goto :stop
echo.
echo STEP 5 is done. The test reports are in the reports folder. Next: STEP 6.
:stop
echo.
pause
