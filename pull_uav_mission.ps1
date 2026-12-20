param(
    [string]$HostAlias = "auto",
    [string]$Mission = "latest",
    [string]$DestRoot = (Join-Path $PSScriptRoot "uav_missions"),
    [switch]$List,
    [switch]$NoVideo
)

$ErrorActionPreference = "Stop"

function Write-Ts([string]$Tag, [string]$Msg, [string]$Color = "White") {
    $ts = Get-Date -Format "HH:mm:ss"
    Write-Host "[$ts] [$Tag] $Msg" -ForegroundColor $Color
}

function Invoke-SshTimeout([string]$Alias, [string]$RemoteCmd, [int]$HardTimeoutMs = 10000, [int]$Retries = 2) {
    for ($attempt = 1; $attempt -le $Retries; $attempt++) {
        $sw = [System.Diagnostics.Stopwatch]::StartNew()
        $psi = New-Object System.Diagnostics.ProcessStartInfo
        $psi.FileName = "ssh.exe"
        $escaped = $RemoteCmd.Replace('"', '\"')
        $psi.Arguments = "-o BatchMode=yes -o ConnectTimeout=6 -o ServerAliveInterval=3 -o ServerAliveCountMax=1 $Alias `"$escaped`""
        $psi.UseShellExecute = $false
        $psi.RedirectStandardOutput = $true
        $psi.RedirectStandardError = $true
        $p = [System.Diagnostics.Process]::Start($psi)
        $outTask = $p.StandardOutput.ReadToEndAsync()
        $errTask = $p.StandardError.ReadToEndAsync()
        $done = $p.WaitForExit($HardTimeoutMs)
        $sw.Stop()
        if ($done -and $p.ExitCode -eq 0) {
            return @{ Ok = $true; Rtt = $sw.ElapsedMilliseconds; Out = $outTask.Result.Trim(); Err = $errTask.Result.Trim() }
        }
        if (-not $done) {
            try { $p.Kill() } catch {}
            $reason = "硬超时 (${HardTimeoutMs}ms)"
        } else {
            $reason = $errTask.Result.Trim()
            if (-not $reason) { $reason = "exit=$($p.ExitCode)" }
        }
        if ($attempt -lt $Retries) {
            Write-Ts "重试" "$Alias 第 $attempt 次失败 ($reason)，正在自动重试..." "DarkYellow"
            Start-Sleep -Milliseconds 600
        } else {
            return @{ Ok = $false; Rtt = $sw.ElapsedMilliseconds; Out = ""; Err = $reason }
        }
    }
}

function Resolve-DroneHost([string]$Requested) {
    if ($Requested -ne "auto") {
        Write-Ts "探测" "正在连接指定主机: $Requested..." "DarkCyan"
        $res = Invoke-SshTimeout $Requested "echo ok" 9000 2
        if ($res.Ok) {
            Write-Ts "连通 ✓" "主机 $Requested 连接正常 (延迟 $($res.Rtt) ms)" "Green"
            return $Requested
        }
        throw "无法连接指定主机 $Requested ($($res.Err))"
    }
    foreach ($pair in @(
        @{ Alias = "drone-lidar";     Label = "外网/Tailscale";      TimeoutMs = 9000; Retries = 2 },
        @{ Alias = "drone-lidar-lan"; Label = "drone_101 动捕局域网"; TimeoutMs = 4000; Retries = 1 }
    )) {
        Write-Ts "探测" "尝试连接 $($pair.Alias) ($($pair.Label))..." "DarkCyan"
        $res = Invoke-SshTimeout $pair.Alias "echo ok" $pair.TimeoutMs $pair.Retries
        if ($res.Ok) {
            Write-Ts "连通 ✓" "已连接 $($pair.Alias) ($($pair.Label), 延迟 $($res.Rtt) ms)" "Green"
            return $pair.Alias
        }
        Write-Ts "未通" "$($pair.Alias) 不可达 ($($res.Err))，尝试下一链路..." "DarkYellow"
    }
    throw "drone-lidar 和 drone-lidar-lan 均无法连接，请检查电脑与无人机的 Wi-Fi。"
}

$remote = Resolve-DroneHost $HostAlias
$remoteRoot = "/home/nvidia/28com_uav_riskmap/logs/missions"

if ($List) {
    Write-Ts "查询" "正在列出机载历史任务..." "Cyan"
    $r = Invoke-SshTimeout $remote "ls -lh $remoteRoot" 10000 2
    if (-not $r.Ok) { throw "列出任务失败: $($r.Err)" }
    Write-Host $r.Out
    exit 0
}

Write-Ts "步骤 1/3" "正在查询机载任务目录 ($Mission) 与总大小..." "Cyan"
$queryCmd = if ($Mission -eq "latest") {
    "D=`$(readlink -f $remoteRoot/latest 2>/dev/null || ls -dt $remoteRoot/mission_* 2>/dev/null | head -n 1); [ -n `"`$D`" ] && echo `"`$D|`$(du -sb `"`$D`" | awk '{print `$1}')|`$(du -sh `"`$D`" | awk '{print `$1}')`""
} else {
    "D=$remoteRoot/$Mission; [ -d `"`$D`" ] && echo `"`$D|`$(du -sb `"`$D`" | awk '{print `$1}')|`$(du -sh `"`$D`" | awk '{print `$1}')`""
}
$qRes = Invoke-SshTimeout $remote $queryCmd 12000 2
if (-not $qRes.Ok -or -not $qRes.Out) {
    throw "查询机载任务失败: $($qRes.Err)"
}
$parts = $qRes.Out.Split("|")
$resolved   = $parts[0].Trim()
$totalBytes = [int64]$parts[1].Trim()
$sizeHuman  = $parts[2].Trim()
$missionId  = Split-Path -Leaf $resolved

New-Item -ItemType Directory -Force -Path $DestRoot | Out-Null
$localDir = Join-Path $DestRoot $missionId

Write-Ts "步骤 2/3" "开始 Wi-Fi 拉取 $missionId (总大小 $sizeHuman$(if($NoVideo){', 仅拉轨迹/抓拍图/LoRa'}) ) -> $localDir" "Yellow"
if ($remote -eq "drone-lidar" -and -not $NoVideo -and $totalBytes -gt 5MB) {
    Write-Ts "速率提示" "当前走 Tailscale 外网中继，校园网下传大视频可能较慢 (~10-50 KB/s)；建议电脑与飞机同连 drone_101 局域网再拉视频（仅需 2~3 秒）！" "DarkYellow"
}
$scpSrc = if ($NoVideo) {
    New-Item -ItemType Directory -Force -Path $localDir | Out-Null
    "${remote}:${resolved}/waypoints ${remote}:${resolved}/captures ${remote}:${resolved}/lora"
} else {
    "${remote}:${resolved}"
}
$scpDst = if ($NoVideo) { $localDir } else { $DestRoot }
$success = $false
for ($attempt = 1; $attempt -le 2; $attempt++) {
    $swPull = [System.Diagnostics.Stopwatch]::StartNew()
    $psi = New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName = "scp.exe"
    $psi.Arguments = "-r -o BatchMode=yes -o ConnectTimeout=8 -o ServerAliveInterval=5 -o ServerAliveCountMax=2 $scpSrc `"$scpDst`""
    $psi.UseShellExecute = $false
    $psi.RedirectStandardError = $true
    $p = [System.Diagnostics.Process]::Start($psi)
    $errTask = $p.StandardError.ReadToEndAsync()

    $lastBytes = -1L
    $lastProgressSec = 0.0
    $stalled = $false
    while (-not $p.WaitForExit(1500)) {
        $curBytes = 0L
        if (Test-Path $localDir) {
            $curBytes = (Get-ChildItem -Path $localDir -Recurse -File -ErrorAction SilentlyContinue | Measure-Object -Property Length -Sum).Sum
            if ($null -eq $curBytes) { $curBytes = 0L }
        }
        $el = $swPull.Elapsed.TotalSeconds
        if ($curBytes -ne $lastBytes) {
            $lastBytes = $curBytes
            $lastProgressSec = $el
        }
        $mbCur = [math]::Round($curBytes / 1MB, 2)
        $mbTot = [math]::Round([math]::Max(1, $totalBytes) / 1MB, 2)
        $pct   = [math]::Min(100, [math]::Round(100.0 * $curBytes / [math]::Max(1, $totalBytes), 0))
        $kbps  = if ($el -gt 0.5) { [math]::Round(($curBytes / 1024.0) / $el, 0) } else { 0 }
        Write-Ts "传输中" "$mbCur / $mbTot MB (${pct}%, ${kbps} KB/s, 已耗时 $([int]$el)s)" "DarkCyan"
        if (($el - $lastProgressSec) -ge 20) {
            Write-Ts "卡顿检测" "连续 20s 无新字节到达（中继网络卡顿），正在中止并重试..." "Red"
            try { $p.Kill() } catch {}
            $stalled = $true
            break
        }
    }
    $swPull.Stop()
    if (-not $stalled -and $p.ExitCode -eq 0) {
        $success = $true
        break
    }
    if ($attempt -lt 2) {
        Write-Ts "重试" "正在发起第 $($attempt + 1) 次拉取..." "DarkYellow"
        Start-Sleep -Seconds 1
    } else {
        $errMsg = if ($stalled) { "传输卡顿超时" } else { $errTask.Result.Trim() }
        Write-Ts "失败 ✗" "Wi-Fi 拉取失败 ($errMsg)。建议切换到同一局域网（如 drone_101）或稍后重试！" "Red"
        exit 1
    }
}

Write-Ts "步骤 3/3" "拉取完成 (耗时 $([math]::Round($swPull.Elapsed.TotalSeconds,1))s)，校验本地文件：" "Green"
Get-ChildItem -Path $localDir -Recurse -File | ForEach-Object {
    $rel = $_.FullName.Substring($localDir.Length + 1)
    $kb = [math]::Round($_.Length / 1024.0, 1)
    Write-Host ("    {0,-46} {1,9} KB" -f $rel, $kb)
}
Write-Ts "成功 ✓" "任务已保存至: $localDir" "Green"
