param(
    [Parameter(Mandatory = $false)]
    [string]$HostAlias = "ugv",
    [string]$RemoteRoot = "/home/nvidia/ugv_inspection_stack",
    [string]$LoraWsRoot = "/home/nvidia/cave_lora_ws"
)
$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)

$Files = @(
    @{ Src = "ugv_inspection_stack/config/ugv_targets_template.json"; Dst = "$RemoteRoot/config/ugv_targets_template.json"; Chmod = "" },
    @{ Src = "ugv_inspection_stack/scripts/ugv_inspection_mission.py"; Dst = "$RemoteRoot/scripts/ugv_inspection_mission.py"; Chmod = "+x" },
    @{ Src = "ugv_inspection_stack/shfiles/start_ugv_joint_inspection.sh"; Dst = "$RemoteRoot/shfiles/start_ugv_joint_inspection.sh"; Chmod = "+x" },
    @{ Src = "uav_flight_stack/src/cave_lora_uav/scripts/hover_seg_uploader.py"; Dst = "$RemoteRoot/scripts/hover_seg_uploader.py"; Chmod = "+x" },
    @{ Src = "tools/uav_lora_ws/src/cave_lora_uav/scripts/risk_core.py"; Dst = "$LoraWsRoot/src/cave_lora_uav/scripts/risk_core.py"; Chmod = "+x" },
    @{ Src = "tools/uav_lora_ws/src/cave_lora_uav/scripts/uav_lora_node.py"; Dst = "$LoraWsRoot/src/cave_lora_uav/scripts/uav_lora_node.py"; Chmod = "+x" },
    @{ Src = "tools/uav_lora_ws/src/cave_lora_uav/config/risk_config.json"; Dst = "$LoraWsRoot/src/cave_lora_uav/config/risk_config.json"; Chmod = "" },
    @{ Src = "tools/uav_lora_ws/src/cave_lora_uav/config/point_map.json"; Dst = "$LoraWsRoot/src/cave_lora_uav/config/point_map.json"; Chmod = "" },
    @{ Src = "tools/uav_lora_ws/drone_deploy/99-heltec-e290-lora.rules"; Dst = "$LoraWsRoot/99-heltec-e290-lora.rules"; Chmod = "" }
)

Write-Host "[1/2] Packing $($Files.Count) UGV files (LF normalized) for single-connection SSH upload to $HostAlias ..." -ForegroundColor Cyan
$sb = New-Object System.Text.StringBuilder
$null = $sb.AppendLine("set -e")
foreach ($item in $Files) {
    $srcPath = Join-Path $RepoRoot ($item.Src -replace "/", "\")
    $dst = $item.Dst
    $dstDir = $dst.Substring(0, $dst.LastIndexOf("/"))
    $content = [System.IO.File]::ReadAllText($srcPath, [System.Text.Encoding]::UTF8).Replace("`r`n", "`n")
    $b64 = [Convert]::ToBase64String([System.Text.Encoding]::UTF8.GetBytes($content))
    $null = $sb.AppendLine("mkdir -p '$dstDir'")
    $null = $sb.AppendLine("base64 -d <<'__EOF_B64__' > '$dst'")
    $null = $sb.AppendLine($b64)
    $null = $sb.AppendLine("__EOF_B64__")
    if ($item.Chmod) { $null = $sb.AppendLine("chmod $($item.Chmod) '$dst'") }
    $null = $sb.AppendLine("echo '  OK -> $dst'")
}
$null = $sb.AppendLine("echo '[2/2] Verifying Python/Bash syntax & UGV dry-run...'")
$null = $sb.AppendLine("bash -n '$RemoteRoot/shfiles/start_ugv_joint_inspection.sh'")
$null = $sb.AppendLine("python3 -m py_compile '$RemoteRoot/scripts/ugv_inspection_mission.py' '$RemoteRoot/scripts/hover_seg_uploader.py' '$LoraWsRoot/src/cave_lora_uav/scripts/risk_core.py' '$LoraWsRoot/src/cave_lora_uav/scripts/uav_lora_node.py'")
$null = $sb.AppendLine("python3 '$RemoteRoot/scripts/ugv_inspection_mission.py' --dry-run --lora-risk-json '{`"6`":0.85,`"8`":0.78}'")
$null = $sb.AppendLine("echo 'ALL_UGV_CHECKS_PASSED'")

$payload = $sb.ToString().Replace("`r`n", "`n")
$ms = New-Object System.IO.MemoryStream
$gz = New-Object System.IO.Compression.GzipStream($ms, [System.IO.Compression.CompressionMode]::Compress)
$rawBytes = [System.Text.Encoding]::UTF8.GetBytes($payload)
$gz.Write($rawBytes, 0, $rawBytes.Length)
$gz.Close()
$gzB64 = [Convert]::ToBase64String($ms.ToArray())
$ms.Close()

Write-Host "  Uploading $([math]::Round($gzB64.Length/1024,1)) KB (gzip) via single SSH session to $HostAlias ..." -ForegroundColor Cyan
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
    Write-Host "ERROR: SSH sync to UGV timed out after 75s." -ForegroundColor Red
    exit 1
}
$stdout = $outTask.Result
$stderr = $errTask.Result
if ($stdout) { Write-Host $stdout.TrimEnd() }
if ($stderr) { Write-Host $stderr.TrimEnd() -ForegroundColor Yellow }
if ($proc.ExitCode -ne 0) {
    Write-Host "ERROR: UGV sync failed (ExitCode=$($proc.ExitCode))." -ForegroundColor Red
    exit $proc.ExitCode
}
Write-Host "Done! UGV stack deployed and verified on $HostAlias." -ForegroundColor Green
