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
echo   Qwen4-35B-A3B 本地大模型服务 - 一键启动 (200K / 3槽蜂群 / 多模态)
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

if not exist "%ROOT%bin\llama.cpp\llama-server.exe" (
    echo [错误] 缺少推理引擎: %ROOT%bin\llama.cpp\llama-server.exe
    echo        请先阅读 docs\deployment-guide-zh.md 第 3 步，下载 llama.cpp Windows CUDA 压缩包并解压到 bin\llama.cpp\
    if "%NO_PAUSE%"=="0" pause
    exit /b 1
)

if not exist "%ROOT%models\Qwen4-35B-A3B-Uncensored-HC-IQ3_S.gguf" (
    echo [错误] 缺少主模型文件: %ROOT%models\Qwen4-35B-A3B-Uncensored-HC-IQ3_S.gguf
    echo        请先双击 scripts\download_hc_iq3_s.bat 自动断点下载模型（约 21.8 GB）。
    if "%NO_PAUSE%"=="0" pause
    exit /b 1
)

if not exist "%ROOT%logs" mkdir "%ROOT%logs"

echo [2/3] 正在后台启动全机自适应推理引擎与 10GB 缓存网关...
set "PYTHONIOENCODING=utf-8"
start "Qwen4-35B-A3B 本地大模型服务 (端口 8090)" /min "%PY_EXE%" -u "%ROOT%scripts\smart_launch.py" %EXTRA_ARGS%

echo [3/3] 正在等待模型加载到显卡（首次通常需要 15~30 秒，请勿关闭）...
"%PY_EXE%" "%ROOT%scripts\wait_health.py" --timeout 120
if errorlevel 1 (
    if "%NO_PAUSE%"=="0" pause
    exit /b 1
)

:show_ready
echo.
echo ====================================================================
echo   [OK] 本地大模型服务已成功启动并就绪！
echo.
echo   网页聊天界面 : http://127.0.0.1:8090
echo   缓存监控看板 : http://127.0.0.1:8090/cache/stats
echo   Agent 接口   : http://127.0.0.1:8090/v1
echo   模型 ID      : Qwen4-35B-A3B-Uncensored
echo   API Key      : sk-local (任意非空字符串)
echo ====================================================================
"%PY_EXE%" "%ROOT%scripts\wait_health.py" --summary-only 2>nul
nvidia-smi --query-gpu=name,memory.used,memory.free,memory.total --format=csv,noheader 2>nul
echo.
echo   提示：关闭本提示窗口不会停止服务；如需停止服务释放显存，
echo         请随时双击根目录下的【一键关闭服务.bat】。
echo ====================================================================
if "%NO_PAUSE%"=="0" pause
exit /b 0
