@echo off
cd /d "%~dp0"
echo Starting US Stock VCP Real-Time Web Screener...
python app.py --port 8765
pause
