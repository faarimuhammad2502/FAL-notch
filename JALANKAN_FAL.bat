@echo off
title FAL - Fun Assistant Land
cd /d "%~dp0"
powershell -Command "Get-CimInstance Win32_Process -ErrorAction SilentlyContinue | Where-Object { $_.CommandLine -like '*fal*main.py*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }" >nul 2>&1
start "" "C:\Users\Faari\AppData\Local\Programs\Python\Python312\pythonw.exe" "%~dp0main.py"
echo FAL Dynamic Island aktif di atas layar!
timeout /t 1 >nul 2>&1
exit
