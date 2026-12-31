@echo off
rem Double-click this to install ARMSTRONG.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install.ps1"
if errorlevel 1 pause
