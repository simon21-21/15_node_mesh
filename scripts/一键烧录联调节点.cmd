@echo off
chcp 65001 >nul
powershell -ExecutionPolicy Bypass -File "%~dp0flash_experiment_nodes.ps1"
pause
