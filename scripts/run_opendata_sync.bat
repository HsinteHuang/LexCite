@echo off
chcp 65001 >nul
cd /d "%~dp0\.."
echo [%date% %time%] Starting LexCite OpenData sync... >> "%~dp0sync.log"
python "%~dp0opendata_sync.py" >> "%~dp0sync.log" 2>&1
echo [%date% %time%] Exit code: %errorlevel% >> "%~dp0sync.log"
