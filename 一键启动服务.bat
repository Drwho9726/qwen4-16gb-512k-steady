@echo off
chcp 65001 >nul
setlocal EnableExtensions

set "ROOT=%~dp0"
set "NO_PAUSE=0"
set "EXTRA_ARGS="

:parse_args
if "%~1"=="" goto args_done
if /i "%~1"=="--no-pause" (
    set "NO_PAUSE=1"
    shift
    goto parse_args
)
set "EXTRA_ARGS=%EXTRA_ARGS% %1"
shift
goto parse_args

:args_done
echo ====================================================================
echo   Qwen4-35B-A3B Swift Heretic UD-Q4_K_XL - 一键启动 (PolyStrata / 512K / NVFP4 KV / 多模态)
echo ====================================================================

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
    echo [错误] 未检测到 Python 3！
    echo        请先访问 https://www.python.org/downloads/ 安装 Python 3.11+
    echo        安装时务必勾选底部 "Add python.exe to PATH"，然后重新双击本文件。
    if "%NO_PAUSE%"=="0" pause
    exit /b 1
)

echo [1/3] 正在检查服务状态与必要文件...
"%PY_EXE%" "%ROOT%scripts\wait_health.py" --check-only >nul 2>&1
if not errorlevel 1 (
    echo [提示] 本地大模型服务已经在运行中，无需重复启动！
    goto show_ready
)

if not exist "%ROOT%bin\polystrata\strata-poly.exe" (
    echo [错误] 缺少 PolyStrata 推理引擎: %ROOT%bin\polystrata\strata-poly.exe
    echo        请先阅读 docs\DOWNLOADS.md，从 PolyStrata Releases 下载 Windows x64 CUDA 13 预编译包与 terminal\ 目录并解压到 bin\polystrata\
    if "%NO_PAUSE%"=="0" pause
    exit /b 1
)

if not exist "%ROOT%models\swift\Swift-Qwen4-35B-A3B-Uncensored-Heretic-UD-Q4_K_XL-00001-of-00002.gguf" (
    echo [错误] 缺少主模型文件: %ROOT%models\swift\Swift-Qwen4-35B-A3B-Uncensored-Heretic-UD-Q4_K_XL-00001-of-00002.gguf
    echo        请参考 docs\DOWNLOADS.md，确认 OS-Software/Swift-Qwen4-35B-A3B-Uncensored-Heretic-GGUF UD-Q4_K_XL 双分片已放入 models\swift\。
    if "%NO_PAUSE%"=="0" pause
    exit /b 1
)

if not exist "%ROOT%logs" mkdir "%ROOT%logs"

echo [2/3] 正在后台启动 PolyStrata 全局专家槽引擎 (Swift UD-Q4_K_XL + 512K 全显存 NVFP4 KV + 无损 MTP 调优)...
set "PYTHONIOENCODING=utf-8"
start "Qwen4-35B-A3B Swift PolyStrata (端口 8090)" /min "%PY_EXE%" -u "%ROOT%scripts\launch_polystrata.py" %EXTRA_ARGS%

echo [3/3] 正在等待 Swift UD-Q4_K_XL 模型与热点专家加载到显卡（约 20~35 秒，请勿关闭）...
"%PY_EXE%" "%ROOT%scripts\wait_health.py" --timeout 180
if errorlevel 1 (
    if "%NO_PAUSE%"=="0" pause
    exit /b 1
)

:show_ready
echo.
echo ====================================================================
echo   [OK] 本地大模型服务已成功启动并就绪！
echo.
echo   网页对话 / 监控 : http://127.0.0.1:8090
echo   OpenAI 接口     : http://127.0.0.1:8090/v1
echo   Anthropic 接口  : http://127.0.0.1:8090/v1/messages
echo   模型 ID         : Qwen4-35B-A3B-Uncensored
echo   API Key         : sk-local (任意非空字符串)
echo ====================================================================
"%PY_EXE%" "%ROOT%scripts\wait_health.py" --summary-only 2>nul
nvidia-smi --query-gpu=name,memory.used,memory.free,memory.total --format=csv,noheader 2>nul
echo.
echo   提示：关闭本提示窗口不会停止服务；如需停止服务释放显存，
echo         请随时双击根目录下的【一键关闭服务.bat】。
echo ====================================================================
if "%NO_PAUSE%"=="0" pause
exit /b 0
