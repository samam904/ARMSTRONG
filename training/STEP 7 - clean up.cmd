@echo off
setlocal
cd /d "%~dp0"
set "PY=%LOCALAPPDATA%\Programs\ARMSTRONG\venv\Scripts\python.exe"
if not exist "%PY%" if exist "venv-path.txt" set /p PY=<"venv-path.txt"
"%PY%" kit\cleanup.py %*
echo.
pause
