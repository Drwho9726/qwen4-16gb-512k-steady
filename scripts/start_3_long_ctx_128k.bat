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

echo [INFO] 启动方案 3：PolyStrata + dealignai Q4_K_M 128K 长文高速版 (无损 KV 块缓存 + SSD 直读 PLE, 端口 8090)
"%PY_EXE%" -u "%~dp0launch_polystrata.py" --ctx 131072 --kv q8_0 --kv-block-cache 4096 --vram-reserve-mib 1088 --disk-cache-gib 10.0 %*
if errorlevel 1 pause

endlocal
