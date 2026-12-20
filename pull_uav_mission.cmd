@echo off
setlocal
title Pull UAV Detection Video & Waypoints over Wi-Fi
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0pull_uav_mission.ps1" %*
echo.
pause
