param(
    [string]$EnvName = "",
    [string]$Port = "",
    [string]$BatchNodes = "",
    [switch]$CompileOnly,
    [switch]$VerifySniffer
)
$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)

function Find-PlatformIO {
    $cmd = Get-Command pio -ErrorAction SilentlyContinue
    if ($cmd) { return @{ Exe = $cmd.Source; Prefix = @() } }
    $cmd2 = Get-Command platformio -ErrorAction SilentlyContinue
    if ($cmd2) { return @{ Exe = $cmd2.Source; Prefix = @() } }
    $candidates = @(
        "$env:USERPROFILE\.platformio\penv\Scripts\pio.exe",
        "$env:USERPROFILE\.platformio\penv\Scripts\platformio.exe",
        "$env:USERPROFILE\miniconda3\Scripts\pio.exe",
        "$env:USERPROFILE\anaconda3\Scripts\pio.exe"
    )
    foreach ($c in $candidates) {
        if (Test-Path $c) { return @{ Exe = $c; Prefix = @() } }
    }
    $py = Get-Command python -ErrorAction SilentlyContinue
    if ($py) {
        & $py.Source -m platformio --version *> $null
        if ($LASTEXITCODE -eq 0) {
            return @{ Exe = $py.Source; Prefix = @("-m", "platformio") }
        }
    }
    Write-Host "未检测到 PlatformIO Core，是否现在自动通过 pip 安装 (python -m pip install -U platformio)？" -ForegroundColor Yellow
    $ans = (Read-Host "输入 y 自动安装，直接回车退出").Trim().ToLower()
    if ($ans -eq "y") {
        python -m pip install -U platformio
        if ($LASTEXITCODE -eq 0) {
            $cmdAfter = Get-Command pio -ErrorAction SilentlyContinue
            if ($cmdAfter) { return @{ Exe = $cmdAfter.Source; Prefix = @() } }
            return @{ Exe = "python"; Prefix = @("-m", "platformio") }
        }
    }
    throw "PlatformIO (pio.exe) 未找到！请先运行: python -m pip install -U platformio"
}

$NodeEnvMap = @{
    "1"   = "node_distance_1"
    "2"   = "node_distance_2"
    "3"   = "node_distance_3"
    "4"   = "node_hwt901b_1"
    "5"   = "node_hwt901b_2"
    "6"   = "node_hwt901b_3"
    "7"   = "node_environment_1"
    "8"   = "node_environment_2"
    "9"   = "node_environment_3"
    "10"  = "node_temphum_1"
    "11"  = "node_temphum_2"
    "12"  = "node_temphum_3"
    "13"  = "node_water_1"
    "14"  = "node_water_2"
    "15"  = "node_water_3"
    "16"  = "node_sniffer"
    "17"  = "node_uav_sniffer"
    "240" = "gateway"
}

function List-SerialPorts {
    Write-Host "`n当前检测到的串口列表：" -ForegroundColor Cyan
    python -c "
import serial.tools.list_ports as lp
ports = list(lp.comports())
if not ports:
    print('  (未发现 USB 串口设备)')
for p in ports:
    print(f'  {p.device:8s} | {p.description} | {p.hwid}')
"
}

function Verify-SnifferSerial([string]$ComPort) {
    Write-Host "  [自检] 串口 $ComPort 发送 PING / STATUS 验证 SX1262 923MHz 射频..." -ForegroundColor Yellow
    python -c "
import serial, time
with serial.Serial('$ComPort', 115200, timeout=1.0) as s:
    time.sleep(1.5)
    s.reset_input_buffer()
    s.write(b'PING\nSTATUS\n')
    s.flush()
    end = time.time() + 3.0
    lines = []
    while time.time() < end:
        line = s.readline().decode('utf-8', errors='replace').strip()
        if line:
            lines.append(line)
            print('   RX:', line)
            if line.startswith('STATUS,'):
                break
    ok = any('radio=OK' in l for l in lines)
    print('  自检结论:', 'PASS (LoRa 射频正常)' if ok else 'WARN (未收到 radio=OK，请检查接线/天线)')
"
}

function Invoke-PioFlash($PioSpec, [string]$TargetEnv, [string]$TargetPort, [bool]$OnlyCompile) {
    Write-Host "`n============================================================" -ForegroundColor DarkCyan
    Write-Host " 目标环境: $TargetEnv | 串口: $(if($TargetPort){$TargetPort}else{'自动探测'}) | 模式: $(if($OnlyCompile){'仅编译'}else{'编译并烧录'})" -ForegroundColor Green
    Write-Host " 提醒: 烧录及上电前请务必拧紧 923 MHz 天线！" -ForegroundColor Yellow
    Write-Host "============================================================" -ForegroundColor DarkCyan
    $argsList = @() + $PioSpec.Prefix + @("run", "-e", $TargetEnv)
    if (-not $OnlyCompile) {
        $argsList += @("-t", "upload")
        if ($TargetPort) { $argsList += @("--upload-port", $TargetPort) }
    }
    Push-Location $RepoRoot
    try {
        & $PioSpec.Exe @argsList
        if ($LASTEXITCODE -ne 0) {
            throw "PlatformIO 执行失败 (ExitCode=$LASTEXITCODE) for $TargetEnv"
        }
    } finally {
        Pop-Location
    }
    if (-not $OnlyCompile -and $TargetPort -and ($TargetEnv -eq "node_sniffer" -or $TargetEnv -eq "node_uav_sniffer")) {
        Verify-SnifferSerial $TargetPort
    }
}

$pio = Find-PlatformIO
Write-Host ("PlatformIO: {0} {1}" -f $pio.Exe, ($pio.Prefix -join " ")) -ForegroundColor Green

if ($BatchNodes) {
    $ids = $BatchNodes.Split(",") | ForEach-Object { $_.Trim() } | Where-Object { $_ -ne "" }
    foreach ($id in $ids) {
        $envTarget = if ($NodeEnvMap.ContainsKey($id)) { $NodeEnvMap[$id] } else { $id }
        if ($CompileOnly) {
            Invoke-PioFlash $pio $envTarget "" $true
        } else {
            List-SerialPorts
            Write-Host "`n>>> 请插入节点 [$id -> $envTarget] 的 USB-C 线（确保 923 MHz 天线已旋紧）" -ForegroundColor Cyan
            $com = Read-Host "输入该节点的 COM 口（如 COM7；直接回车自动探测；输入 s 跳过）"
            if ($com -eq "s") { continue }
            Invoke-PioFlash $pio $envTarget $com $false
        }
    }
    Write-Host "`n批量处理完成！" -ForegroundColor Green
    exit 0
}

if ($EnvName) {
    $resolved = if ($NodeEnvMap.ContainsKey($EnvName)) { $NodeEnvMap[$EnvName] } else { $EnvName }
    Invoke-PioFlash $pio $resolved $Port ([bool]$CompileOnly)
    exit 0
}

# 交互式菜单（适合现场 8-10 固定节点 + 网关 + N16 + N17 逐个烧录）
while ($true) {
    Write-Host "`n================ 联调固件一键编译与烧录控制台 ================" -ForegroundColor Cyan
    Write-Host "  [1] 仅离线预编译全部联调固件（固定节点 1..15 + 网关 240 + 无人车 N16 + 无人机 N17）"
    Write-Host "  [2] 逐个烧录本次联调推荐 10 节点组合（网关240 + 无人机N17 + 无人车N16 + 固定节点 1,4,6,7,8,9,11,12,13,14）"
    Write-Host "  [3] 自定义输入节点编号逐个烧录（如: 240,17,16,6,7,8,9,11,12,14）"
    Write-Host "  [4] 查看当前 USB 串口列表"
    Write-Host "  [5] 串口自检已插入的 N16 / N17 监听节点（发送 PING / STATUS）"
    Write-Host "  [0] 退出"
    $choice = Read-Host "请选择"
    switch ($choice) {
        "1" {
            $all = @("gateway","node_uav_sniffer","node_sniffer","node_distance_1","node_distance_2","node_distance_3","node_hwt901b_1","node_hwt901b_2","node_hwt901b_3","node_environment_1","node_environment_2","node_environment_3","node_temphum_1","node_temphum_2","node_temphum_3","node_water_1","node_water_2","node_water_3")
            foreach ($e in $all) { Invoke-PioFlash $pio $e "" $true }
            Write-Host "`n全部 18 个固件环境离线预编译成功！" -ForegroundColor Green
        }
        "2" {
            & $PSCommandPath -BatchNodes "240,17,16,1,4,6,7,8,9,11,12,13,14"
        }
        "3" {
            $custom = Read-Host "输入逗号分隔的节点编号（如 240,17,16,6,7,8,11,12,14）"
            if ($custom) { & $PSCommandPath -BatchNodes $custom }
        }
        "4" { List-SerialPorts }
        "5" {
            List-SerialPorts
            $com = Read-Host "输入监听节点 COM 口（如 COM8）"
            if ($com) { Verify-SnifferSerial $com }
        }
        "0" { break }
    }
}
