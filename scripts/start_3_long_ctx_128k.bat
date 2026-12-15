@echo off
chcp 65001 >nul
setlocal
set "PY_EXE="
for /f "delims=" %%P in ('where python 2^>nul') do (
    if not defined PY_EXE (
        "%%P" --version >nul 2>&1 && set "PY_EXE=%%P"
    )
)
if not defined PY_EXE (
    for /f "delims=" %%P in ('py -3 -c "import sys; print(sys.executable)" 2^>nul') do if not defined PY_EXE set "PY_EXE=%%P"
)
if not defined PY_EXE (
    echo [错误] 未检测到 Python 3！请先安装 Python 3.11+ 并勾选 Add python.exe to PATH。
    pause
    exit /b 1
)

echo [INFO] 启动方案 3：128K 3槽蜂群并行满血版 (-ncmoe 22, MoE Cache 1400 MiB + 10GB 磁盘命中缓存, 端口 8090)
"%PY_EXE%" -u "%~dp0smart_launch.py" --ctx 131072 --parallel 3 --ncmoe 22 --cache-mib 1400 --cache-max-gib 10.0 --cache-ttl-hours 168 --cache-half-life-hours 24 %*
if errorlevel 1 pause

endlocal
