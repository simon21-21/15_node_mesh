@echo off
setlocal
cd /d "%~dp0"
title CAVE Risk Observatory - Local Server
where python >nul 2>nul
if not errorlevel 1 (
  python -c "import sys; sys.exit(0 if sys.version_info >= (3,10) else 1)" >nul 2>nul
  if not errorlevel 1 goto python_path
)
if exist "%USERPROFILE%\miniconda3\python.exe" goto python_conda
where py >nul 2>nul
if not errorlevel 1 goto python_launcher
echo ERROR: Python 3.10 or newer was not found.
echo Install Python, or run server.py with your Python interpreter.
pause
exit /b 1
:python_path
python -u "%~dp0server.py" --open-browser
goto finished
:python_conda
"%USERPROFILE%\miniconda3\python.exe" -u "%~dp0server.py" --open-browser
goto finished
:python_launcher
py -3 -u "%~dp0server.py" --open-browser
:finished
if errorlevel 1 echo Server failed to start. See the error above.
pause
