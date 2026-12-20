@echo off
chcp 65001 >nul
cd /d "%~dp0.."
echo ========================================================================
echo   启动联调地面站：网关看板 (:8765) + 三维监测前端 (:8790)
echo   已启用: 贝叶斯+凸优化视觉双向调频(Boost/Relax) + GP地统计 + DST协同
echo ========================================================================
set /p COM_PORT="请输入地面网关 E290 (Node 240) 串口号（如 COM7，留空自动搜索）: "
set /p UAV_IP="请输入无人机桥接地址（默认 http://100.118.209.118:8090）: "
if "%UAV_IP%"=="" set UAV_IP=http://100.118.209.118:8090

if "%COM_PORT%"=="" (
  start "Gateway Dashboard (:8765)" cmd /k "python tools\gateway_dashboard.py --uav-url %UAV_IP% --no-browser"
) else (
  start "Gateway Dashboard (:8765)" cmd /k "python tools\gateway_dashboard.py --serial-port %COM_PORT% --uav-url %UAV_IP% --no-browser"
)
timeout /t 2 /nobreak >nul
start "Cave Monitor 3D (:8790)" cmd /k "python cave_monitor\server.py --gateway http://127.0.0.1:8765 --uav %UAV_IP% --open-browser"
echo 已拉起双服务窗口，浏览器将打开 http://127.0.0.1:8790
pause
