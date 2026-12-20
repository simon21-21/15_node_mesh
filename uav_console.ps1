$ErrorActionPreference = "Continue"
$RepoRoot = "C:\Users\13308\Desktop\heltec_e290_hf_15node_mesh"

$Global:LastOpTime   = "--:--:--"
$Global:LastOpStatus = "就绪"
$Global:LastOpColor  = "Gray"
$Global:LastOpDetail = "尚未执行操作"
$Global:CachedLink   = "未探测（按 R 刷新）"
$Global:CachedColor  = "DarkGray"

function Write-Ts([string]$Tag, [string]$Msg, [string]$Color = "White") {
    $ts = Get-Date -Format "HH:mm:ss"
    Write-Host "[$ts] [$Tag] $Msg" -ForegroundColor $Color
}

function Set-LastOp([bool]$Ok, [string]$Title, [string]$Detail) {
    $Global:LastOpTime   = Get-Date -Format "HH:mm:ss"
    $Global:LastOpStatus = if ($Ok) { "✓ 成功" } else { "✗ 失败" }
    $Global:LastOpColor  = if ($Ok) { "Green" } else { "Red" }
    $Global:LastOpDetail = "$Title — $Detail"
}

function Test-SshHard([string]$Alias, [int]$HardTimeoutMs = 5000) {
    $sw = [System.Diagnostics.Stopwatch]::StartNew()
    $psi = New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName = "ssh.exe"
    $psi.Arguments = "-o BatchMode=yes -o ConnectTimeout=6 -o ServerAliveInterval=3 -o ServerAliveCountMax=1 $Alias `"echo ok`""
    $psi.UseShellExecute = $false
    $psi.RedirectStandardOutput = $true
    $psi.RedirectStandardError = $true
    $p = [System.Diagnostics.Process]::Start($psi)
    $done = $p.WaitForExit($HardTimeoutMs)
    $sw.Stop()
    if (-not $done) {
        try { $p.Kill() } catch {}
        return @{ Ok = $false; Rtt = $sw.ElapsedMilliseconds; Reason = "握手超时 (${HardTimeoutMs}ms)" }
    }
    $ok = ($p.ExitCode -eq 0)
    $err = $p.StandardError.ReadToEnd().Trim()
    return @{ Ok = $ok; Rtt = $sw.ElapsedMilliseconds; Reason = if ($ok) { "OK" } else { $err } }
}

function Probe-DroneHost([switch]$Quiet) {
    foreach ($pair in @(
        @{ Alias = "drone-lidar";     Label = "外网/Tailscale";  TimeoutMs = 9000 },
        @{ Alias = "drone-lidar-lan"; Label = "drone_101 动捕网"; TimeoutMs = 4000 }
    )) {
        $secLabel = [math]::Round($pair.TimeoutMs / 1000.0, 0)
        if (-not $Quiet) {
            Write-Ts "网络探测" "正在测试 $($pair.Alias) ($($pair.Label), 硬超时 ${secLabel}s)..." "DarkCyan"
        }
        $res = Test-SshHard $pair.Alias $pair.TimeoutMs
        if ($res.Ok) {
            $rtt = $res.Rtt
            $Global:CachedLink  = "$($pair.Alias) ($($pair.Label)) · 在线 · 延迟 ${rtt}ms"
            $Global:CachedColor = if ($rtt -lt 400) { "Green" } else { "Yellow" }
            if (-not $Quiet) {
                $warn = if ($rtt -ge 400) { " [网络略有波动]" } else { "" }
                Write-Ts "已连通 ✓" "$($pair.Alias) ($($pair.Label)) 延迟 ${rtt}ms$warn" $Global:CachedColor
            }
            return $pair.Alias
        }
        if (-not $Quiet) {
            Write-Ts "未通" "$($pair.Alias) 不可达 ($($res.Reason))，尝试下一链路..." "DarkYellow"
        }
    }
    $Global:CachedLink  = "离线 / 不可达（请检查电脑与无人机 Wi-Fi）"
    $Global:CachedColor = "Red"
    if (-not $Quiet) {
        Write-Ts "断连 ✗" "drone-lidar 与 drone-lidar-lan 均不可达！请检查网络或等待切网完成。" "Red"
    }
    return $null
}

function Invoke-Drone([string]$Desc, [string]$Cmd, [int]$TimeoutSec = 6) {
    Write-Host ""
    Write-Ts "开始执行" $Desc "Cyan"
    $h = Probe-DroneHost
    if (-not $h) {
        Set-LastOp $false $Desc "无法连接无人机（网络断连或切网中）"
        return $false
    }

    Write-Ts "下发指令" "[$h] 正在执行: $Cmd （实时回显中，请稍候...）" "Yellow"
    $sw = [System.Diagnostics.Stopwatch]::StartNew()
    & ssh -o BatchMode=yes -o ConnectTimeout=$TimeoutSec -o ServerAliveInterval=5 -o ServerAliveCountMax=2 $h $Cmd 2>&1 | ForEach-Object {
        Write-Host "    $_"
    }
    $code = $LASTEXITCODE
    $sw.Stop()
    $sec = [math]::Round($sw.Elapsed.TotalSeconds, 1)

    if ($code -eq 0) {
        Write-Ts "完成 ✓" "$Desc 执行成功 (耗时 ${sec}s)" "Green"
        Set-LastOp $true $Desc "耗时 ${sec}s ($h)"
        return $true
    } elseif ($code -eq 255) {
        Write-Ts "网络中断 ✗" "$Desc 期间 SSH 连接断开或超时 (耗时 ${sec}s)，请检查 Wi-Fi 波动！" "Red"
        Set-LastOp $false $Desc "SSH 断连/超时 (${sec}s)"
        return $false
    } else {
        Write-Ts "失败 ✗" "$Desc 返回错误 (退出码=$code, 耗时 ${sec}s)，请查看上方提示！" "Red"
        Set-LastOp $false $Desc "退出码=$code (${sec}s)"
        return $false
    }
}

function Wait-ForNetwork([string]$TargetAlias, [string]$TargetLabel, [int]$MaxSec = 20) {
    Write-Ts "切网等待" "等待无人机切到 $TargetLabel（最多监测 ${MaxSec}s，如切 drone_101 请同时把电脑连上 drone_101）..." "Yellow"
    $sw = [System.Diagnostics.Stopwatch]::StartNew()
    while ($sw.Elapsed.TotalSeconds -lt $MaxSec) {
        $elapsed = [int]$sw.Elapsed.TotalSeconds
        Write-Host -NoNewline "`r    [检测中 ${elapsed}s/${MaxSec}s] 正在探测 $TargetAlias ...   "
        $res = Test-SshHard $TargetAlias 3000
        if ($res.Ok) {
            Write-Host ""
            Write-Ts "上线 ✓" "无人机已在新网络上线：$TargetAlias ($TargetLabel, 延迟 $($res.Rtt)ms)" "Green"
            $Global:CachedLink  = "$TargetAlias ($TargetLabel) · 在线 · 延迟 $($res.Rtt)ms"
            $Global:CachedColor = "Green"
            return $true
        }
        Start-Sleep -Seconds 2
    }
    Write-Host ""
    Write-Ts "提示" "${MaxSec}s 内暂未连上 $TargetAlias（若你尚未切换电脑 Wi-Fi，切好后按 R 刷新状态即可）" "DarkYellow"
    return $false
}

Clear-Host
Write-Ts "初始化" "正在启动 UAV 一键控制台并探测无人机链路..." "Cyan"
$null = Probe-DroneHost

while ($true) {
    Clear-Host
    Write-Host "==================================================================" -ForegroundColor Cyan
    Write-Host "   UAV 洞穴巡检一键控制台 (实时回显 / 硬超时防卡死 / 默认 D435i)" -ForegroundColor Cyan
    Write-Host "==================================================================" -ForegroundColor Cyan
    Write-Host -NoNewline "  当前链路 : "; Write-Host $Global:CachedLink -ForegroundColor $Global:CachedColor
    Write-Host -NoNewline "  上次操作 : [$Global:LastOpTime] " -ForegroundColor Gray
    Write-Host -NoNewline "$Global:LastOpStatus " -ForegroundColor $Global:LastOpColor
    Write-Host $Global:LastOpDetail
    Write-Host "------------------------------------------------------------------" -ForegroundColor DarkCyan
    Write-Host "  [1] 启动电脑端三维前端 (自动打开浏览器 ?uav=1)"
    Write-Host "  [2] 无人机硬件自检 (D435i / MID-360 / LoRa / Wi-Fi / 磁盘)"
    Write-Host "  [3] 一键开始任务/手持测试 (自动选Vicon或LIO + D435i录像 + 航点 + 悬停传帧)"
    Write-Host "  [4] 查看无人机实时状态 (位姿 / 软切换 / 悬停 / 录像 / LoRa)"
    Write-Host "  [5] 一键停止任务 + 自动 Wi-Fi 拉回视频与轨迹"
    Write-Host "  ----------------------------------------------------------------"
    Write-Host "  [6] 无人机切到动捕网 drone_101 (默认 10 分钟保底自动回切)"
    Write-Host "  [7] 无人机切回校园外网 TJ-WIFI"
    Write-Host "  [8] 仅 Wi-Fi 拉回最近一次任务数据"
    Write-Host "  [9] 取消 drone_101 自动回切定时器"
    Write-Host "  [R] 刷新检测当前无人机网络连通性与延迟"
    Write-Host "  [0] 退出"
    Write-Host "==================================================================" -ForegroundColor Cyan
    $choice = (Read-Host "请输入编号并回车").Trim().ToUpper()

    switch ($choice) {
        "R" {
            Write-Host ""
            $h = Probe-DroneHost
            Set-LastOp ([bool]$h) "刷新网络状态" $Global:CachedLink
            Start-Sleep -Milliseconds 800
        }
        "1" {
            Write-Host ""
            Write-Ts "前端启动" "正在新窗口启动 cave_monitor 三维前端 (http://127.0.0.1:8790/?uav=1)..." "Cyan"
            Start-Process cmd.exe -WorkingDirectory $RepoRoot -ArgumentList "/k", "python cave_monitor\server.py --open-browser"
            Start-Sleep -Seconds 2
            Start-Process "http://127.0.0.1:8790/?uav=1"
            Set-LastOp $true "启动三维前端" "已打开 http://127.0.0.1:8790/?uav=1"
        }
        "2" {
            $null = Invoke-Drone "硬件自检 (D435i/雷达/LoRa/Wi-Fi)" "uav check"
            Read-Host "`n按回车返回菜单"
        }
        "3" {
            $null = Invoke-Drone "启动任务/手持测试 (D435i+定位+LoRa+录像)" "uav start"
            Read-Host "`n按回车返回菜单"
        }
        "4" {
            $null = Invoke-Drone "查询实时运行状态与遥测" "uav status"
            Read-Host "`n按回车返回菜单"
        }
        "5" {
            $stopped = Invoke-Drone "安全停止任务并落盘视频/航点" "uav stop"
            if ($stopped) {
                Write-Host ""
                Write-Ts "拉取数据" "正在通过 Wi-Fi 拉回最新任务数据（检测视频 + 路径点 + 抓拍图）..." "Yellow"
                & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $RepoRoot "pull_uav_mission.ps1")
                if ($LASTEXITCODE -eq 0) {
                    Set-LastOp $true "停止并拉回任务数据" "视频与航点已保存至 uav_missions\"
                    $missionsDir = Join-Path $RepoRoot "uav_missions"
                    if (Test-Path $missionsDir) {
                        Start-Process explorer.exe $missionsDir
                    }
                } else {
                    Set-LastOp $false "Wi-Fi 拉回任务数据" "停机已成功，但拉取中断，可按 [8] 重试拉回"
                }
            }
            Read-Host "`n按回车返回菜单"
        }
        "6" {
            Write-Ts "提示" "下发切网后原 SSH 约 1 秒断开属正常现象..." "DarkYellow"
            $ok = Invoke-Drone "无人机切换到 drone_101 (600s 保底回切)" "uav wifi-vicon 600"
            if ($ok) {
                Start-Sleep -Seconds 3
                $null = Wait-ForNetwork "drone-lidar-lan" "drone_101 动捕网" 20
            }
            Read-Host "`n按回车返回菜单"
        }
        "7" {
            Write-Ts "提示" "下发切回外网后原 SSH 约 1 秒断开属正常现象..." "DarkYellow"
            $ok = Invoke-Drone "无人机切回外网 TJ-WIFI" "uav wifi-net"
            if ($ok) {
                Start-Sleep -Seconds 4
                $null = Wait-ForNetwork "drone-lidar" "外网/Tailscale" 20
            }
            Read-Host "`n按回车返回菜单"
        }
        "8" {
            Write-Host ""
            Write-Ts "拉取数据" "正在通过 Wi-Fi 拉回最近一次任务数据..." "Cyan"
            & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $RepoRoot "pull_uav_mission.ps1")
            if ($LASTEXITCODE -eq 0) {
                Set-LastOp $true "Wi-Fi 拉回任务数据" "已保存至 uav_missions\"
                Start-Process explorer.exe (Join-Path $RepoRoot "uav_missions")
            } else {
                Set-LastOp $false "Wi-Fi 拉回任务数据" "传输失败，请检查网络后重试"
            }
            Read-Host "`n按回车返回菜单"
        }
        "9" {
            $null = Invoke-Drone "取消 drone_101 自动回切定时器" "uav wifi-lock"
            Read-Host "`n按回车返回菜单"
        }
        "0" {
            break
        }
        default {
            Write-Ts "提示" "无效选项：$choice" "Yellow"
            Start-Sleep -Seconds 1
        }
    }
    if ($choice -eq "0") { break }
}
