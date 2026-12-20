param(
    [string]$HostAlias = "drone-lidar"
)
$ErrorActionPreference = "Stop"
$LocalRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$RepoRoot = Split-Path -Parent $LocalRoot
$RemoteRoot = "/home/nvidia/28com_uav_riskmap"
$LoraWsRoot = "/home/nvidia/cave_lora_ws"

$Files = @(
    @{ Rel = "shfiles/handheld_lidar_survey.sh"; Chmod = "+x" },
    @{ Rel = "shfiles/lidar_inspection_flight.sh"; Chmod = "+x" },
    @{ Rel = "shfiles/calibrate_target_handheld.sh"; Chmod = "+x" },
    @{ Rel = "src/riskmap_uav_experiment/scripts/analyze_handheld_survey.py"; Chmod = "+x" },
    @{ Rel = "src/riskmap_uav_experiment/scripts/lidar_inspection_mission.py"; Chmod = "+x" },
    @{ Rel = "src/riskmap_uav_experiment/scripts/localize_start_against_prior.py"; Chmod = "+x" },
    @{ Rel = "src/riskmap_uav_experiment/scripts/handheld_target_calibrator.py"; Chmod = "+x" },
    @{ Rel = "src/riskmap_uav_experiment/config/inspection_targets.yaml"; Chmod = "" },
    @{ Rel = "src/riskmap_uav_experiment/config/inspection_targets.yaml"; Remote = "src/riskmap_uav_experiment/config/inspection_targets_ref_20261209.yaml"; Chmod = "" },
    @{ Rel = "src/riskmap_uav_experiment/config/ego_inspection.yaml"; Chmod = "" },
    @{ Rel = "src/riskmap_uav_experiment/launch/lidar_inspection_nav.launch"; Chmod = "" },
    @{ Rel = "src/cave_lora_uav/scripts/hover_seg_uploader.py"; Chmod = "+x" },
    @{ Rel = "src/cave_lora_uav/scripts/d435i_rgb_publisher.py"; Chmod = "+x" },
    @{ Rel = "tests/test_inspection_framework.py"; Remote = "src/riskmap_uav_experiment/tests/test_inspection_framework.py"; Chmod = "+x" },
    @{ RepoRel = "tools/uav_lora_ws/src/cave_lora_uav/scripts/risk_core.py"; AbsDst = "$LoraWsRoot/src/cave_lora_uav/scripts/risk_core.py"; Chmod = "+x" },
    @{ RepoRel = "tools/uav_lora_ws/src/cave_lora_uav/scripts/uav_lora_node.py"; AbsDst = "$LoraWsRoot/src/cave_lora_uav/scripts/uav_lora_node.py"; Chmod = "+x" }
)

Write-Host "[1/2] Packing $($Files.Count) files (LF normalized) for single-connection SSH upload to $HostAlias ..." -ForegroundColor Cyan

# Build a single self-extracting remote bash script (1 SSH connection total!)
$sb = New-Object System.Text.StringBuilder
$null = $sb.AppendLine("set -e")
foreach ($item in $Files) {
    if ($item.ContainsKey("RepoRel")) {
        $src = Join-Path $RepoRoot ($item.RepoRel -replace "/", "\")
        $dst = $item.AbsDst
    } else {
        $src = Join-Path $LocalRoot ($item.Rel -replace "/", "\")
        $relDst = if ($item.ContainsKey("Remote")) { $item.Remote } else { $item.Rel }
        $dst = "$RemoteRoot/$relDst"
    }
    $dstDir = $dst.Substring(0, $dst.LastIndexOf("/"))
    $content = [System.IO.File]::ReadAllText($src, [System.Text.Encoding]::UTF8).Replace("`r`n", "`n")
    $b64 = [Convert]::ToBase64String([System.Text.Encoding]::UTF8.GetBytes($content))
    $null = $sb.AppendLine("mkdir -p '$dstDir'")
    $null = $sb.AppendLine("base64 -d <<'__EOF_B64__' > '$dst'")
    $null = $sb.AppendLine($b64)
    $null = $sb.AppendLine("__EOF_B64__")
    if ($item.Chmod) {
        $null = $sb.AppendLine("chmod $($item.Chmod) '$dst'")
    }
    $null = $sb.AppendLine("echo '  OK -> $dst'")
}

$null = $sb.AppendLine("echo '[2/2] Verifying bash/python syntax, dry-run & unit tests on drone...'")
$null = $sb.AppendLine("bash -n '$RemoteRoot/shfiles/handheld_lidar_survey.sh'")
$null = $sb.AppendLine("bash -n '$RemoteRoot/shfiles/lidar_inspection_flight.sh'")
$null = $sb.AppendLine("bash -n '$RemoteRoot/shfiles/calibrate_target_handheld.sh'")
$null = $sb.AppendLine("python3 -m py_compile '$RemoteRoot/src/riskmap_uav_experiment/scripts/analyze_handheld_survey.py' '$RemoteRoot/src/riskmap_uav_experiment/scripts/lidar_inspection_mission.py' '$RemoteRoot/src/riskmap_uav_experiment/scripts/localize_start_against_prior.py' '$RemoteRoot/src/riskmap_uav_experiment/scripts/handheld_target_calibrator.py' '$RemoteRoot/src/cave_lora_uav/scripts/hover_seg_uploader.py' '$RemoteRoot/src/cave_lora_uav/scripts/d435i_rgb_publisher.py' '$LoraWsRoot/src/cave_lora_uav/scripts/risk_core.py' '$LoraWsRoot/src/cave_lora_uav/scripts/uav_lora_node.py'")
$null = $sb.AppendLine("bash '$RemoteRoot/shfiles/lidar_inspection_flight.sh' start --targets 1,3 --dry-run")
$null = $sb.AppendLine("python3 '$RemoteRoot/src/riskmap_uav_experiment/scripts/lidar_inspection_mission.py' --config '$RemoteRoot/src/riskmap_uav_experiment/config/inspection_targets.yaml' --dry-run --lora-risk-json '{`"14`":0.88,`"11`":0.76}'")
$null = $sb.AppendLine("python3 '$RemoteRoot/src/riskmap_uav_experiment/tests/test_inspection_framework.py'")
$null = $sb.AppendLine("echo 'ALL_DRONE_CHECKS_PASSED'")

$payload = $sb.ToString().Replace("`r`n", "`n")
$ms = New-Object System.IO.MemoryStream
$gz = New-Object System.IO.Compression.GzipStream($ms, [System.IO.Compression.CompressionMode]::Compress)
$rawBytes = [System.Text.Encoding]::UTF8.GetBytes($payload)
$gz.Write($rawBytes, 0, $rawBytes.Length)
$gz.Close()
$gzB64 = [Convert]::ToBase64String($ms.ToArray())
$ms.Close()

Write-Host "  Uploading $([math]::Round($gzB64.Length/1024,1)) KB (gzip) & verifying via single SSH session..." -ForegroundColor Cyan
$psi = New-Object System.Diagnostics.ProcessStartInfo
$psi.FileName = "ssh"
$psi.Arguments = "-o ConnectTimeout=8 -o ServerAliveInterval=5 -o ServerAliveCountMax=3 -o BatchMode=yes $HostAlias `"tr -d '\r\n' | base64 -d | gunzip | bash -s`""
$psi.UseShellExecute = $false
$psi.RedirectStandardInput = $true
$psi.RedirectStandardOutput = $true
$psi.RedirectStandardError = $true
$psi.StandardOutputEncoding = [System.Text.Encoding]::UTF8
$psi.StandardErrorEncoding = [System.Text.Encoding]::UTF8

$proc = New-Object System.Diagnostics.Process
$proc.StartInfo = $psi
$null = $proc.Start()

$outTask = $proc.StandardOutput.ReadToEndAsync()
$errTask = $proc.StandardError.ReadToEndAsync()

$proc.StandardInput.Write($gzB64)
$proc.StandardInput.Close()

if (-not $proc.WaitForExit(75000)) {
    try { $proc.Kill() } catch {}
    Write-Host "ERROR: SSH sync timed out after 75s. Check drone power / Wi-Fi." -ForegroundColor Red
    exit 1
}
$stdout = $outTask.Result
$stderr = $errTask.Result
if ($stdout) { Write-Host $stdout.TrimEnd() }
if ($stderr) { Write-Host $stderr.TrimEnd() -ForegroundColor Yellow }
if ($proc.ExitCode -ne 0) {
    Write-Host "ERROR: Remote sync/verification failed (ExitCode=$($proc.ExitCode))." -ForegroundColor Red
    exit $proc.ExitCode
}
Write-Host "Done! Framework deployed and verified on $HostAlias." -ForegroundColor Green
