@echo off
powershell.exe -NoLogo -NoProfile -ExecutionPolicy RemoteSigned -File "%~dp0Start-PalmCadence.ps1" %*
exit /b %ERRORLEVEL%
