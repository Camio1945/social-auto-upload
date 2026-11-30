@echo off
REM Double-click to restart the Vite frontend (sau_frontend, port 5173).
setlocal
chcp 65001 > nul
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0restart-frontend-of-social-auto-upload.ps1" %*
echo.
pause
