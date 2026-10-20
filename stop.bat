@echo off
rem Stops the dashboard server started by start-hidden.bat (or start.bat).
if not defined PORT set PORT=5000
powershell -NoProfile -Command "$c = Get-NetTCPConnection -LocalPort %PORT% -State Listen -ErrorAction SilentlyContinue; if ($c) { $c | ForEach-Object { Stop-Process -Id $_.OwningProcess -Force }; 'Stopped.' } else { 'Not running.' }"
