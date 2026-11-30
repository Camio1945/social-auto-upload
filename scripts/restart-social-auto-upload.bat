@echo off
REM Double-click to restart both: Flask backend (5409) and Vite frontend (5173).
setlocal
chcp 65001 > nul
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0restart-social-auto-upload.ps1" %*
echo.
pause
