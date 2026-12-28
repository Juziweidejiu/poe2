@echo off
chcp 65001 >nul
cd /d "%~dp0"
python "%~dp0SmartFilter\main.py" %*
if errorlevel 1 (
    echo.
    echo [Error] SmartFilter exited with code %errorlevel%.
    pause
)
