@echo off
setlocal
cd /d "%~dp0"
if not exist "venv-path.txt" (
  echo Run STEP 1 first.
  pause
  exit /b 1
)
set /p PY=<"venv-path.txt"
"%PY%" kit\train.py --role quick %*
echo.
pause
