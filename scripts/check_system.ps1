# Pre-flight hardware, Python, port, and multimodal/Agent component check before launching Qwen4-35B-A3B
$ErrorActionPreference = 'SilentlyContinue'
$Root = Split-Path -Parent $PSScriptRoot

Write-Host "=== 0. Workspace & Python Check ===" -ForegroundColor Cyan
Write-Host ("Project Root : {0}" -f $Root)
$pyExe = $null
$cmdPy = Get-Command python -ErrorAction SilentlyContinue
if ($cmdPy -and ($cmdPy.Source -notmatch 'WindowsApps\\python\.exe$')) {
    $pyExe = $cmdPy.Source
} elseif (Get-Command py -ErrorAction SilentlyContinue) {
    $resolved = & py -3 -c "import sys; print(sys.executable)" 2>$null
    if ($resolved -and (Test-Path $resolved)) { $pyExe = $resolved }
} elseif ($cmdPy) {
    $pyExe = $cmdPy.Source
}
if ($pyExe) {
    $pyVer = & $pyExe --version 2>&1
    Write-Host ("Python       : Ready ({0} -> {1})" -f $pyVer, $pyExe)
} else {
    Write-Warning "Python 3 not found! Install Python 3.11+ and check 'Add python.exe to PATH'."
}

Write-Host "`n=== 1. GPU VRAM Check ===" -ForegroundColor Cyan
if (Get-Command nvidia-smi -ErrorAction SilentlyContinue) {
    nvidia-smi --query-gpu=name,memory.total,memory.used,memory.free,driver_version --format=csv,noheader
} else {
    Write-Warning "nvidia-smi not found! Ensure an NVIDIA GPU and latest Game Ready / Studio Driver are installed."
}

Write-Host "`n=== 2. System RAM Check ===" -ForegroundColor Cyan
$os = Get-CimInstance Win32_OperatingSystem
$totalRam = [math]::Round($os.TotalVisibleMemorySize / 1MB, 2)
$freeRam = [math]::Round($os.FreePhysicalMemory / 1MB, 2)
Write-Host ("Total RAM: {0} GiB | Free RAM: {1} GiB" -f $totalRam, $freeRam)
if ($freeRam -lt 12) {
    Write-Warning "Free RAM is below 12 GiB! Close heavy browser tabs/apps to avoid Windows pagefile swapping."
}

Write-Host "`n=== 3. Model, Vision & Video Runtime Files ===" -ForegroundColor Cyan
$items = @(
    @("llama-server.exe", (Join-Path $Root "bin\llama.cpp\llama-server.exe")),
    @("ffmpeg.exe      ", (Join-Path $Root "bin\ffmpeg\ffmpeg.exe")),
    @("ffprobe.exe     ", (Join-Path $Root "bin\ffmpeg\ffprobe.exe")),
    @("HC-IQ3_S.gguf   ", (Join-Path $Root "models\Qwen4-35B-A3B-Uncensored-HC-IQ3_S.gguf")),
    @("mmproj-F16.gguf ", (Join-Path $Root "models\mmproj-Qwen4-35B-A3B-Uncensored-F16.gguf"))
)
foreach ($it in $items) {
    $label = $it[0]; $p = $it[1]
    if (Test-Path $p) {
        $sz = [math]::Round((Get-Item $p).Length / 1MB, 1)
        Write-Host ("{0}: Ready ({1} MiB)" -f $label, $sz)
    } else {
        Write-Host ("{0}: MISSING ({1})" -f $label, $p) -ForegroundColor Yellow
    }
}

Write-Host "`n=== 4. Port Status (8090 Gateway / 8091 Backend) ===" -ForegroundColor Cyan
foreach ($pt in @(8090, 8091)) {
    $conn = Get-NetTCPConnection -LocalPort $pt -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($conn) {
        $proc = Get-Process -Id $conn.OwningProcess -ErrorAction SilentlyContinue
        Write-Host ("Port {0}: IN USE by {1} (PID {2})" -f $pt, $proc.ProcessName, $conn.OwningProcess) -ForegroundColor Green
    } else {
        Write-Host ("Port {0}: Free" -f $pt)
    }
}
