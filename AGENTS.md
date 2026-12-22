# AGENTS.md — AI 编程助手必读操作手册（强约束 SOP）

> **致所有 AI 代理（Claude Code / Codex / Cursor / Antigravity / DeepSeek Harness / 本地小模型等）：**
> 在执行任何命令、修改任何脚本或帮用户部署本项目之前，**必须先完整阅读本文件**。
> 本项目针对 **Windows + 单张 16GB NVIDIA 显卡（参考测试卡 RTX 4060 Ti 16GB）+ 32GB 内存** 做过数十轮实测与反直觉调优。**切勿凭经验"自由发挥"改参数**，否则极易导致内存暴涨 +5.7 GB、速度暴跌 30% 或触发显存崩溃！

---

## 一、 这个项目是干什么的？（1 分钟速懂）

本项目是一个**面向消费级 16GB 显卡的 Qwen4-35B-A3B 满血 Q4_K_M · 512K 全段稳速不掉速本地推理与调优基建**：
* **底座模型（Gen 3.6 现役主力）**：去审查满血 35B MoE 模型 **`dealignai/Qwen4-35B-A3B-UNCENSORED-GGUF`** 的 **`Q4_K_M`**（`34.88 GiB`，中文 10 模型 Q4 总榜 #1 `73.62`、HarmBench-240 `0` 硬/`0` 软拒答、KL 仅 `0.0349`，免 LoRA）+ 12-07 独立 **`dealignai-mtp-Qwen4-35B-A3B-Q4_K_M.gguf`**（`1.21 GiB`，已无损去除末尾冗余维度 `1`）+ 无损 **`mmproj-Qwen4-35B-A3B-BF16.gguf`**（`0.84 GiB`）。
* **核心架构**：主力由官方正式版 **`PolyStrata v0.2.20-poly.16`**（`bin\polystrata\strata-poly.exe` + `strata-vision.exe` + `terminal\serve\server.py`）直接监听 **`127.0.0.1:8090`**，由 [scripts/launch_polystrata.py](scripts/launch_polystrata.py) 启动：
  1. **全局单专家槽池 + 512K 全显存 NVFP4 KV（融合 QSA v3 核）+ 异步预取直读 PLE + 全 248K 无损草稿粗筛**：在 16GB 显卡上以 `--ctx 524288 --kv nvfp4 --kv-block-cache 0 --vram-pool --vram-reserve-mib 832 --ple-direct --draft-screen --draft-cache-boost 4 --park-checkpoints 2` + `STRATA_QWEN4_PLE_AHEAD=1` + `STRATA_PLE_CACHE_ROWS=4194304`（**务必保持 `cwd=ROOT` + 纯 ASCII 相对路径，防 Windows `DirectFile` 非 ASCII 路径 `error 3`**）把 `6,373/10,496`（60.7%）全模型 Q4 专家装入显存，参考平台 512K 实测短中代码 **`99.4–118.8 tok/s`**、中文思考 **`129.2 tok/s`**、488K 满载预填充 **`1,759 pp/s`** & 追问稳态 **`76.5–97.6 tok/s`**（跨 488K 15 项严苛智力满分）、空载内存仅 **`9.77–10.27 GiB`**（`0` 次内存压力）、余显存 **`782–910 MiB`**；
  2. **原生 OpenAI (`/v1/chat/completions`, `/v1/responses`) + Anthropic (`/v1/messages`) + Web 监控 + 弹性 GPU 1080p 视觉**（`--vision elastic-gpu`，平时 0 显存，发图借 `1,472 MiB`，热图 `2.95s` 快 `8.1×`，闲置 `120s` 自动归还）+ **原生思考防循环/闭合重试保护**（`reasoning_loop_recovery: "wrap"` + `reasoning_close_retry` + `degenerate_loop_guard`，默认 `--reasoning-budget 0` 不全局截断）+ **Radix 前缀复用 + `--park-checkpoints 2`（省 `45.3%` 停放内存）+ 官方 `poly.16` `POLYSES1` `--shared-prefix-dir` 磁盘持久化 + 10 GiB NVMe 异步磁盘会话缓存**；
  3. 原 `llama.cpp` + `cache_proxy.py` + `FFmpeg` 完整保留作可选备用/回溯，全部三代模型演进、避坑名单与回溯步骤见 **[docs/model-evolution-archive-zh.md](docs/model-evolution-archive-zh.md)**。

### 必读项目文档地图（不要漏看！）
| 文档 | 给谁看 | 内容 |
| :--- | :--- | :--- |
| **`AGENTS.md`** *(本文件)* / **`CLAUDE.md`** | **AI 编程助手** | 严格分步部署 SOP、不同显卡参数查表、**13 条绝对禁区红线** |
| **`README.md`** / **`README_EN.md`** | **人类 & AI 总览** | 项目目标、系统架构图、核心设计思路、目录与脚本清单 |
| **`docs/DOWNLOADS.md`** | **所有初次部署者** | **全部外部大文件官方与国内镜像直链、字节数、SHA256 与校验命令** |
| **`docs/deployment-guide-zh.md`** | **没有 AI 的人类用户** | 零术语图文步骤：查配置 → 装 Python → 下载文件 → 双击一键启停 → 接入客户端 → 排障 |
| **`docs/dependency-replacement-guide-zh.md`** | **缺文件 / 链接失效 / 换模型时的 AI & 人类** | 协议边界、外部组件（模型/`mmproj`/`PolyStrata`/`llama.cpp`/`FFmpeg`）自寻选型思路、优雅降级规则、**换文件/换模型精确改码位置清单**与源码自编译命令 |
| **`docs/model-evolution-archive-zh.md`** | **人类 & AI 回溯必看** | 三代模型/引擎实测对照、中文拒答避坑名单（`heabsy`/`AtomicChat`/`DFlash2`）、SHA256 清单与一键回溯手册 |
| **`docs/hardware-tuning-report-zh.md`** | **进阶调优参考** | 参考平台全量 A/B 实测数据、Gen 3.3 512K NVFP4 与 1M 压测、各档上下文显存账本、被证伪的伪优化证据 |
| **`docs/amd-rx9000-tuning-guide-zh.md`** | **AMD RX 9000 系用户 & AI** | RDNA 4 (`gfx1200/gfx1201`) ROCm/HIP 架构差异、HIP `opt-in` 门铃/融合核清单、`q4_0/q8_0` KV 替代路线与受控 A/B 调试 SOP |
| **`docs/nvidia-rtx50-tuning-guide-zh.md`** | **NVIDIA RTX 50 系用户 & AI** | Blackwell (`sm_120`) GDDR7/PCIe 5.0/原生 FP4 分档 Roofline、`LM_HEAD_SM120` / `DMTP` / 5090 32GB 全图模式与已证伪坑避雷 |
| **`docs/model-selection-notes-zh.md`** | **早期调研归档** | 2026-12-14 初期调研记录（已由 `docs/model-evolution-archive-zh.md` 替代） |
| **`docs/SCOPE.md`** | **开源与隐私边界** | 仓库包含/不包含内容、隐私与许可红线 |

---

## 二、 绝对不可触碰的 13 条工程红线（实测血泪教训）

> **⚠️ 警告：以下 13 条每一条都经过参考平台实测证伪/证实。无论你多确信“通常应该那样配”，都绝对不要违反！**

1. **严禁把 `-lm none` 改成 `-lm mmap`**
   * **原因**：Windows 下 `mmap` 配合 `llama_moe_cache` 会把整块模型文件页拖进工作集，实测导致物理内存占用**多吃 `+5.73 GiB`**（`13.43 → 19.85 GiB`），且单流暴跌 `-19%`、预填充暴跌 `-30%`、3 槽蜂群暴跌 `-25%`。
2. **严禁默认设置非零 `--reasoning-budget` 或 `--no-reasoning-preserve` 截断正常思考链**
   * **原因**：本项目坚持默认满血完整思考链（`launch_polystrata.py` 默认 `--reasoning-budget 0` 无全局截断，仅在异常死循环时由 `reasoning_loop_recovery: "wrap"` + `reasoning_close_retry` + `degenerate_loop_guard` 兜底收敛）；单次关闭或限制思考由调用方按轮传 `reasoning_effort: "off"` / `enable_thinking: false` 或显式传参。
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
   * **原因**：大量 Windows 用户的 Clash / 代理占 `8080`；本项目固定对外 **`8090`**（备用 `llama.cpp` 内部后端 **`8091`**）。所有 Python 脚本请求 `127.0.0.1` 必须带 `urllib.request.ProxyHandler({})` 绕开系统代理。
9. **严禁把任何 `.bat` 文件保存为 Linux `LF (\n)` 或带 `UTF-8 BOM`**
   * **原因**：Windows `cmd.exe` 解析 LF 批处理会出现标签跳转错乱，带 BOM 会让第一行 `@echo off` 报错。所有 `.bat` 必须为 **CRLF (`\r\n`) + UTF-8 无 BOM**。
10. **严禁在 PowerShell 5.1 命令中使用 `&&` 或 `||`、或调用 Linux 命令（`grep`/`head`/`rm -rf`）**
    * **原因**：Windows 默认 PowerShell 5.1 不支持 `&&`；必须使用 `;` 配合 `$LASTEXITCODE` 检查，以及原生 PowerShell Cmdlet。
11. **严禁向 `strata-poly.exe --ple-direct` 传入含中文或非 ASCII 字符的绝对路径（如 `<盘符>:\<中文目录>\...`）**
    * **原因**：`strata-poly.exe` 的 Windows `DirectFile` 直读器底层走 ANSI `CreateFileA`，遇到 UTF-8 非 ASCII 路径会报 `error 3` 并静默退回 `mmap`，将 14.31 GiB PLE 表拖入内存引发 `host RAM pressure` 抖动。必须由 [scripts/launch_polystrata.py](scripts/launch_polystrata.py) 以 `cwd=ROOT` 传纯 ASCII 相对路径（如 `models/dealignai-Qwen4-35B-A3B-Q4_K_M.gguf`）。
12. **严禁把未经维度归一化的原始 `dealignai-mtp` 直接喂给 `strata-poly.exe`**
    * **原因**：上游 `dealignai-mtp-Qwen4-35B-A3B-Q4_K_M.gguf` 张量维度末尾带冗余 `1`（`[2048, 256, 1, 1]`），`strata-poly` 会拒载；必须经 [scripts/download_model.py](scripts/download_model.py) 内置的 `squeeze_mtp_header()` 无损去除尾部 `1`（权重区零字节改动）后再加载。
13. **严禁在旧版 `poly.16-rc.3` 的 `--kv nvfp4` 模式下开启 `--shared-prefix-dir`（官方正式版 `v0.2.20-poly.16` 已修复并默认启用）**
    * **原因**：旧版 `PolyStrata v0.2.20-poly.16-rc.3` 存在 `--kv nvfp4` 下 `POLYSES1` 共享前缀磁盘快照重载损坏 Bug；官方正式版 `v0.2.20-poly.16` 已彻底修复（51.7K 重启零乱码）。[scripts/launch_polystrata.py](scripts/launch_polystrata.py) 在 `poly.16` 下已默认启用 `--shared-prefix-dir`；若回退旧版 `rc.3`，务必加上 `--no-shared-prefix-disk`。

---

## 三、 给 AI 的分步部署 SOP（Gen 3 主力：`PolyStrata` + `dealignai Q4_K_M`，严格按 1 → 6 执行）

> **执行铁律**：每一步做完必须看“✅ 通过标准”，**不通过就按“❌ 失败处理”修复，绝对不要跳步！**

### Step 1：体检当前机器硬件、Python 与缺失文件
在项目根目录执行：
```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\check_system.ps1
```
* **✅ 通过标准**：
  * `Python` 显示 `3.11` 或更高版本，已安装 `requirements.txt`（`numpy / jinja2 / regex / pyyaml / tqdm / requests / pillow / psutil`）；
  * `GPU VRAM` 识别到 NVIDIA 显卡（推荐 ≥ 16GB 显存，驱动 ≥ 580 / CUDA 13.x）；
  * `Total RAM` 推荐 ≥ 32 GiB（当前空闲 ≥ 12 GiB）；
  * `strata-poly.exe`、`strata-vision.exe`、`dealignai-Q4_K_M.gguf`、`dealignai-mtp-Q4.gguf`、`mmproj-BF16.gguf` 全部显示 `Ready`。
* **❌ 失败处理**：
  * **缺 Python**：提醒用户安装 Python 3.11+（勾选 `Add python.exe to PATH`），切勿自行盲装冲突版本。
  * **缺 Python 依赖**：运行 `python -m pip install -r requirements.txt`。
  * **缺 `strata-poly.exe` / `terminal`**：按 [docs/DOWNLOADS.md](docs/DOWNLOADS.md) 从 `https://github.com/simplexai-labs/PolyStrata/releases`（已验证正式版 **`v0.2.20-poly.16`**）下载 Windows x64 CUDA 13 预编译包与源码包中的 `terminal/` 目录，解压到 `bin\polystrata\`。
  * **缺模型文件**：进入 Step 2。
  * **⚠️ 若遇下载链接失效、协议受限或想换备选模型/回溯 Gen 2**：**必须立即阅读 `docs/model-evolution-archive-zh.md` 与 `docs/dependency-replacement-guide-zh.md`**（严禁踩雷已淘汰的 `heabsy` / `AtomicChat` / `OpenUncensored` / `DFlash2`）。

### Step 2：下载主力 Q4_K_M 模型、12-07 MTP 与无损视觉投影器（仅缺失时执行）
* 默认跟随系统代理（或手动指定 `--proxy http://127.0.0.1:<代理端口>`，例如 `7890`）：
  ```powershell
  python .\scripts\download_model.py --workers 16 --proxy system
  ```
* 如果用户**没有代理**（国内直连镜像）：
  ```powershell
  python .\scripts\download_model.py --workers 16 --proxy none --mirror
  ```
* 手动直链与 SHA256 见 [docs/DOWNLOADS.md](docs/DOWNLOADS.md)。
* **✅ 通过标准**：
  * `models\dealignai-Qwen4-35B-A3B-Q4_K_M.gguf` 精确为 **`37,449,203,072` 字节**（`34.88 GiB`，SHA256 `a7254fdeb94baa5f...`）；
  * `models\dealignai-mtp-Qwen4-35B-A3B-Q4_K_M.gguf` 经自动去冗余维后为 **`1,300,971,424` 字节**（`1.21 GiB`）；
  * `models\mmproj-Qwen4-35B-A3B-BF16.gguf` 精确为 **`902,822,208` 字节**（`0.84 GiB`，SHA256 `3b6819118ca85176...`）。
* **❌ 失败处理**：脚本基于 `requests.Session`（兼容 HF Xet Storage）支持 16 MiB 分片断点续传，断网直接重跑即可，**严禁删除 `.part` 和 `.state.json` 重下**！

### Step 3：根据目标机器硬件确认启动参数（先 `--dry-run` 预演！）
先运行零副作用的干跑计划检查：
```powershell
python .\scripts\launch_polystrata.py --dry-run
```
对照目标机器硬件查表：
| 目标机配置 | 推荐操作（`launch_polystrata.py` 默认即 16GB+32GB 最优解） |
| :--- | :--- |
| **16GB 显存 + 32GB 内存** *(参考默认)* | **无需改参数！** 默认 `512K (524288) / --kv nvfp4 --kv-block-cache 0 --vram-pool --vram-reserve-mib 832 --ple-direct --draft-screen --draft-cache-boost 4` + `STRATA_QWEN4_PLE_AHEAD=1` + `4M` 热行缓存（`6,373/10,496` 专家进显存、参考平台空载内存仅 **`9.77–10.27 GiB`**、余 `782–910 MiB` 显存，488K 满载稳跑 `76–98 tok/s` 且 0 内存压力；如需切回严格 `q8_0` 无损 KV 可加 `--ctx 262144 --kv q8_0 --kv-block-cache 4096`） |
| **24GB+ 显存（如 3090/4090/5090）+ 32GB+ 内存** | 可将 `--vision gpu` 打开，或 `--vram-reserve-mib 768` 让 90%–100% Q4 专家驻留显存（RTX 50 系详见 [docs/nvidia-rtx50-tuning-guide-zh.md](docs/nvidia-rtx50-tuning-guide-zh.md)） |
| **AMD RX 9000 系（RDNA 4）** | **严禁直接套用 `--kv nvfp4`**！请先阅读 [docs/amd-rx9000-tuning-guide-zh.md](docs/amd-rx9000-tuning-guide-zh.md) 换用 ROCm/HIP 引擎与 `q4_0` / `q8_0` KV |
| **12GB 显存 + 32GB 内存** | 建议启动时加 `--ctx 131072 --vram-reserve-mib 896`（仍享受全局专家槽 + 无损 KV 块缓存 + SSD 直读 PLE） |
| **8GB 显存 + 32GB 内存** | 建议加 `--ctx 131072 --vision off --vram-reserve-mib 640` |
| **CPU 物理核数不是 8 核** | 启动时加 `--threads <物理核心数>`（不要填超线程逻辑核数） |

* **✅ 通过标准**：`--dry-run` 正常打印调度计划且退出码为 `0`，确认模型路径为纯 ASCII 相对路径（`models/dealignai-...`）。

### Step 4：使用一键按钮启动服务
```powershell
.\一键启动服务.bat --no-pause
```
* **✅ 通过标准**：脚本在 20–35 秒内输出 `[OK] 本地大模型服务已成功启动并就绪！` 且退出码为 `0`。
* **❌ 失败处理**：
  1. 查看 `logs\polystrata_engine.log` 最后 50 行定位具体报错；
  2. 确认日志中出现 `PLE table read through the direct row reader`（说明真直读已生效）；
  3. 若提示显存不足，提醒用户关闭占用显存的游戏/浏览器硬件加速，或加参数 `.\一键启动服务.bat --no-pause --ctx 131072`。

### Step 5：运行冒烟测试与接口自检（验证真正可用！）
```powershell
python .\scripts\smoke_test.py --no-think --max-tokens 256
```
并用 Python 确认 `/health`、`/v1/models` 均正常返回：
```powershell
python -c "import json, urllib.request; op = urllib.request.build_opener(urllib.request.ProxyHandler({})); print('HEALTH:', json.loads(op.open('http://127.0.0.1:8090/health', timeout=5).read())); print('MODELS:', [m['id'] for m in json.loads(op.open('http://127.0.0.1:8090/v1/models', timeout=5).read())['data']])"
```
* **✅ 通过标准**：
  * `smoke_test.py` 正常打印回复与 `Decode` 速度（16GB 卡参考值 **`99–120 tok/s`**）；
  * `HEALTH` 为 `{'status': 'ok', ...}`，`MODELS` 含 `'Qwen4-35B-A3B-Uncensored'`，`nvidia-smi` 空闲显存 ≥ `550 MiB`。

### Step 6：帮用户配置客户端 / 验证一键关闭
* **告诉用户的接入参数**（直接发给用户即可）：
  * **OpenAI 兼容地址**：`http://127.0.0.1:8090/v1`（模型 ID：`Qwen4-35B-A3B-Uncensored`，API Key：`sk-local`）
  * **Anthropic / Claude Code 兼容地址**：`http://127.0.0.1:8090`（接口 `/v1/messages`，原生兼容）
  * **上下文窗口 / 最大输出**：`524288`（512K）/ `65536`（保最大压缩余量）或 `131072`（防 `xhigh` 超长思考被截断，与输入共享 512K 总池）
  * **网页对话 & 实时监控看板**：`http://127.0.0.1:8090`（网页里的思考档位 `Max` 自动映射为 Qwen4 原生 `xhigh`）
* **需要安全关闭服务时**（严禁盲目 `Stop-Process -Name python` 误杀用户其他程序！）：
  ```powershell
  .\一键关闭服务.bat --no-pause
  ```

---

## 四、 修改代码后的必跑自检清单（面向维护本项目的 AI）

如果你修改了 `scripts\launch_polystrata.py`、`scripts\wait_health.py`、`scripts\download_model.py` 或备用 `llama.cpp` 脚本：
1. 必须先通过语法编译、Ruff 与单元测试：`python -m compileall -q scripts examples tests`、`ruff check .`、`python -m pytest -q`；
2. 若改动任何 `.bat` 文件，必须确认是 **CRLF + UTF-8 无 BOM**（`tests/test_repo_hygiene.py` 自动核验）；
3. 若本机已部署真实权重与引擎，重启服务必须用 `.\一键关闭服务.bat --no-pause` + `.\一键启动服务.bat --no-pause`，并跑通 `smoke_test.py`，核对 `logs\polystrata_engine.log` 中 `PLE table read through the direct row reader`、`nvidia-smi` 余显存 ≥ `550 MiB` 与 `Get-Process strata-poly` 内存无异常暴涨；
4. 同步更新 `README.md`、`docs/DOWNLOADS.md`、`docs/model-evolution-archive-zh.md` 与 `docs/hardware-tuning-report-zh.md`，绝不让文档与实际代码漂移。
