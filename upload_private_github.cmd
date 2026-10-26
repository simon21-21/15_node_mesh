@echo off
setlocal
cd /d "%~dp0"
title Upload Heltec Project to Private GitHub Repository
where git >nul 2>nul
if errorlevel 1 (
  set "PATH=%USERPROFILE%\.cache\codex-runtimes\codex-primary-runtime\dependencies\native\git\cmd;%PATH%"
)
if exist "%USERPROFILE%\miniconda3\python.exe" (
  "%USERPROFILE%\miniconda3\python.exe" -u tools\publish_private_github.py --device-login
) else (
  python -u tools\publish_private_github.py --device-login
)
pause
