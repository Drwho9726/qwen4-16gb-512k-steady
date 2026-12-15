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

echo ========================================================
echo   下载 Qwen4-35B-A3B-Uncensored-HC-IQ3_S.gguf (21.77 GiB)
echo   + 视觉投影器 mmproj-F16.gguf (0.84 GiB)
echo   支持 24 线程断点续传（默认跟随系统代理；镜像直连请加 --proxy none --mirror）
echo ========================================================
"%PY_EXE%" "%~dp0download_model.py" --workers 24 --with-mmproj --proxy system %*
echo.
if errorlevel 1 (
    echo [提示] 若需手动指定本地代理（例如 7890）或改用国内镜像，可运行：
    echo        %~nx0 --proxy http://127.0.0.1:7890
    echo        %~nx0 --proxy none --mirror
    echo [提示] 如果网络波动，再次运行本脚本即可从断点继续（不会重下已完成分片）。
)
pause
endlocal
