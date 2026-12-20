@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
set "PYTHONIOENCODING=utf-8"
set "PYC=%USERPROFILE%\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"
if not exist "%PYC%" set "PYC=python"
"%PYC%" -B -u "工程\export.py" %*
if errorlevel 1 (
  echo 导出失败，请检查上方错误。
  pause
  exit /b 1
)
echo 已完成。成片位于当前文件夹。
pause
