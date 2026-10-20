@echo off
rem Starts the dashboard with no window and opens http://127.0.0.1:5000. Stop it with stop.bat.
rem Log: logs\server.log (this run) and logs\server.old.log (the run before). Errors only, no request lines.
set PY=C:\Users\Jack.Lightner\AppData\Local\Programs\Python\Python313\python.exe
if not defined PORT set PORT=5000
cd /d "%~dp0"

rem already running? just open the page
powershell -NoProfile -Command "if (Get-NetTCPConnection -LocalPort %PORT% -State Listen -ErrorAction SilentlyContinue) { exit 0 } else { exit 1 }"
if not errorlevel 1 (
    if not defined NOBROWSER start http://127.0.0.1:%PORT%
    exit /b 0
)

if not exist logs mkdir logs
if exist logs\server.log move /y logs\server.log logs\server.old.log >nul
echo [%date% %time%] starting >> logs\server.log

rem install dependencies if this Python can't see them
"%PY%" -c "import flask, mcp" 2>nul || "%PY%" -m pip install --user flask "mcp<2" >> logs\server.log 2>&1
"%PY%" app\seed.py >> logs\server.log 2>&1
"%PY%" build_web.py >> logs\server.log 2>&1

set DASHBOARD_QUIET=1
powershell -NoProfile -Command "Start-Process cmd -ArgumentList '/c %PY% -u app\api.py >> logs\server.log 2>&1' -WindowStyle Hidden"

rem wait until the server answers (up to ~20 s), then open the browser
powershell -NoProfile -Command "for ($i=0; $i -lt 20; $i++) { try { Invoke-WebRequest http://127.0.0.1:%PORT%/ -UseBasicParsing -TimeoutSec 2 | Out-Null; exit 0 } catch { Start-Sleep 1 } }; exit 1"
if errorlevel 1 (
    echo The server did not start. See logs\server.log
    pause
    exit /b 1
)
if not defined NOBROWSER start http://127.0.0.1:%PORT%
