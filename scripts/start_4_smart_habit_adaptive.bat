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

echo [INFO] 启动方案 4：全机感知 + 3槽蜂群并行 + 瘦身检查点 + 无损多模态 + 10GB 缓存启动器 (默认 200K / 204,800, 端口 8090)
"%PY_EXE%" -u "%~dp0smart_launch.py" --cache-max-gib 10.0 --cache-ttl-hours 168 --cache-half-life-hours 24 %*
if errorlevel 1 pause

endlocal
