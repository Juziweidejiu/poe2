@echo off
chcp 65001 >nul
cd /d "%~dp0"
"..\poe2brain\.venv\Scripts\python.exe" run.py %*
if errorlevel 1 pause
