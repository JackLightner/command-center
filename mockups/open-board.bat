@echo off
rem Serves the UI board on http://127.0.0.1:5173 and opens it. Close this window to stop.
cd /d "%~dp0"
start "" http://127.0.0.1:5173/board.html
"%LOCALAPPDATA%\Programs\Python\Python313\python.exe" -m http.server 5173 --bind 127.0.0.1
