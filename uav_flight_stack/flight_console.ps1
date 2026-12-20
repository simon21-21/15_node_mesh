$ErrorActionPreference = "Continue"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$Host.UI.RawUI.WindowTitle = "纯激光雷达自主巡检实飞控制台 (drone-lidar)"

$StackRoot   = Split-Path -Parent $MyInvocation.MyCommand.Path
$RepoRoot    = Split-Path -Parent $StackRoot
$CaveStart   = Join-Path $RepoRoot "cave_monitor\start.cmd"
$SyncScript  = Join-Path $StackRoot "sync_to_drone_lidar.ps1"
$MissionsDir = Join-Path $RepoRoot "uav_missions"
$DroneHost   = "drone-lidar"
$RemoteRoot  = "/home/nvidia/28com_uav_riskmap"

function Get-LocalFrontendUrl {
    try {
        $ips = Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue |
            Where-Object {
                $_.IPAddress -notlike "127.*" -and
                $_.IPAddress -notlike "169.254.*" -and
                $_.InterfaceAlias -notmatch "Loopback|vEthernet|WSL|Docker"
            } | Sort-Object {
                if ($_.InterfaceAlias -match "Tailscale") { 0 }
                elseif ($_.IPAddress -like "100.*") { 1 }
                elseif ($_.InterfaceAlias -match "WLAN|Wi-Fi") { 2 }
                else { 3 }
            }
        if ($ips) {
            return "http://$($ips[0].IPAddress):8790"
        }
    } catch {}
    return "http://127.0.0.1:8790"
}

function Invoke-DroneSsh {
    param(
        [string]$RemoteCmd,
        [int]$TimeoutSec = 25,
        [string]$Label = "执行机载指令"
    )
    Write-Host ""
    Write-Host "[$(Get-Date -Format 'HH:mm:ss')] $Label ..." -ForegroundColor Cyan
    Write-Host "  ssh $DroneHost `"$RemoteCmd`"" -ForegroundColor DarkGray

    $psi = New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName = "ssh"
    $psi.Arguments = "-o ConnectTimeout=6 -o ServerAliveInterval=5 -o ServerAliveCountMax=2 -o BatchMode=yes $DroneHost `"$RemoteCmd`""
    $psi.UseShellExecute = $false
    $psi.RedirectStandardOutput = $true
    $psi.RedirectStandardError = $true
    $psi.StandardOutputEncoding = [System.Text.Encoding]::UTF8
    $psi.StandardErrorEncoding = [System.Text.Encoding]::UTF8

    $proc = New-Object System.Diagnostics.Process
    $proc.StartInfo = $psi
    $null = $proc.Start()

    $outTask = $proc.StandardOutput.ReadToEndAsync()
    $errTask = $proc.StandardError.ReadToEndAsync()
    $finished = $proc.WaitForExit($TimeoutSec * 1000)
    if (-not $finished) {
        try { $proc.Kill() } catch {}
        Write-Host "[超时] 等待超过 ${TimeoutSec}s 未返回（可能飞机未开机或 Wi-Fi 波动）" -ForegroundColor Red
        return $false
    }
    $stdout = $outTask.Result
    $stderr = $errTask.Result
    if ($stdout) { Write-Host $stdout.TrimEnd() }
    if ($stderr) { Write-Host $stderr.TrimEnd() -ForegroundColor Yellow }
    if ($proc.ExitCode -eq 0) {
        Write-Host "[完成] ExitCode=0" -ForegroundColor Green
        return $true
    } else {
        Write-Host "[失败] ExitCode=$($proc.ExitCode)" -ForegroundColor Red
        return $false
    }
}

function Pull-LatestFlightCaptures {
    Write-Host ""
    Write-Host "[$(Get-Date -Format 'HH:mm:ss')] 正在查询机载最新实飞目录..." -ForegroundColor Cyan
    $latest = (ssh -o ConnectTimeout=6 -o BatchMode=yes $DroneHost "readlink -f $RemoteRoot/logs/inspection_flights/latest 2>/dev/null" 2>$null)
    if ($LASTEXITCODE -ne 0 -or -not $latest) {
        Write-Host "[提示] 未找到机载实飞记录目录（$RemoteRoot/logs/inspection_flights/latest）" -ForegroundColor Yellow
        return
    }
    $latest = $latest.Trim()
    $name = Split-Path -Leaf $latest
    $dst = Join-Path $MissionsDir $name
    New-Item -ItemType Directory -Force -Path $dst | Out-Null
    Write-Host "  机载目录: $latest" -ForegroundColor DarkGray
    Write-Host "  本地目录: $dst" -ForegroundColor DarkGray
    scp -r -o ConnectTimeout=8 "${DroneHost}:${latest}/captures" "${DroneHost}:${latest}/mission_summary.json" "${DroneHost}:${latest}/mission_events.jsonl" "$dst\" 2>&1
    if ($LASTEXITCODE -eq 0) {
        Write-Host "[完成] 已拉取到: $dst" -ForegroundColor Green
        Start-Process explorer.exe $dst
    } else {
        Write-Host "[失败] scp 拉取失败，请检查网络连接或该目录是否存在抓拍文件。" -ForegroundColor Red
    }
}

while ($true) {
    $FrontendUrl = Get-LocalFrontendUrl
    Write-Host ""
    Write-Host "================================================================" -ForegroundColor Cyan
    Write-Host "     纯激光雷达自主巡检实飞控制台  (drone-lidar / TJ-WIFI)" -ForegroundColor White
    Write-Host "================================================================" -ForegroundColor Cyan
    Write-Host "  本机回传地址 : $FrontendUrl" -ForegroundColor Green
    Write-Host "  起飞模式     : 地面解锁 -> 直接切 OFFBOARD 自动拉起 (1.15 m)" -ForegroundColor Yellow
    Write-Host "  起点校准     : 默认每次起飞前自动与历史点云地图匹配校准新起点 (约4秒)" -ForegroundColor Cyan
    Write-Host "  返航方式     : 检完点位 -> 原路返航 -> 自动降落 -> 落地自检保存并自动停机 (~25s后可断电)" -ForegroundColor Yellow
    Write-Host "----------------------------------------------------------------" -ForegroundColor DarkGray
    Write-Host "  [1] 同步最新实飞代码与配置到飞机  (上电后请先按一次!)" -ForegroundColor White
    Write-Host "  [2] 打开前端监控界面 (cave_monitor)" -ForegroundColor White
    Write-Host "  [3] 干跑校验航线 (--dry-run，不解锁、不动飞机)" -ForegroundColor White
    Write-Host "----------------------------------------------------------------" -ForegroundColor DarkGray
    Write-Host "  [4] 启动单点试飞 : 仅 1 号板 (--targets 1)        [首飞推荐]" -ForegroundColor Green
    Write-Host "  [5] 启动全三点实飞: 1、2、3 号板 (--targets 1,2,3)" -ForegroundColor Green
    Write-Host "  [6] 启动自定义点位实飞 (手动输入如 1,3 或 2)" -ForegroundColor Green
    Write-Host "  [7] 查看机载实飞状态 (确认 PREFLIGHT_PASS 后再解锁起飞!)" -ForegroundColor Cyan
    Write-Host "  [8] 手动停止机载进程 (正常落地后会自动自检保存并停机，仅异常中止时需要按)" -ForegroundColor Yellow
    Write-Host "  [9] 拉取最新一架次抓拍原图/分割图到本地并打开文件夹" -ForegroundColor White
    Write-Host "  [M] 预览当前起点的历史地图自动匹配效果图 (不动电机)" -ForegroundColor Cyan
    Write-Host "  [T] 手持寻优标定新 3 号点 - 启动 (开启实时分割寻优最佳位姿)" -ForegroundColor Magenta
    Write-Host "  [Y] 手持寻优标定新 3 号点 - 停止、拉取效果图并写入配置" -ForegroundColor Magenta
    Write-Host "----------------------------------------------------------------" -ForegroundColor DarkGray
    Write-Host "  [A] 手持标定采集 - 启动 (handheld_lidar_survey start)" -ForegroundColor DarkCyan
    Write-Host "  [B] 手持标定采集 - 停止并自动出报告 (stop)" -ForegroundColor DarkCyan
    Write-Host "  [C] 快速测试飞机 SSH 连通性与硬件状态" -ForegroundColor DarkCyan
    Write-Host "  [0] 退出" -ForegroundColor DarkGray
    Write-Host "================================================================" -ForegroundColor Cyan

    $choice = (Read-Host "请输入选项并回车").Trim().ToUpper()

    switch ($choice) {
        "1" {
            Write-Host ""
            & powershell -NoProfile -ExecutionPolicy Bypass -File $SyncScript
        }
        "2" {
            if (Test-Path $CaveStart) {
                Start-Process cmd.exe -ArgumentList "/c `"$CaveStart`""
                Write-Host "[已启动] cave_monitor 前端，请在右下角连接无人机 http://100.118.209.118:8090" -ForegroundColor Green
            } else {
                Write-Host "[错误] 未找到 $CaveStart" -ForegroundColor Red
            }
        }
        "3" {
            Invoke-DroneSsh "bash $RemoteRoot/shfiles/lidar_inspection_flight.sh start --targets 1,2,3 --dry-run" 20 "干跑校验全三点航线"
        }
        "4" {
            Write-Host "[提醒] 确认起点 1m 净空、起落架对齐 L 型胶带线、桨叶紧固！" -ForegroundColor Yellow
            Invoke-DroneSsh "bash $RemoteRoot/shfiles/lidar_inspection_flight.sh start --targets 1 --frontend-url $FrontendUrl" 60 "启动单点试飞 (仅1号板)"
            Write-Host ">>> 接下来请按 [7] 确认看到 PREFLIGHT_PASS 后，遥控器地面解锁并直接切 OFFBOARD 自动起飞！" -ForegroundColor Green
        }
        "5" {
            Write-Host "[提醒] 确认起点 1m 净空、起落架对齐 L 型胶带线、2 号板正面已补光！" -ForegroundColor Yellow
            Invoke-DroneSsh "bash $RemoteRoot/shfiles/lidar_inspection_flight.sh start --targets 1,2,3 --frontend-url $FrontendUrl" 60 "启动全三点实飞 (1,2,3号板)"
            Write-Host ">>> 接下来请按 [7] 确认看到 PREFLIGHT_PASS 后，遥控器地面解锁并直接切 OFFBOARD 自动起飞！" -ForegroundColor Green
        }
        "6" {
            $tgts = (Read-Host "请输入要点检的板号(用英文逗号分隔，如 1,3 或 2)").Trim()
            if ($tgts -match "^[1-3](,[1-3])*$") {
                Invoke-DroneSsh "bash $RemoteRoot/shfiles/lidar_inspection_flight.sh start --targets $tgts --frontend-url $FrontendUrl" 60 "启动自定义点位实飞 (--targets $tgts)"
                Write-Host ">>> 接下来请按 [7] 确认看到 PREFLIGHT_PASS 后，遥控器地面解锁并直接切 OFFBOARD 自动起飞！" -ForegroundColor Green
            } else {
                Write-Host "[取消] 输入格式无效，请输入 1~3 的数字（如 1,3）。" -ForegroundColor Red
            }
        }
        "7" {
            Invoke-DroneSsh "bash $RemoteRoot/shfiles/lidar_inspection_flight.sh status" 15 "查询机载实飞状态"
        }
        "8" {
            Invoke-DroneSsh "bash $RemoteRoot/shfiles/lidar_inspection_flight.sh stop" 40 "手动停止并清理机载实飞进程"
        }
        "9" {
            Pull-LatestFlightCaptures
        }
        "M" {
            $ok = Invoke-DroneSsh "source /opt/ros/noetic/setup.bash && source $RemoteRoot/riskmap_lio_ws/devel/setup.bash && export ROS_MASTER_URI=http://127.0.0.1:11311 ROS_IP=127.0.0.1 && (rostopic list | grep -q /riskmap_lidar/cloud_map && python3 $RemoteRoot/src/riskmap_uav_experiment/scripts/localize_start_against_prior.py --require-map-frame --out-png /tmp/start_alignment_verify.png || echo '请先按 [4]/[5] 启动飞控与激光雷达，或使用最近一次对齐图')" 25 "实时匹配当前起点与历史地图"
            $outPng = Join-Path $MissionsDir "start_alignment_verify.png"
            New-Item -ItemType Directory -Force -Path $MissionsDir | Out-Null
            $b64 = ssh -o ConnectTimeout=8 -o BatchMode=yes $DroneHost "if [ -f $RemoteRoot/logs/inspection_flights/latest/start_alignment_verify.png ]; then base64 -w 0 $RemoteRoot/logs/inspection_flights/latest/start_alignment_verify.png; elif [ -f /tmp/start_alignment_verify.png ]; then base64 -w 0 /tmp/start_alignment_verify.png; fi"
            if ($b64 -and $b64.Trim().Length -gt 100) {
                [System.IO.File]::WriteAllBytes($outPng, [Convert]::FromBase64String($b64.Trim()))
                Write-Host "[已拉取对齐效果图] $outPng" -ForegroundColor Green
                Start-Process $outPng
            }
        }
        "T" {
            Write-Host "[提醒] 请先把飞机水平放在起点地面保持静止，等待 READY 提示后再拿起飞机走向新 3 号点！" -ForegroundColor Yellow
            Invoke-DroneSsh "bash $RemoteRoot/shfiles/calibrate_target_handheld.sh start --target 3" 65 "启动手持实时分割寻优标定 (3号点)"
        }
        "Y" {
            $ok = Invoke-DroneSsh "bash $RemoteRoot/shfiles/calibrate_target_handheld.sh stop" 55 "停止手持标定并计算最佳 3 号点位姿"
            $latest = (ssh -o ConnectTimeout=6 -o BatchMode=yes $DroneHost "readlink -f $RemoteRoot/logs/target_calib/latest 2>/dev/null" 2>$null)
            if ($latest) {
                $latest = $latest.Trim()
                $name = Split-Path -Leaf $latest
                $dst = Join-Path $MissionsDir $name
                New-Item -ItemType Directory -Force -Path $dst | Out-Null
                scp -o ConnectTimeout=8 "${DroneHost}:${latest}/calibration_result.json" "${DroneHost}:${latest}/best_target3_seg.jpg" "${DroneHost}:${latest}/top_candidates_contact_sheet.jpg" "$dst\" 2>&1
                if (Test-Path (Join-Path $dst "top_candidates_contact_sheet.jpg")) {
                    Write-Host "[已拉取 Top-5 候选对比图与最优分割图] $dst" -ForegroundColor Green
                    Start-Process (Join-Path $dst "top_candidates_contact_sheet.jpg")
                }
                $ans = (Read-Host "是否将候选位姿写入机载 3 号点配置? 输入 1~5 选择候选排名，直接回车跳过").Trim()
                if ($ans -match "^[1-5]$") {
                    Invoke-DroneSsh "bash $RemoteRoot/shfiles/calibrate_target_handheld.sh apply --dir $latest --rank $ans" 30 "将候选 #$ans 写入 3 号点配置并干跑校验"
                }
            }
        }
        "A" {
            Invoke-DroneSsh "bash $RemoteRoot/shfiles/handheld_lidar_survey.sh start" 45 "启动纯 LiDAR 手持标定采集"
        }
        "B" {
            Invoke-DroneSsh "bash $RemoteRoot/shfiles/handheld_lidar_survey.sh stop" 90 "停止手持采集并生成标定报告"
        }
        "C" {
            Invoke-DroneSsh "echo ONLINE; nmcli -t -f DEVICE,STATE,CONNECTION dev | grep -E 'wlan0|eth0'; ping -c 1 -W 1 192.168.1.131 >/dev/null && echo MID360=OK || echo MID360=OFFLINE; lsusb | grep -i 8086 || echo D435i=NOT_FOUND; ls -l /dev/ttyTHS0; df -h / | tail -n 1" 15 "机载硬件快速体检"
        }
        "0" {
            break
        }
        default {
            Write-Host "无效选项，请重新输入。" -ForegroundColor Yellow
        }
    }
}
