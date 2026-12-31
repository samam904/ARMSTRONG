@echo off
setlocal
set "HERE=%~dp0"
set "PYTHONPATH=%HERE%."
set "PYTHONUTF8=1"
if not exist "%HERE%venv\Scripts\python.exe" (
  rem this is the downloaded copy, not the installed one: run the installer instead
  if exist "%HERE%Install ARMSTRONG.cmd" (
    echo ARMSTRONG isn't installed from this folder yet. Starting the installer...
    call "%HERE%Install ARMSTRONG.cmd"
    exit /b
  )
  echo ARMSTRONG isn't installed here. Run "Install ARMSTRONG.cmd" from the download first.
  pause
  exit /b 1
)
set "PROF="
rem the installer adds an ARMSTRONG profile to Windows Terminal (lander icon on the tab)
if exist "%LOCALAPPDATA%\Microsoft\Windows Terminal\Fragments\ARMSTRONG\armstrong.json" set "PROF=-p ARMSTRONG"
if not defined WT_SESSION (
  where wt >nul 2>nul && (
    start "" wt -w new %PROF% --title ARMSTRONG -d "%HERE%." "%HERE%venv\Scripts\python.exe" -m armstrong --launched %*
    exit /b
  )
  set "LAUNCH=--launched"
)
title ARMSTRONG
color 0A
cd /d "%HERE%."
"%HERE%venv\Scripts\python.exe" -m armstrong %LAUNCH% %*
if errorlevel 3 if not errorlevel 4 "%HERE%venv\Scripts\python.exe" -m armstrong %LAUNCH%
