@echo off
rem Starts the dashboard in this window (it seeds the DB and rebuilds the live page first) on http://127.0.0.1:5000
set PY=C:\Users\Jack.Lightner\AppData\Local\Programs\Python\Python313\python.exe
cd /d "%~dp0"
rem install dependencies if this Python can't see them
"%PY%" -c "import flask, mcp" 2>nul || "%PY%" -m pip install --user flask "mcp<2"
rem open the browser a few seconds from now, after the server below is ready
start "" /b cmd /c "ping -n 4 127.0.0.1 >nul & start http://127.0.0.1:5000"
"%PY%" app\api.py
