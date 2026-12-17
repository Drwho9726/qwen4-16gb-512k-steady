@echo off
chcp 65001 >nul
setlocal EnableExtensions

set "ROOT=%~dp0"
set "NO_PAUSE=0"
if /i "%~1"=="--no-pause" set "NO_PAUSE=1"

echo ====================================================================
echo   Qwen4-35B-A3B 本地大模型服务 - 一键安全关闭
echo ====================================================================
echo [1/2] 正在查找并停止本项目的 PolyStrata / 备用 llama.cpp 进程（不会误杀其他程序）...

powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$root = '%ROOT%'.TrimEnd('\').ToLower(); " ^
  "$pids = New-Object System.Collections.Generic.HashSet[int]; " ^
  "foreach ($pt in @(8090, 8091)) { " ^
  "  Get-NetTCPConnection -LocalPort $pt -State Listen -ErrorAction SilentlyContinue | ForEach-Object { " ^
  "    $p = Get-Process -Id $_.OwningProcess -ErrorAction SilentlyContinue; " ^
  "    if ($p -and $p.ProcessName -match '^(python|pythonw|llama-server|strata-poly)$') { [void]$pids.Add($p.Id) } " ^
  "  } " ^
  "}; " ^
  "Get-CimInstance Win32_Process -ErrorAction SilentlyContinue | ForEach-Object { " ^
  "  $cmd = [string]$_.CommandLine; $exe = [string]$_.ExecutablePath; " ^
  "  if ($_.Name -match '^(python|pythonw)\.exe$' -and ($cmd -match 'launch_polystrata\.py|serve\.server|smart_launch\.py|cache_proxy\.py')) { [void]$pids.Add([int]$_.ProcessId) } " ^
  "  if ($_.Name -match '^(strata-poly|strata-vision|llama-server)\.exe$' -and ($exe.ToLower().StartsWith($root) -or $cmd -match '--port\s+809[01]')) { [void]$pids.Add([int]$_.ProcessId) } " ^
  "}; " ^
  "if ($pids.Count -eq 0) { Write-Host '      当前未发现运行中的本地大模型服务。' -ForegroundColor Yellow } else { " ^
  "  foreach ($id in $pids) { " ^
  "    $proc = Get-Process -Id $id -ErrorAction SilentlyContinue; " ^
  "    $pname = if ($proc) { $proc.ProcessName } else { 'process' }; " ^
  "    Write-Host ('      正在停止 {0} (PID {1})...' -f $pname, $id); " ^
  "    Stop-Process -Id $id -Force -ErrorAction SilentlyContinue " ^
  "  } " ^
  "}"

echo [2/2] 正在确认端口 8090/8091 与显存释放...
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "for ($i = 0; $i -lt 10; $i++) { " ^
  "  $busy = Get-NetTCPConnection -LocalPort 8090,8091 -State Listen -ErrorAction SilentlyContinue; " ^
  "  if (-not $busy) { break }; Start-Sleep -Milliseconds 500 " ^
  "}; " ^
  "$still = Get-NetTCPConnection -LocalPort 8090,8091 -State Listen -ErrorAction SilentlyContinue; " ^
  "if ($still) { Write-Host '[警告] 端口 8090 或 8091 仍被其他程序占用！' -ForegroundColor Red; exit 1 } " ^
  "else { Write-Host '      端口 8090 / 8091 已全部释放。' -ForegroundColor Green }"
if errorlevel 1 (
    if "%NO_PAUSE%"=="0" pause
    exit /b 1
)

echo.
echo   当前显卡剩余显存状态:
nvidia-smi --query-gpu=name,memory.used,memory.free,memory.total --format=csv,noheader 2>nul
echo ====================================================================
echo   [OK] 本地大模型服务已安全关闭，显存与内存已释放！
echo        如需再次使用，双击根目录【一键启动服务.bat】即可。
echo ====================================================================
if "%NO_PAUSE%"=="0" pause
exit /b 0
