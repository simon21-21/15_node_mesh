@echo off
setlocal
cd /d "%~dp0"
title CAVE Field Demo - 20261205 Replay
set "DEMO_URL=http://127.0.0.1:8790/?source=demo&demo=field_20261205&autoplay=1"

:: If CAVE server is already running on 8790, just open the demo page
powershell -NoProfile -Command "try { $r = Invoke-WebRequest -UseBasicParsing -TimeoutSec 1 'http://127.0.0.1:8790/' ; exit 0 } catch { exit 1 }" >nul 2>nul
if not errorlevel 1 (
  echo CAVE server is already running on port 8790. Opening field demo...
  start "" "%DEMO_URL%"
  exit /b 0
)

where python >nul 2>nul
if not errorlevel 1 (
  python -c "import sys; sys.exit(0 if sys.version_info >= (3,10) else 1)" >nul 2>nul
  if not errorlevel 1 goto python_path
)
if exist "%USERPROFILE%\miniconda3\python.exe" goto python_conda
where py >nul 2>nul
if not errorlevel 1 goto python_launcher
echo ERROR: Python 3.10 or newer was not found.
pause
exit /b 1

:python_path
python -u "%~dp0server.py" --open-browser --path "/?source=demo&demo=field_20261205&autoplay=1"
goto finished
:python_conda
"%USERPROFILE%\miniconda3\python.exe" -u "%~dp0server.py" --open-browser --path "/?source=demo&demo=field_20261205&autoplay=1"
goto finished
:python_launcher
py -3 -u "%~dp0server.py" --open-browser --path "/?source=demo&demo=field_20261205&autoplay=1"
:finished
if errorlevel 1 echo Server failed to start. See the error above.
pause
