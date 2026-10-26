@echo off
setlocal
cd /d "%~dp0.."
set OMP_NUM_THREADS=2
set MKL_NUM_THREADS=2
set OPENBLAS_NUM_THREADS=2
"%~dp0.venv\Scripts\python.exe" -m research %*
endlocal
