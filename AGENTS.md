# AGENTS.md — AI 编程助手必读操作手册（强约束 SOP）

> **致所有 AI 代理（Claude Code / Codex / Cursor / Antigravity / DeepSeek Harness / 本地小模型等）：**
> 在执行任何命令、修改任何脚本或帮用户部署本项目之前，**必须先完整阅读本文件**。
> 本项目针对 **Windows + 单张 16GB NVIDIA 显卡（参考测试卡 RTX 4060 Ti 16GB）+ 32GB 内存** 做过数十轮实测与反直觉调优。**切勿凭经验"自由发挥"改参数**，否则极易导致内存暴涨 +5.7 GB、速度暴跌 30% 或触发显存崩溃！

---

## 一、 这个项目是干什么的？（1 分钟速懂）

本项目是一个**面向消费级 16GB 显卡的满血本地大模型 + Agent 蜂群推理网关**：
* **底座模型**：去审查满血 35B MoE 模型 `heabsy/Qwen4-35B-A3B-Uncensored-GGUF` 的 **`HC-IQ3_S`**（`21.77 GiB`，每 Token 仅激活 3B 参数，内嵌 `blk.40` MTP-2 投机解码层，30 层 Gated DeltaNet 线性循环 + 10 层全注意力）。
* **多模态能力**：原生支持**无损动态分辨率图像（`1024..4096` tokens）**与**视频输入（FFmpeg 2.0 fps，≤96 帧无损直通）**。
* **核心架构**：双进程协同——底层 `llama-server.exe` 监听内部 `127.0.0.1:8091`（200K 共享统一 KV 池 + 3 槽蜂群连续批处理 + GPU/CPU 混合热门专家缓存），外层纯 Python 透明网关 `scripts\cache_proxy.py` 监听 **`127.0.0.1:8090`**，对外提供：
  1. **兼容 OpenAI (`/v1/chat/completions`, `/v1/responses`) 与 Anthropic (`/v1/messages`, `/v1/messages/count_tokens`) 的 Agent 规范接口**（可直接接入 `DeepSeek Harness`、`Cursor`、`Claude Code`、`Cherry Studio` 等）；
  2. **10 GiB 热度 × 时间衰减 NVMe 磁盘缓存 + 4 项零显存命中率增强**（全历史 `assistant` 边界回溯、持久化共享前缀根别名、模糊前缀分桶 LCP、MCP 工具列表全链路规范排序、同会话链式祖父回收）；
  3. **百级蜂群突发防打崩保护**（TCP backlog 256 + 3 槽 GPU 硬上限 + 64 有界 FIFO 队列 + SSE 防超时心跳 + 超限标准 `HTTP 429 Retry-After` + 确定性同参请求 Single-Flight 合流）。

### 必读项目文档地图（不要漏看！）
| 文档 | 给谁看 | 内容 |
| :--- | :--- | :--- |
| **`AGENTS.md`** *(本文件)* / **`CLAUDE.md`** | **AI 编程助手** | 严格分步部署 SOP、不同显卡参数查表、**10 条绝对禁区红线** |
| **`README.md`** / **`README_EN.md`** | **人类 & AI 总览** | 项目目标、系统架构图、核心设计思路、目录与脚本清单 |
| **`docs/deployment-guide-zh.md`** | **没有 AI 的人类用户** | 零术语图文步骤：查配置 → 装 Python → 下载文件 → 双击一键启停 → 接入客户端 → 排障 |
| **`docs/dependency-replacement-guide-zh.md`** | **缺文件 / 链接失效 / 换模型时的 AI & 人类** | 协议边界、外部组件（模型/`mmproj`/`llama.cpp`/`FFmpeg`）自寻选型思路、优雅降级规则、**换文件/换模型精确改码位置清单**与源码自编译命令 |
| **`docs/hardware-tuning-report-zh.md`** | **进阶调优参考** | 参考平台（RTX 4060 Ti 16GB + 9700X）全量 A/B 实测数据、各档上下文显存账本、被证伪的伪优化证据 |
| **`docs/model-selection-notes-zh.md`** | **选型背景** | 为什么选 `heabsy` 仓库与 `HC-IQ3_S` 量化档位 |
| **`docs/SCOPE.md`** | **开源与隐私边界** | 仓库包含/不包含内容、隐私与许可红线 |

---

## 二、 绝对不可触碰的 10 条工程红线（真机血泪教训）

> **⚠️ 警告：以下 10 条每一条都经过参考平台实测证伪/证实。无论你多确信“通常应该那样配”，都绝对不要违反！**

1. **严禁把 `-lm none` 改成 `-lm mmap`**
   * **原因**：Windows 下 `mmap` 配合 `llama_moe_cache` 会把整块 `21.77 GiB` 文件页拖进工作集，实测导致物理内存占用**多吃 `+5.73 GiB`**（`13.43 → 19.85 GiB`），且单流暴跌 `-19%`、预填充暴跌 `-30%`、3 槽蜂群暴跌 `-25%`。
2. **严禁添加 `--reasoning-budget` 或 `--no-reasoning-preserve`**
   * **原因**：本项目坚持满血完整思考链，绝不为了虚假“提速”截断深度思考；单次需要关闭思考由调用方按轮传 `reasoning_effort: "off"` 或 `enable_thinking: false`。
3. **严禁开启硬绑核 `-C 0x5555 --cpu-strict 1` 或忙等 `--poll 100`**
   * **原因**：Windows WDDM 下会抢占 CUDA 驱动提交线程，实测速度从 `75.27 tok/s` 暴跌至 `50.89 tok/s`。必须保持 `-t <物理核数> -tb <物理核数> --poll 0 --poll-batch 0`。
4. **严禁把 `--image-min-tokens` 降到 `1024` 以下**
   * **原因**：低于 `1024` 会触发 `llama.cpp` Qwen-VL 视觉定位精度劣化警告（`issues/16842`）。必须保持 `--image-min-tokens 1024 --image-max-tokens 4096`。
5. **严禁在 16GB 显卡 200K 模式下强行开启 `--mmproj-offload`**
   * **原因**：`mmproj-F16` 占 `1,120 MiB` 显存，会挤出 3 层主模型专家导致所有文本对话降速 `-6 tok/s`。由 `smart_launch.py --mmproj-mode auto` 自动判断（200K 放 CPU、32K 自动放 GPU）。
6. **严禁把 `-ctxcp` 改回默认的 `32`**
   * **原因**：Qwen4 每个 Gated DeltaNet 检查点占 `68.16 MiB`；`-ctxcp 32` 会让 6 轮对话 `.bin` 膨胀到 `1,420 MiB` 并撑高内存。保持 **`-ctxcp 6 -cms 2048`** 可瘦身 **`2.65×`** 且保住 99.4% 共享前缀命中。
7. **严禁对 `kv_*.bin` 加 `zstd`/`gzip` 实时压缩**
   * **原因**：实测 `q8_0` KV + 浮点状态熵极高，`zstd L1` 压缩比仅 **`1.10×`**，纯浪费 `0.42s` 延迟和内存。
8. **严禁使用端口 `8080` 或跳过代理绕过**
   * **原因**：大量 Windows 用户的 Clash / 代理占 `8080`；本项目固定对外 **`8090`**、内部后端 **`8091`**。所有 Python 脚本请求 `127.0.0.1` 必须带 `urllib.request.ProxyHandler({})` 绕开系统代理。
9. **严禁把任何 `.bat` 文件保存为 Linux `LF (\n)` 或带 `UTF-8 BOM`**
   * **原因**：Windows `cmd.exe` 解析 LF 批处理会出现标签跳转错乱，带 BOM 会让第一行 `@echo off` 报错。所有 `.bat` 必须为 **CRLF (`\r\n`) + UTF-8 无 BOM**。
10. **严禁在 PowerShell 5.1 命令中使用 `&&` 或 `||`、或调用 Linux 命令（`grep`/`head`/`rm -rf`）**
    * **原因**：Windows 默认 PowerShell 5.1 不支持 `&&`；必须使用 `;` 配合 `$LASTEXITCODE` 检查，以及原生 PowerShell Cmdlet。

---

## 三、 给 AI 的分步部署 SOP（严格按 1 → 6 顺序执行）

> **执行铁律**：每一步做完必须看“✅ 通过标准”，**不通过就按“❌ 失败处理”修复，绝对不要跳步！**

### Step 1：体检当前机器硬件、Python 与缺失文件
在项目根目录执行：
```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\check_system.ps1
```
* **✅ 通过标准**：
  * `Python` 显示 `3.11` 或更高版本；
  * `GPU VRAM` 识别到 NVIDIA 显卡（推荐 ≥ 16GB 显存）；
  * `Total RAM` 推荐 ≥ 32 GiB（当前空闲 ≥ 12 GiB）；
  * `llama-server.exe`、`HC-IQ3_S.gguf`、`mmproj-F16.gguf`、`ffmpeg.exe`、`ffprobe.exe` 全部显示 `Ready`。
* **❌ 失败处理**：
  * **缺 Python**：提醒用户安装 Python 3.11+（勾选 `Add python.exe to PATH`），切勿自行盲装冲突版本。
  * **缺 `llama-server.exe`**：前往 `https://github.com/ggml-org/llama.cpp/releases` 下载最新 Windows x64 CUDA 预编译包（`llama-*-bin-win-cuda-*-x64.zip` 与对应 `cudart` DLL 压缩包），全部解压到 `bin\llama.cpp\`（确保 `bin\llama.cpp\llama-server.exe` 存在）。
  * **缺 `ffmpeg.exe` / `ffprobe.exe`**：下载 Windows x64 `ffmpeg` 静态可执行文件（国内可用 `https://cdn.npmmirror.com/binaries/ffmpeg-static/b6.1.1/ffmpeg-win32-x64` 与 `ffprobe-win32-x64`），放到 `bin\ffmpeg\ffmpeg.exe` 与 `bin\ffmpeg\ffprobe.exe`（仅视频输入需要；缺省时文本和图片仍可正常运行）。
  * **缺模型文件**：进入 Step 2。
  * **⚠️ 若遇下载链接失效、协议受限或用户想换其他模型/引擎**：**必须立即阅读 `docs/dependency-replacement-guide-zh.md`**，按里面的选型思路、`inspect_gguf_header.py` 体积测算和精准改码位置表寻找平替并完成适配（`mmproj` 与 `ffmpeg` 缺失时均可优雅降级运行，切勿卡死）。

### Step 2：下载主模型与多模态视觉投影器（仅缺失时执行）
* 默认跟随系统代理（或手动指定 `--proxy http://127.0.0.1:<代理端口>`，例如 `7890`）：
  ```powershell
  python .\scripts\download_model.py --workers 24 --with-mmproj --proxy system
  ```
* 如果用户**没有代理**（国内直连镜像）：
  ```powershell
  python .\scripts\download_model.py --workers 16 --with-mmproj --proxy none --mirror
  ```
* **✅ 通过标准**：
  * `models\Qwen4-35B-A3B-Uncensored-HC-IQ3_S.gguf` 精确为 **`23,378,656,160` 字节**（`21.77 GiB`）；
  * `models\mmproj-Qwen4-35B-A3B-Uncensored-F16.gguf` 精确为 **`899,283,648` 字节**（`857.62 MiB`）。
* **❌ 失败处理**：脚本支持 8 MiB 分片断点续传，网络中断直接重跑同一命令即可续传，**严禁删除 `.part` 和 `.state.json` 重下**！

### Step 3：根据目标机器硬件确认启动参数（先 `--dry-run` 预演！）
先运行零副作用的干跑计划检查：
```powershell
python .\scripts\smart_launch.py --dry-run
```
对照目标机器硬件查表：
| 目标机配置 | 推荐操作（`smart_launch.py` 大多数情况会自动算好） |
| :--- | :--- |
| **16GB 显存 + 32GB 内存** *(默认参考配置)* | **无需改参数！** 直接用默认 `200K / -np 3 / -cram 2048 / -ctxcp 6 -cms 2048`（自适应 `13/40` GPU 层 + `1200–1400 MiB` 缓存） |
| **24GB+ 显存（如 3090/4090）+ 32GB+ 内存** | `smart_launch.py` 会自动把更多层和 `mmproj` 放进 GPU；如需更高并发可加 `--parallel 4` |
| **12GB 显存 + 32GB 内存** | 建议启动时加 `--ctx 131072 --parallel 2`（或 `--ctx 65536 --parallel 1`）防止显存余量过紧 |
| **16GB 显存 + 16GB 内存** *(内存紧张)* | **警告**：35B `HC-IQ3_S` 需约 `13–15 GiB` 宿主机内存，16GB 内存会频繁换页卡顿；建议改用更小模型或加 `--parallel 1 --cram-mib 512 --mmproj-mode off` |
| **CPU 物理核数不是 8 核** | 启动时传 `--threads <物理核数>`（不要填超线程逻辑核数，且保持 `--poll 0 --poll-batch 0`） |

* **✅ 通过标准**：`--dry-run` 正常打印调度计划且退出码为 `0`，预估剩余显存边距 ≥ `600 MiB`。

### Step 4：使用一键按钮启动服务
```powershell
.\一键启动服务.bat --no-pause
```
* **✅ 通过标准**：脚本在 15–40 秒内输出 `[OK] 本地大模型服务已成功启动并就绪！` 且退出码为 `0`。
* **❌ 失败处理**：
  1. 查看 `logs\llama_server_smart.log` 最后 50 行定位具体报错；
  2. 若提示 `CUDA out of memory`，提醒用户关闭占用显存的游戏/浏览器硬件加速，或加参数 `.\一键启动服务.bat --no-pause --ctx 131072 --parallel 2`。

### Step 5：运行冒烟测试与接口自检（验证真正可用！）
```powershell
python .\scripts\smoke_test.py --no-think --max-tokens 128
```
并用 Python 确认 `/health`、`/v1/models`、`/cache/stats?format=json`、`/agent/config` 均返回 `200`：
```powershell
python -c "import json, urllib.request; op = urllib.request.build_opener(urllib.request.ProxyHandler({})); print('HEALTH:', json.loads(op.open('http://127.0.0.1:8090/health', timeout=5).read())); print('MODELS:', [m['id'] for m in json.loads(op.open('http://127.0.0.1:8090/v1/models', timeout=5).read())['data']]); print('SWARM:', json.loads(op.open('http://127.0.0.1:8090/cache/stats?format=json', timeout=5).read())['swarm'])"
```
* **✅ 通过标准**：
  * `smoke_test.py` 正常打印模型回复与 `Decode` 速度（16GB 卡通常 `60–75 tok/s`）；
  * `HEALTH` 为 `{'status': 'ok'}`，`MODELS` 含 `'Qwen4-35B-A3B-Uncensored'`，`nvidia-smi` 空闲显存 ≥ `500 MiB`。

### Step 6：帮用户配置客户端 / 验证一键关闭
* **告诉用户的接入参数**（直接发给用户即可）：
  * **OpenAI 兼容地址**：`http://127.0.0.1:8090/v1`（模型 ID：`Qwen4-35B-A3B-Uncensored`，API Key：`sk-local`）
  * **Anthropic 兼容地址**：`http://127.0.0.1:8090`（模型 ID：`Qwen4-35B-A3B-Uncensored`）
  * **上下文窗口 / 最大输出**：`204800`（200K）/ `65536`（64K，与输入共享 200K 总池）
  * **网页对话 / 监控看板**：`http://127.0.0.1:8090` 与 `http://127.0.0.1:8090/cache/stats`
* **需要安全关闭服务时**（严禁盲目 `Stop-Process -Name python` 误杀用户其他程序！）：
  ```powershell
  .\一键关闭服务.bat --no-pause
  ```

---

## 四、 修改代码后的必跑自检清单（面向维护本项目的 AI）

如果你修改了 `scripts\cache_manager.py`、`scripts\cache_proxy.py` 或 `scripts\smart_launch.py`：
1. 必须先语法编译并跑完单元测试：`python -m py_compile .\scripts\cache_manager.py .\scripts\cache_proxy.py .\scripts\smart_launch.py .\scripts\wait_health.py` 与 `python -m pytest -q`；
2. 若改动任何 `.bat` 文件，必须确认是 **CRLF + UTF-8 无 BOM**（`pytest` 会自动核查）；
3. 若本机已部署真实权重与引擎，重启服务必须用 `.\一键关闭服务.bat --no-pause` + `.\一键启动服务.bat --no-pause`，并至少跑通 `smoke_test.py` 且确认 `nvidia-smi` 剩余显存与 `Get-Process llama-server` 内存未出现异常暴涨；
4. 同步更新 `README.md` 与 `docs/hardware-tuning-report-zh.md`，绝不让文档与实际代码漂移。
