@echo off
rem Starts the dashboard with no window and opens http://127.0.0.1:5000. Stop it with stop.bat.
rem Same as the Command Center shortcut: launch.pyw does the work (NOBROWSER / PORT still apply).
rem Log: logs\server.log (this run) and logs\server.old.log (the run before). Errors only, no request lines.
start "" "C:\Users\Jack.Lightner\AppData\Local\Programs\Python\Python313\pythonw.exe" "%~dp0launch.pyw"
