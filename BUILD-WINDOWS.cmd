@echo off
cd /d "%~dp0"
powershell.exe -NoProfile -File "%~dp0Build-Windows.ps1"
if errorlevel 1 (
 echo Build failed. Read the error above. No ready Windows release was produced.
 pause
 exit /b 1
)
echo Build complete. See the release folder.
pause
