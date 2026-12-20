param(
    [Parameter(Position = 0)]
    [ValidateSet("menu", "start-ground", "stop-ground", "status", "watch", "standby", "launch", "abort", "reset", "rehearsal", "sync-all", "uav-start", "uav-stop", "ugv-start", "ugv-stop", "pull-data")]
    [string]$Action = "menu",
    [string]$SerialPort = "",
    [string]$GatewayUrl = "http://127.0.0.1:8765",
    [string]$FrontendUrl = "http://127.0.0.1:8790",
    [string]$UavHost = "drone-lidar",
    [string]$UgvHost = "ugv",
    [string]$UavBridgeUrl = "http://100.118.209.118:8090",
    [string]$UavCmdUrl = "http://100.118.209.118:8095",
    [string]$UgvCmdUrl = "",
    [int]$TriggerNodes = 3,
    [switch]$DemoGateway,
    [switch]$AutoArm,
    [switch]$Force,
    [switch]$NoBrowser
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$RuntimeDir = Join-Path $RepoRoot "runtime"
$PidFile = Join-Path $RuntimeDir "joint_controller_pids.json"
$ConfigFile = Join-Path $RuntimeDir "joint_controller_config.json"

if (-not (Test-Path $RuntimeDir)) { New-Item -ItemType Directory -Path $RuntimeDir -Force | Out-Null }

# Load persisted host/URL settings if present and not overridden on CLI
$StateCfg = @{
    SerialPort   = $SerialPort
    GatewayUrl   = $GatewayUrl
    FrontendUrl  = $FrontendUrl
    UavHost      = $UavHost
    UgvHost      = $UgvHost
    UavBridgeUrl = $UavBridgeUrl
    UavCmdUrl    = $UavCmdUrl
    UgvCmdUrl    = $UgvCmdUrl
    TriggerNodes = $TriggerNodes
    PcFrontendLan = "http://100.95.43.108:8790"
}
if (Test-Path $ConfigFile) {
    try {
        $saved = Get-Content $ConfigFile -Raw -Encoding UTF8 | ConvertFrom-Json
        foreach ($k in @("SerialPort","UavHost","UgvHost","UavBridgeUrl","UavCmdUrl","UgvCmdUrl","PcFrontendLan")) {
            if (-not $PSBoundParameters.ContainsKey($k) -and $saved.$k) { $StateCfg[$k] = [string]$saved.$k }
        }
        if (-not $PSBoundParameters.ContainsKey("TriggerNodes") -and $saved.TriggerNodes) {
            $StateCfg["TriggerNodes"] = [int]$saved.TriggerNodes
        }
    } catch {}
}

function OrDefault($val, [string]$fallback) {
    if ($null -ne $val -and "$val" -ne "") { return "$val" }
    return $fallback
}

function Save-ControllerConfig {
    $StateCfg | ConvertTo-Json -Depth 4 | Set-Content -Path $ConfigFile -Encoding UTF8
}

function Invoke-ApiJson {
    param(
        [string]$Url,
        [string]$Method = "GET",
        [hashtable]$Body = $null,
        [int]$TimeoutSec = 3
    )
    $params = @{
        Uri             = $Url
        Method          = $Method
        TimeoutSec      = $TimeoutSec
        UseBasicParsing = $true
        ErrorAction     = "Stop"
    }
    if ($null -ne $Body) {
        $params["ContentType"] = "application/json; charset=utf-8"
        $params["Body"] = ([System.Text.Encoding]::UTF8.GetBytes(($Body | ConvertTo-Json -Depth 6 -Compress)))
    }
    $resp = Invoke-WebRequest @params
    return ($resp.Content | ConvertFrom-Json)
}

function Test-SshHost([string]$HostAlias) {
    if (-not $HostAlias) { return @{ Ok = $false; Msg = "未配置 SSH 主机" } }
    try {
        $out = ssh -o ConnectTimeout=3 -o BatchMode=yes $HostAlias "hostname" 2>&1
        if ($LASTEXITCODE -eq 0) {
            return @{ Ok = $true; Msg = ($out | Out-String).Trim() }
        }
        return @{ Ok = $false; Msg = ($out | Out-String).Trim() }
    } catch {
        return @{ Ok = $false; Msg = $_.Exception.Message }
    }
}

function List-ComPorts {
    Write-Host "`n[串口扫描] 当前 USB 串口：" -ForegroundColor Cyan
    python -c "
import serial.tools.list_ports as lp
ports = list(lp.comports())
if not ports:
    print('  (未检测到串口设备)')
for p in ports:
    print(f'  {p.device:8s} | {p.description}')
"
}

function Start-GroundStation {
    Write-Host "`n================ 启动地面站（数据采集 + 3D 前端 + 联调调度） ================" -ForegroundColor Cyan
    $gwPort = ([uri]$StateCfg.GatewayUrl).Port
    $fePort = ([uri]$StateCfg.FrontendUrl).Port
    $gwArgs = @("tools\gateway_dashboard.py", "--http-port", "$gwPort", "--uav-url", $StateCfg.UavBridgeUrl, "--no-browser")
    if ($DemoGateway) {
        $gwArgs += "--demo"
    } elseif ($StateCfg.SerialPort) {
        $gwArgs += @("--serial-port", $StateCfg.SerialPort)
    }

    $feArgs = @("cave_monitor\server.py", "--port", "$fePort", "--gateway", $StateCfg.GatewayUrl, "--uav", $StateCfg.UavBridgeUrl, "--uav-cmd", $StateCfg.UavCmdUrl, "--trigger-nodes", "$($StateCfg.TriggerNodes)")
    if ($StateCfg.UgvCmdUrl) { $feArgs += @("--ugv-cmd", $StateCfg.UgvCmdUrl) }
    if (-not $NoBrowser) { $feArgs += @("--open-browser", "--path", "/?source=live&uav=1") }

    $gwLog = Join-Path $RuntimeDir "gateway_dashboard.log"
    $feLog = Join-Path $RuntimeDir "cave_monitor.log"

    $gwProc = Start-Process -FilePath "python" -ArgumentList $gwArgs -WorkingDirectory $RepoRoot -PassThru -WindowStyle Minimized -RedirectStandardOutput $gwLog -RedirectStandardError (Join-Path $RuntimeDir "gateway_dashboard.err.log")
    Start-Sleep -Seconds 2
    $feProc = Start-Process -FilePath "python" -ArgumentList $feArgs -WorkingDirectory $RepoRoot -PassThru -WindowStyle Minimized -RedirectStandardOutput $feLog -RedirectStandardError (Join-Path $RuntimeDir "cave_monitor.err.log")
    Start-Sleep -Seconds 2

    @{
        gateway_pid  = $gwProc.Id
        frontend_pid = $feProc.Id
        started_at   = (Get-Date).ToString("o")
        gateway_url  = $StateCfg.GatewayUrl
        frontend_url = $StateCfg.FrontendUrl
    } | ConvertTo-Json | Set-Content -Path $PidFile -Encoding UTF8

    Write-Host "  [OK] 网关数据采集服务已启动 (PID=$($gwProc.Id)): $($StateCfg.GatewayUrl)" -ForegroundColor Green
    Write-Host "  [OK] 3D 监测前端与联调总控已启动 (PID=$($feProc.Id)): $($StateCfg.FrontendUrl)" -ForegroundColor Green
    Write-Host "  [提示] 日志路径: $RuntimeDir" -ForegroundColor DarkGray
}

function Stop-GroundStation {
    if (-not (Test-Path $PidFile)) {
        Write-Host "未找到运行中的地面站 PID 记录 ($PidFile)。" -ForegroundColor Yellow
        return
    }
    $pids = Get-Content $PidFile -Raw | ConvertFrom-Json
    foreach ($label in @("frontend_pid", "gateway_pid")) {
        $id = $pids.$label
        if ($id) {
            try {
                Stop-Process -Id $id -Force -ErrorAction SilentlyContinue
                Write-Host "  [STOP] 已停止 $label (PID=$id)" -ForegroundColor Yellow
            } catch {}
        }
    }
    Remove-Item $PidFile -Force -ErrorAction SilentlyContinue
}

function Show-GlobalStatusReport([switch]$CheckSsh) {
    $nowStr = (Get-Date).ToString("yyyy-MM-dd HH:mm:ss")
    Write-Host "`n================================================================================" -ForegroundColor DarkCyan
    Write-Host "  空地协同隧道监测联调 · 全局实时状态与异常诊断报告 ($nowStr)" -ForegroundColor Cyan
    Write-Host "================================================================================" -ForegroundColor DarkCyan

    $allIssues = New-Object System.Collections.Generic.List[string]

    # 1. Gateway Dashboard (:8765)
    $gwSnap = $null
    try {
        $gwSnap = Invoke-ApiJson -Url "$($StateCfg.GatewayUrl)/api/snapshot?limit=1" -TimeoutSec 2
        $st = $gwSnap.status
        $connColor = if ($st.connected) { "Green" } else { "Yellow" }
        Write-Host "`n[1] 地面数据采集网关 ($($StateCfg.GatewayUrl))" -ForegroundColor White
        Write-Host ("    串口状态 : {0} (port={1}) | 已收包={2} | 错包={3} | 信道占用={4}%" -f $st.connection_state, (OrDefault $st.serial_port "—"), $st.received, $st.malformed, $gwSnap.channel.estimated_occupancy_pct) -ForegroundColor $connColor
        Write-Host ("    CSV 落盘 : {0}" -f (OrDefault $st.output_file "尚未收到数据包")) -ForegroundColor DarkGray
        if (-not $st.connected) { $allIssues.Add("[WARN] 地面网关串口未连接 ($($st.connection_state))") }
    } catch {
        Write-Host "`n[1] 地面数据采集网关 ($($StateCfg.GatewayUrl)) : 离线 / 未启动" -ForegroundColor Red
        $allIssues.Add("[ERROR] 地面数据采集网关 ($($StateCfg.GatewayUrl)) 未启动或不可达")
    }

    # 2. 3D Frontend & Joint Dispatch Coordinator (:8790)
    $joint = $null
    try {
        $joint = Invoke-ApiJson -Url "$($StateCfg.FrontendUrl)/api/joint/status?poll_vehicles=1" -TimeoutSec 4
        $pColor = switch ($joint.phase) {
            "STANDBY_READY" { "Yellow" }
            "DISPATCHED"    { "Green" }
            "COMPLETED"     { "Cyan" }
            "ABORTED"       { "Red" }
            default         { "White" }
        }
        Write-Host "`n[2] 联调调度状态机 & 3D 前端 ($($StateCfg.FrontendUrl))" -ForegroundColor White
        Write-Host ("    当前阶段 : {0}  ({1})" -f $joint.phase, $joint.phase_reason) -ForegroundColor $pColor
        Write-Host ("    异常进度 : {0} / {1} 个异常点位触发待命 | 在线固定节点: {2} 个 ({3})" -f $joint.anomaly_count, $joint.config.trigger_min_nodes, $joint.gateway.online_count, (OrDefault ($joint.gateway.online_nodes -join ",") "无"))
        Write-Host ("    UAV 目标 : [{0}] | 控制口: {1} ({2})" -f (OrDefault ($joint.uav.assigned_targets -join ",") "—"), (OrDefault $joint.uav.cmd_url "未配"), $(if($joint.uav.reachable){"ONLINE: $($joint.uav.phase)"}else{"OFFLINE"})) -ForegroundColor $(if($joint.uav.reachable){"Green"}else{"Yellow"})
        Write-Host ("    UGV 目标 : [{0}] | 控制口: {1} ({2})" -f (OrDefault ($joint.ugv.assigned_targets -join ",") "—"), (OrDefault $joint.ugv.cmd_url "未配"), $(if($joint.ugv.reachable){"ONLINE: $($joint.ugv.phase)"}else{"OFFLINE"})) -ForegroundColor $(if($joint.ugv.reachable){"Green"}else{"Yellow"})
    } catch {
        Write-Host "`n[2] 3D 前端与联调总控 ($($StateCfg.FrontendUrl)) : 离线 / 未启动" -ForegroundColor Red
        $allIssues.Add("[ERROR] 3D 前端服务 ($($StateCfg.FrontendUrl)) 未启动或不可达")
    }

    # 3. Fixed Sensor Anomalies & Visual Boost/Relax Leases
    Write-Host "`n[3] 固定节点异常列表与视觉双向调频租约" -ForegroundColor White
    if ($joint -and $joint.anomalies -and $joint.anomalies.Count -gt 0) {
        foreach ($a in $joint.anomalies) {
            $c = if ($a.level -eq "high") { "Red" } else { "Yellow" }
            Write-Host ("    - N{0:D2} | 风险={1}分 ({2}) | 协同={3} | 原因={4}" -f [int]$a.node_id, $a.score, $a.level, $a.synergy_state, (OrDefault ($a.reasons -join "、") "超阈值")) -ForegroundColor $c
        }
    } else {
        Write-Host "    (当前无超阈值异常节点)" -ForegroundColor DarkGray
    }
    if ($gwSnap -and $gwSnap.inspection -and $gwSnap.inspection.nodes -and $gwSnap.inspection.nodes.Count -gt 0) {
        Write-Host "    视觉→周期闭环租约：" -ForegroundColor Cyan
        foreach ($n in $gwSnap.inspection.nodes) {
            $modeTag = if ($n.action_mode -eq "relax") { "Relax降频" } else { "Boost加密" }
            Write-Host ("      N{0:D2} [{1}] 状态={2} 需求={3}% 剩余={4}s 原因={5}" -f [int]$n.node_id, $modeTag, $n.status, $n.demand_percent, $n.remaining_seconds, $n.reason)
        }
    }

    # 4. Optional Direct SSH Check for UAV & UGV
    if ($CheckSsh) {
        Write-Host "`n[4] 无人机 / 无人车 SSH 连通性检查" -ForegroundColor White
        $uavSsh = Test-SshHost $StateCfg.UavHost
        $ugvSsh = Test-SshHost $StateCfg.UgvHost
        Write-Host ("    UAV ({0}) : {1}" -f $StateCfg.UavHost, $(if($uavSsh.Ok){"SSH ONLINE ($($uavSsh.Msg))"}else{"SSH OFFLINE ($($uavSsh.Msg))"})) -ForegroundColor $(if($uavSsh.Ok){"Green"}else{"Yellow"})
        Write-Host ("    UGV ({0}) : {1}" -f $StateCfg.UgvHost, $(if($ugvSsh.Ok){"SSH ONLINE ($($ugvSsh.Msg))"}else{"SSH OFFLINE ($($ugvSsh.Msg))"})) -ForegroundColor $(if($ugvSsh.Ok){"Green"}else{"Yellow"})
    }

    # 5. Unified Issues & Exceptions Summary
    Write-Host "`n[5] 当前系统异常与故障汇总" -ForegroundColor White
    if ($joint -and $joint.issues) {
        foreach ($iss in $joint.issues) {
            $tag = if ($iss.severity -eq "error") { "[ERROR]" } else { "[WARN]" }
            $allIssues.Add("$tag ($($iss.component)) $($iss.message)")
        }
    }
    if ($allIssues.Count -eq 0) {
        Write-Host "    ALL CLEAR — 系统全部组件正常，无未处理异常。" -ForegroundColor Green
    } else {
        foreach ($line in ($allIssues | Select-Object -Unique)) {
            $col = if ($line.StartsWith("[ERROR]")) { "Red" } else { "Yellow" }
            Write-Host "    $line" -ForegroundColor $col
        }
    }
    Write-Host "================================================================================`n" -ForegroundColor DarkCyan
}

function Start-RemoteUavStandby {
    Write-Host "`n[UAV] 通过 SSH ($($StateCfg.UavHost)) 启动无人机 LoRa(N17) + 分割上传 + 待命门控 (:8095)..." -ForegroundColor Cyan
    $feLan = $StateCfg.PcFrontendLan
    $remoteCmd = @"
set -e
source /opt/ros/noetic/setup.bash
[ -f ~/cave_lora_ws/devel/setup.bash ] && source ~/cave_lora_ws/devel/setup.bash
mkdir -p ~/28com_uav_riskmap/logs/joint_standby
nohup python3 ~/cave_lora_ws/src/cave_lora_uav/scripts/uav_lora_node.py --platform uav --assigned-nodes 11,12,14 >~/28com_uav_riskmap/logs/joint_standby/lora_uav.log 2>&1 &
echo \$! >~/28com_uav_riskmap/logs/joint_standby/lora_uav.pid
FRONTEND_URL='$feLan' bash ~/28com_uav_riskmap/shfiles/lidar_inspection_flight.sh start --wait-lora --wait-command --cmd-port 8095
echo 'UAV_STANDBY_LAUNCHED'
"@
    ssh -o ConnectTimeout=8 -o BatchMode=yes $StateCfg.UavHost ($remoteCmd.Replace("`r`n","`n"))
}

function Stop-RemoteUav {
    Write-Host "`n[UAV] 停止无人机机载进程..." -ForegroundColor Yellow
    $remoteCmd = "bash ~/28com_uav_riskmap/shfiles/lidar_inspection_flight.sh stop || true; pkill -f uav_lora_node.py || true; echo UAV_STOPPED"
    ssh -o ConnectTimeout=8 -o BatchMode=yes $StateCfg.UavHost $remoteCmd
}

function Start-RemoteUgvStandby {
    Write-Host "`n[UGV] 通过 SSH ($($StateCfg.UgvHost)) 启动无人车 LoRa(N16) + 分割上传 + 待命门控 (:8096)..." -ForegroundColor Cyan
    $feLan = $StateCfg.PcFrontendLan
    $remoteCmd = "nohup env FRONTEND_URL='$feLan' ASSIGNED_NODES='6,7,8,9' bash ~/ugv_inspection_stack/shfiles/start_ugv_joint_inspection.sh >/tmp/ugv_joint.log 2>&1 & echo UGV_STANDBY_LAUNCHED"
    ssh -o ConnectTimeout=8 -o BatchMode=yes $StateCfg.UgvHost $remoteCmd
}

function Stop-RemoteUgv {
    Write-Host "`n[UGV] 停止无人车机载进程..." -ForegroundColor Yellow
    $remoteCmd = "pkill -f ugv_inspection_mission.py || true; pkill -f hover_seg_uploader.py || true; pkill -f uav_lora_node.py || true; echo UGV_STOPPED"
    ssh -o ConnectTimeout=8 -o BatchMode=yes $StateCfg.UgvHost $remoteCmd
}

function Run-OfflineRehearsal {
    Write-Host "`n[离线联调仿真] 正在验证：注入4个节点异常 -> 自动进入待命 -> 解锁启动..." -ForegroundColor Cyan
    try {
        $simNodes = @(
            @{ node_id = 14; score = 88; synergy_state = "corroborated"; reasons = @("距离偏离基准", "振动位移偏高") },
            @{ node_id = 12; score = 82; synergy_state = "single_modal"; reasons = @("振动速度偏高") },
            @{ node_id = 6;  score = 86; synergy_state = "corroborated"; reasons = @("倾角偏离基准", "多传感器DST协同互证") },
            @{ node_id = 7;  score = 78; synergy_state = "corroborated"; reasons = @("检测到水浸报警状态") }
        )
        $res1 = Invoke-ApiJson -Url "$($StateCfg.FrontendUrl)/api/joint/simulate" -Method "POST" -Body @{ nodes = $simNodes }
        Write-Host ("  [1/3] 注入 4 点异常后阶段: {0} | UAV目标=[{1}] | UGV目标=[{2}]" -f $res1.phase, ($res1.uav.assigned_targets -join ","), ($res1.ugv.assigned_targets -join ",")) -ForegroundColor Green
        $res2 = Invoke-ApiJson -Url "$($StateCfg.FrontendUrl)/api/joint/launch" -Method "POST" -Body @{ platforms = @("uav","ugv"); auto_arm = $false }
        Write-Host ("  [2/3] 发出启动解锁指令后阶段: {0} | {1}" -f $res2.phase, $res2.phase_reason) -ForegroundColor Green
        Show-GlobalStatusReport
    } catch {
        Write-Host "  [错误] 仿真失败，请先执行「启动地面站」拉起 :8790 服务：$($_.Exception.Message)" -ForegroundColor Red
    }
}

# Handle direct CLI subcommands
switch ($Action) {
    "start-ground" { Start-GroundStation; exit 0 }
    "stop-ground"  { Stop-GroundStation; exit 0 }
    "status"       { Show-GlobalStatusReport -CheckSsh; exit 0 }
    "watch"        {
        while ($true) {
            Clear-Host
            Show-GlobalStatusReport
            Write-Host "按 Ctrl+C 退出实时监控..." -ForegroundColor DarkGray
            Start-Sleep -Seconds 2
        }
    }
    "standby"      {
        $r = Invoke-ApiJson -Url "$($StateCfg.FrontendUrl)/api/joint/standby" -Method "POST" -Body @{}
        Write-Host "阶段: $($r.phase) | $($r.phase_reason)" -ForegroundColor Yellow
        exit 0
    }
    "launch"       {
        $r = Invoke-ApiJson -Url "$($StateCfg.FrontendUrl)/api/joint/launch" -Method "POST" -Body @{ platforms = @("uav","ugv"); auto_arm = [bool]$AutoArm; force = [bool]$Force }
        Write-Host "阶段: $($r.phase) | $($r.phase_reason)" -ForegroundColor Green
        exit 0
    }
    "abort"        {
        $r = Invoke-ApiJson -Url "$($StateCfg.FrontendUrl)/api/joint/abort" -Method "POST" -Body @{}
        Write-Host "阶段: $($r.phase) | $($r.phase_reason)" -ForegroundColor Red
        exit 0
    }
    "reset"        {
        $r = Invoke-ApiJson -Url "$($StateCfg.FrontendUrl)/api/joint/reset" -Method "POST" -Body @{}
        Write-Host "阶段: $($r.phase) | $($r.phase_reason)" -ForegroundColor Cyan
        exit 0
    }
    "rehearsal"    { Run-OfflineRehearsal; exit 0 }
    "sync-all"     {
        & (Join-Path $RepoRoot "uav_flight_stack\sync_to_drone_lidar.ps1") -HostAlias $StateCfg.UavHost
        & (Join-Path $RepoRoot "ugv_inspection_stack\sync_to_ugv.ps1") -HostAlias $StateCfg.UgvHost
        exit 0
    }
    "uav-start"    { Start-RemoteUavStandby; exit 0 }
    "uav-stop"     { Stop-RemoteUav; exit 0 }
    "ugv-start"    { Start-RemoteUgvStandby; exit 0 }
    "ugv-stop"     { Stop-RemoteUgv; exit 0 }
    "pull-data"    {
        & (Join-Path $RepoRoot "pull_uav_mission.ps1")
        exit 0
    }
}

# Interactive Mission Control Menu
while ($true) {
    Write-Host "`n=================== 空地协同隧道监测 · 全功能联调总控台 ===================" -ForegroundColor Cyan
    Write-Host ("  配置: 串口={0} | 触发待命>={1}点 | UAV={2} | UGV={3}" -f (OrDefault $StateCfg.SerialPort "自动"), $StateCfg.TriggerNodes, $StateCfg.UavHost, $StateCfg.UgvHost) -ForegroundColor DarkGray
    Write-Host "  --- 地面站与数据采集 ---" -ForegroundColor DarkCyan
    Write-Host "  [1] 一键启动地面站（网关数据采集 :8765 + 3D 前端与调度 :8790 + 打开浏览器）"
    Write-Host "  [2] 实时全局状态与异常健康诊断报告（含网关/节点/DST/UAV/UGV/故障清单）"
    Write-Host "  [3] 持续刷屏监控全局状态（每 2 秒自动刷新）"
    Write-Host "  --- 空地待命与解锁控制 ---" -ForegroundColor DarkCyan
    Write-Host "  [4] 手动令无人机 + 无人车进入待命状态（STANDBY_READY）"
    Write-Host "  [5] 发出启动解锁指令 -> 无人机 + 无人车自动巡检并返回！" -ForegroundColor Green
    Write-Host "  [6] 紧急中止（ABORT） / 重置联调状态（RESET）"
    Write-Host "  --- 远程访问与控制无人机 / 无人车 ---" -ForegroundColor DarkCyan
    Write-Host "  [7] 远程拉起无人机待命栈 (N17 LoRa + 分割 + :8095 门控) / 停止"
    Write-Host "  [8] 远程拉起无人车待命栈 (N16 LoRa + 分割 + :8096 门控) / 停止"
    Write-Host "  [9] 同步代码至无人机 / 无人车（一键 SSH 部署）"
    Write-Host "  --- 固件烧录、配置与离线演练 ---" -ForegroundColor DarkCyan
    Write-Host "  [F] 固件编译与逐个烧录（8-10 固定节点 + 网关240 + N16 + N17）"
    Write-Host "  [T] 离线全链路联调演练（模拟 4 点异常 -> 自动待命 -> 解锁启动）"
    Write-Host "  [C] 修改配置（串口 / 触发异常数 3或4 / 无人机&无人车 IP 与 SSH 别名）"
    Write-Host "  [P] 拉取无人机实飞照片与日志到本地 uav_missions/"
    Write-Host "  [S] 停止地面站后台进程"
    Write-Host "  [0] 退出"

    $sel = (Read-Host "`n请输入指令").Trim().ToUpper()
    switch ($sel) {
        "1" { Start-GroundStation }
        "2" { Show-GlobalStatusReport -CheckSsh }
        "3" {
            Write-Host "按 Ctrl+C 返回..." -ForegroundColor DarkGray
            try {
                while ($true) { Clear-Host; Show-GlobalStatusReport; Start-Sleep -Seconds 2 }
            } catch {}
        }
        "4" {
            try {
                $r = Invoke-ApiJson -Url "$($StateCfg.FrontendUrl)/api/joint/standby" -Method "POST" -Body @{}
                Write-Host "已进入待命: $($r.phase) | UAV=[$($r.uav.assigned_targets -join ',')] | UGV=[$($r.ugv.assigned_targets -join ',')]" -ForegroundColor Yellow
            } catch { Write-Host "操作失败: $($_.Exception.Message)" -ForegroundColor Red }
        }
        "5" {
            $armAns = (Read-Host "无人机是否同时下发软件自动 OFFBOARD+解锁 (y=自动解锁, 回车=安全等待飞手拨杆)").Trim().ToLower()
            $useAutoArm = ($armAns -eq "y")
            $forceAns = (Read-Host "如未达自动待命阈值是否强制解锁 (y/N)").Trim().ToLower()
            try {
                $r = Invoke-ApiJson -Url "$($StateCfg.FrontendUrl)/api/joint/launch" -Method "POST" -Body @{ platforms = @("uav","ugv"); auto_arm = $useAutoArm; force = ($forceAns -eq "y") }
                Write-Host "启动指令已发出！阶段=$($r.phase) | $($r.phase_reason)" -ForegroundColor Green
                Show-GlobalStatusReport
            } catch { Write-Host "启动解锁被拒绝或失败: $($_.Exception.Message)" -ForegroundColor Red }
        }
        "6" {
            $sub = (Read-Host "输入 A=紧急中止(ABORT), R=重置联调(RESET)").Trim().ToUpper()
            try {
                if ($sub -eq "A") {
                    $r = Invoke-ApiJson -Url "$($StateCfg.FrontendUrl)/api/joint/abort" -Method "POST" -Body @{}
                    Write-Host "已急停: $($r.phase_reason)" -ForegroundColor Red
                } elseif ($sub -eq "R") {
                    $r = Invoke-ApiJson -Url "$($StateCfg.FrontendUrl)/api/joint/reset" -Method "POST" -Body @{}
                    Write-Host "已重置: $($r.phase_reason)" -ForegroundColor Cyan
                }
            } catch { Write-Host "执行失败: $($_.Exception.Message)" -ForegroundColor Red }
        }
        "7" {
            $sub = (Read-Host "无人机 ($($StateCfg.UavHost)): 1=远程拉起待命栈, 2=远程停止, 3=打开SSH终端").Trim()
            if ($sub -eq "1") { Start-RemoteUavStandby }
            elseif ($sub -eq "2") { Stop-RemoteUav }
            elseif ($sub -eq "3") { ssh $StateCfg.UavHost }
        }
        "8" {
            $sub = (Read-Host "无人车 ($($StateCfg.UgvHost)): 1=远程拉起待命栈, 2=远程停止, 3=打开SSH终端").Trim()
            if ($sub -eq "1") { Start-RemoteUgvStandby }
            elseif ($sub -eq "2") { Stop-RemoteUgv }
            elseif ($sub -eq "3") { ssh $StateCfg.UgvHost }
        }
        "9" {
            $sub = (Read-Host "同步代码: 1=仅无人机, 2=仅无人车, 3=同时同步 UAV+UGV").Trim()
            if ($sub -eq "1" -or $sub -eq "3") { & (Join-Path $RepoRoot "uav_flight_stack\sync_to_drone_lidar.ps1") -HostAlias $StateCfg.UavHost }
            if ($sub -eq "2" -or $sub -eq "3") { & (Join-Path $RepoRoot "ugv_inspection_stack\sync_to_ugv.ps1") -HostAlias $StateCfg.UgvHost }
        }
        "F" { & (Join-Path $RepoRoot "scripts\flash_experiment_nodes.ps1") }
        "T" { Run-OfflineRehearsal }
        "C" {
            List-ComPorts
            $v = Read-Host "网关串口 (当前: $(OrDefault $StateCfg.SerialPort '自动'), 回车保持)"; if ($v) { $StateCfg.SerialPort = $v }
            $v = Read-Host "触发待命的异常点数量 3 或 4 (当前: $($StateCfg.TriggerNodes), 回车保持)"; if ($v) { $StateCfg.TriggerNodes = [int]$v }
            $v = Read-Host "无人机 SSH 别名 (当前: $($StateCfg.UavHost), 回车保持)"; if ($v) { $StateCfg.UavHost = $v }
            $v = Read-Host "无人机控制口 URL (当前: $($StateCfg.UavCmdUrl), 回车保持)"; if ($v) { $StateCfg.UavCmdUrl = $v }
            $v = Read-Host "无人车 SSH 别名 (当前: $($StateCfg.UgvHost), 回车保持)"; if ($v) { $StateCfg.UgvHost = $v }
            $v = Read-Host "无人车控制口 URL (如 http://192.168.x.x:8096, 当前: $($StateCfg.UgvCmdUrl), 回车保持)"; if ($v) { $StateCfg.UgvCmdUrl = $v }
            $v = Read-Host "本机前端局域网/Tailscale 地址 (供无人机/无人车回推, 当前: $($StateCfg.PcFrontendLan), 回车保持)"; if ($v) { $StateCfg.PcFrontendLan = $v }
            Save-ControllerConfig
            try {
                Invoke-ApiJson -Url "$($StateCfg.FrontendUrl)/api/joint/config" -Method "POST" -Body @{
                    trigger_min_nodes = $StateCfg.TriggerNodes
                    uav_cmd_url       = $StateCfg.UavCmdUrl
                    ugv_cmd_url       = $StateCfg.UgvCmdUrl
                } | Out-Null
                Write-Host "配置已保存并热更新至运行中的前端调度器。" -ForegroundColor Green
            } catch {
                Write-Host "配置已保存至 $ConfigFile（下次启动地面站生效）。" -ForegroundColor Green
            }
        }
        "P" { & (Join-Path $RepoRoot "pull_uav_mission.ps1") }
        "S" { Stop-GroundStation }
        "0" { break }
    }
}
