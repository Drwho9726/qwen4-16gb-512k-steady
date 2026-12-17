# qwen4-local-swarm-gateway

面向单张消费级 16GB NVIDIA 显卡（Windows 原生 CUDA 13 + 32GB 内存 + NVMe SSD）的 **Qwen4-35B-A3B 满血 Q4_K_M 本地推理启动器、无损 200K KV / SSD 直读 PLE 工程基建与备用蜂群 Agent 缓存网关**。

[English README](README_EN.md) | [外部大模型与引擎下载清单](docs/DOWNLOADS.md) | [AI 助手必读 SOP (AGENTS.md)](AGENTS.md) | [人类零基础部署指南](docs/deployment-guide-zh.md) | [演进与避坑归档](docs/model-evolution-archive-zh.md) | [范围与隐私说明](docs/SCOPE.md)

> [!IMPORTANT]
> **按角色选择入口：**
> * 🤖 **AI 编程助手（Claude Code / Codex / Cursor / Antigravity / DeepSeek Harness 等）**：**先完整阅读 [AGENTS.md](AGENTS.md)**（或 [CLAUDE.md](CLAUDE.md)），严格按 6 步 SOP 执行并遵守 **12 条实测工程红线**（包括 `--ple-direct` 必须传纯 ASCII 相对路径、MTP 必须去尾维 `1`，以及备用 `llama.cpp` 红线）。
> * 🧑 **无 AI 辅助的人类用户**：按 [docs/DOWNLOADS.md](docs/DOWNLOADS.md) 与 [docs/deployment-guide-zh.md](docs/deployment-guide-zh.md) 备齐外部大文件，之后双击根目录 **`一键启动服务.bat`** 开启、双击 **`一键关闭服务.bat`** 安全关闭。
> * 📦 **需要手动下载模型/引擎，或想替换平替模型**：直接查看 **[docs/DOWNLOADS.md](docs/DOWNLOADS.md)**（含全部官方与国内镜像直链、字节数与 SHA256）和 **[docs/dependency-replacement-guide-zh.md](docs/dependency-replacement-guide-zh.md)**。

---

## 一、 核心能力（Gen 3 现役主力，参考硬件实测）

> **实测口径说明**：下列吞吐、显存与拒答率数据均采集于参考桌面平台（Windows 11 Pro 64-bit / NVIDIA RTX 4060 Ti 16GB Ada `sm_89` PCIe 4.0 x8 / AMD Ryzen 7 9700X 8C16T / 32 GB DDR5-6000 / NVMe SSD），采用 **`PolyStrata v0.2.20-poly.16-rc.3`** + **`dealignai/Qwen4-35B-A3B-UNCENSORED-GGUF`（`Q4_K_M` + 12-07 `mtp-Q4_K_M` + `mmproj-BF16`）**。三代演进对照与避坑名单见 [docs/model-evolution-archive-zh.md](docs/model-evolution-archive-zh.md)，详细 A/B 账本见 [docs/hardware-tuning-report-zh.md](docs/hardware-tuning-report-zh.md)。

* **满血 Q4_K_M 零拒答 + 完整思考链（免 LoRA）**：采用 10 模型中文 Q4 总榜 #1（`73.62`）的 **`dealignai Q4_K_M`**（`34.88 GiB`，Mean KL `0.0349`，HarmBench-240 `0` 硬/`0` 软拒答，MMLU-570 `90.53%`；参考平台 16 轮中文/思考/NSFW 提示词实测 **`0/16` 硬拒答、`0/16` 软说教、思考链 `8/8` 完整完稿**）+ 12-07 独立 **`mtp-Q4_K_M`**（`1.21 GiB`，下载器自动无损去尾维 `1`）+ 无损 **`mmproj-BF16`**（`0.84 GiB`）。
* **PolyStrata 全局单专家槽池 + 无损 200K KV + NVMe 直读 PLE**：由 [scripts/launch_polystrata.py](scripts/launch_polystrata.py) 以 `--kv q8_0 --kv-block-cache 4096 --vram-pool --vram-reserve-mib 1088 --ple-direct`（强制 `cwd=ROOT` + 纯 ASCII 相对路径，规避 Windows `CreateFileA` 中文路径 `error 3`）把 **`~6,318/10,496`（60.2%）全模型 Q4 专家**装入显存、14.31 GiB `Q5_1` PLE 表直读 NVMe SSD。200K 单通道实测：**代码 `86.7–99.0 tok/s`、中文深度思考 `74.4–93.2 tok/s`、真实多轮聊天 `74.2–80.4 tok/s`（专家显存命中 `95.2%–97.0%`）、5.6K 长文 `1,753 pp/s` / `74.1 tok/s`、空闲显存 `759–877 MiB`、内存 `12.40 GiB`**。
* **原生 Radix 前缀复用 + 10 GiB NVMe 异步磁盘缓存**：内置 `--radix-prefix` + `2 GiB` RAM 会话停放 + `1 GiB` 共享前缀 + `10 GiB` NVMe 磁盘会话缓存；原 `llama.cpp` + 纯标准库蜂群缓存网关（[cache_proxy.py](scripts/cache_proxy.py) + [cache_manager.py](scripts/cache_manager.py) + [smart_launch.py](scripts/smart_launch.py)）完整保留作回溯与原生视频抽帧备选。
* **无损 CPU 视觉 + 全协议原生兼容**：单端口 `http://127.0.0.1:8090` 同时提供 OpenAI (`/v1/chat/completions`, `/v1/responses`)、原生 Anthropic (`/v1/messages`，直连 Claude Code)、实时 Web 监控看板与按需 CPU 视觉编码器 `strata-vision.exe`（120 秒闲置自动释放内存，零显存抢占）。

---

## 二、 系统架构与 4 大核心设计思路

```mermaid
flowchart TD
    Client["客户端 / Agent<br/>(浏览器 WebUI / Claude Code / Cursor / Cherry Studio / DeepSeek Harness)"]
    Server["PolyStrata 统一服务端 (bin/polystrata/terminal/serve/server.py :8090)<br/>OpenAI /v1 & /v1/responses | 原生 Anthropic /v1/messages | XGrammar 工具约束 | 实时监控看板"]
    Vision["无损图像视觉子引擎 (strata-vision.exe · CPU 按需挂载)<br/>mmproj-Qwen4-35B-A3B-BF16.gguf (120s 无图自动释放，零显存占用)"]
    Engine["strata-poly.exe CUDA 13 核心引擎 (scripts/launch_polystrata.py 启动)<br/>全局单专家动态槽池 | 无损 200K Host-KV 块缓存 | 12-07 MTP + 106K EN+CJK 精选词表"]
    GPU["16GB NVIDIA GPU (VRAM Pool 11.2 GiB + 保留 759~877 MiB 安全垫)<br/>6,318 / 10,496 (60.2%) 全模型 Q4 专家常驻显存 (聊天命中 95.2%~97.0%) + 4096 块热 KV"]
    CPU["8 核桌面 CPU + 32GB DDR5<br/>剩余 4,178 冷专家锁页就地算 + 200K 全量冷 KV 锁页内存 + 2 GiB 停放 + 1 GiB 共享前缀 (RSS ~12.4 GiB)"]
    SSD["NVMe SSD (纯 ASCII 相对路径直读，零内存膨胀)<br/>--ple-direct 直读 14.31 GiB Q5_1 PLE 查表 (~100 MB 缓冲) + 10 GiB 异步磁盘会话/前缀缓存"]

    Client --> Server
    Server -- "图像请求" --> Vision
    Server <--> Engine
    Engine <--> GPU
    Engine <--> CPU
    Engine <--> SSD
```

1. **打破“整层硬切”瓶颈**：旧版 `llama.cpp` 用 `-ncmoe` 整层写死进显存会浪费大量冷专家空间；`PolyStrata` 按单专家粒度全局分配槽池并结合 Qwen4 二八偏态，使 `60.2%` 的全模型 Q4 专家在真实多轮对话中达到 **`95.2%–97.0%`** 显存命中率。
2. **打破“200K KV 吃光显存”瓶颈**：`--kv q8_0 --kv-block-cache 4096` 把 200K 冷 KV 放锁页内存、显存仅保 4096 块热缓存 + 4096 行环，输出与纯显存 `q8_0` 比特级一致（非近似），腾出数 GB 显存全部回灌给 Q4 专家槽。
3. **打破“32GB 内存扛不住 35 GB Q4 模型”瓶颈**：`launch_polystrata.py` 强制 `cwd=ROOT` + 纯 ASCII 相对路径，避开 Windows `DirectFile` 遇中文路径 `error 3` 静默退回 `mmap` 的坑，让 `14.31 GiB` PLE 表直读 NVMe（仅占 ~100 MB 行缓冲），总进程内存稳在 **`12.40 GiB`**。
4. **打破“中文/思考残留拒答与 MTP 拒载”瓶颈**：淘汰在中文/思考下仍留 ~28% 拒答的 `heabsy` 与需外挂有损 LoRA 的 `SMX3_XL`，选用免 LoRA 的 `dealignai Q4_K_M`；并在 `download_model.py` 中内置 `squeeze_mtp_header()` 无损去除 12-07 MTP 头部尾部冗余维度 `1`（权重区零字节改动），使 `strata-poly` 草稿命中率达 **`69%–77%`**。

---

## 三、 外部大型文件快速下载表（不随仓库打包）

完整直链、国内镜像、校验命令与备选模型请查看 **[docs/DOWNLOADS.md](docs/DOWNLOADS.md)**：

| 组件 | 放置目录 | 体积 | 官方下载链接 / 自动命令 |
| :--- | :--- | :---: | :--- |
| **PolyStrata 引擎**（`v0.2.20-poly.16-rc.3`） | `bin/polystrata/` | 预编译包 + `terminal/` | [GitHub Releases](https://github.com/simplexai-labs/PolyStrata/releases) / [v0.2.20-poly.16-rc.3](https://github.com/simplexai-labs/PolyStrata/releases/tag/v0.2.20-poly.16-rc.3) |
| **主模型 `dealignai-Qwen4-35B-A3B-Q4_K_M.gguf`** | `models/` | `34.88 GiB` | [HF 直链](https://huggingface.co/dealignai/Qwen4-35B-A3B-UNCENSORED-GGUF/resolve/main/Qwen4-35B-A3B-Q4_K_M.gguf) \| [hf-mirror](https://hf-mirror.com/dealignai/Qwen4-35B-A3B-UNCENSORED-GGUF/resolve/main/Qwen4-35B-A3B-Q4_K_M.gguf) |
| **12-07 草稿头 `dealignai-mtp-Qwen4-35B-A3B-Q4_K_M.gguf`** | `models/` | `1.21 GiB` | [HF 直链](https://huggingface.co/dealignai/Qwen4-35B-A3B-UNCENSORED-GGUF/resolve/main/mtp-Qwen4-35B-A3B-Q4_K_M.gguf) \| [hf-mirror](https://hf-mirror.com/dealignai/Qwen4-35B-A3B-UNCENSORED-GGUF/resolve/main/mtp-Qwen4-35B-A3B-Q4_K_M.gguf) |
| **视觉投影器 `mmproj-Qwen4-35B-A3B-BF16.gguf`** *(可选)* | `models/` | `0.84 GiB` | [HF 直链](https://huggingface.co/dealignai/Qwen4-35B-A3B-UNCENSORED-GGUF/resolve/main/mmproj-Qwen4-35B-A3B-BF16.gguf) \| [hf-mirror](https://hf-mirror.com/dealignai/Qwen4-35B-A3B-UNCENSORED-GGUF/resolve/main/mmproj-Qwen4-35B-A3B-BF16.gguf) |
| **备用 `llama.cpp` / `FFmpeg`** *(可选，仅回溯或视频用)* | `bin/llama.cpp/`<br>`bin/ffmpeg/` | 按需 | [llama.cpp Releases](https://github.com/ggml-org/llama.cpp/releases) \| [gyan.dev FFmpeg](https://www.gyan.dev/ffmpeg/builds/) |

---

## 四、 30 秒快速开始

### 1. 安装依赖并拉取模型（首次）

```powershell
# 1. 安装 PolyStrata 服务端与断点下载器依赖
python -m pip install -r requirements.txt

# 2. 环境与文件体检
powershell -ExecutionPolicy Bypass -File .\scripts\check_system.ps1

# 3. 16 线程断点下载 dealignai Q4_K_M 全套（自动 SHA256 校验 + MTP 维度归一化）
#    默认跟随系统代理；国内直连镜像加 --proxy none --mirror
python .\scripts\download_model.py --workers 16 --proxy system
```

### 2. 一键启停与验收

```powershell
# 预演启动计划（零副作用）
python .\scripts\launch_polystrata.py --dry-run

# 启动服务（也可直接双击根目录 一键启动服务.bat）
.\一键启动服务.bat --no-pause

# 冒烟测速验收
python .\scripts\smoke_test.py --no-think --max-tokens 256

# 安全关闭（也可直接双击根目录 一键关闭服务.bat）
.\一键关闭服务.bat --no-pause
```

* 网页对话与监控看板：`http://127.0.0.1:8090`（思考档位 `Max` 自动映射 Qwen4 原生 `xhigh`）
* OpenAI / Agent Base URL：`http://127.0.0.1:8090/v1`（Model：`Qwen4-35B-A3B-Uncensored`，Key：`sk-local`）
* Anthropic / Claude Code Base URL：`http://127.0.0.1:8090`（原生 `/v1/messages`）

### 3. 运行单元测试（无需 GPU、模型或外网）

```bash
python -m pip install -r requirements.txt -r requirements-dev.txt
ruff check .
python -m pytest -q
```

---

## 五、 仓库目录结构

```text
qwen4-local-swarm-gateway/
├── 一键启动服务.bat / 一键关闭服务.bat          # Windows 一键启停（CRLF + UTF-8 无 BOM）
├── AGENTS.md / CLAUDE.md                      # AI 助手强制 SOP 与 12 条工程红线
├── README.md / README_EN.md                   # 中英双语总览
├── docs/
│   ├── DOWNLOADS.md                           # 全部外部大文件官方/镜像直链与 SHA256 清单
│   ├── deployment-guide-zh.md                 # 人类零基础部署指南
│   ├── dependency-replacement-guide-zh.md     # 协议边界、平替寻源与换模型改码清单
│   ├── model-evolution-archive-zh.md          # 三代演进实测对照、中文拒答避坑名单与回溯手册
│   ├── hardware-tuning-report-zh.md           # 参考硬件实测数据、Gen 3 细则与被证伪方案档案
│   ├── model-selection-notes-zh.md            # 早期选型调研归档（附 2026-12-17 修订注记）
│   ├── legacy-gen2-migration-ai.md            # 历史 Gen 1 -> Gen 2 迁移技术规范（回溯参考）
│   ├── legacy-gen2-migration-zh.md            # 历史 Gen 1 -> Gen 2 人类阅读版（回溯参考）
│   └── SCOPE.md                               # 项目范围、隐私与许可边界声明
├── scripts/
│   ├── launch_polystrata.py                   # Gen 3 主力启动器（PolyStrata + ASCII 相对路径直读）
│   ├── download_model.py                      # 16 线程断点续传 + SHA256 + MTP 去尾维下载器
│   ├── wait_health.py                         # 健康轮询与实时规格摘要（兼容 PolyStrata 与备用网关）
│   ├── check_system.ps1                       # 启动前 Python / CUDA / 显存 / 文件 / 端口体检
│   ├── smoke_test.py                          # API 与生成速度冒烟验收
│   ├── smart_launch.py / cache_proxy.py / cache_manager.py  # 备用 llama.cpp 与蜂群缓存网关
│   ├── inspect_gguf_header.py / tune_benchmark.py           # 远程 GGUF 头部探测与 A/B 测速
│   └── start_1~4*.bat                         # 200K / 32K / 128K / 自定义传参快捷启动脚本
├── examples/quickstart_client.py              # 纯标准库最小客户端示例
├── tests/                                     # 零硬件依赖单元测试与卫生回归检查
├── bin/polystrata/ & bin/llama.cpp/ & bin/ffmpeg/  # 空目录占位（.gitignore 排除二进制）
├── models/ & cache/                           # 空目录占位（模型由用户下载，缓存运行时生成）
└── logs/habit_prompts.txt                     # 通用习惯提示词模板
```

---

## 六、 局限性与许可证

* **平台倾向**：主力启动器 `launch_polystrata.py`、硬件探测与 `.bat` 封装面向 **Windows 10/11 + NVIDIA CUDA 13.x（驱动 ≥ 580）**；备用缓存网关 `cache_manager.py` / `cache_proxy.py` 为跨平台纯 Python 标准库，可配合任意平台的 `llama-server` 使用。
* **不打包外部资产**：模型权重、`PolyStrata` / `llama.cpp` / CUDA 二进制、`FFmpeg` 与本机运行缓存均不随本仓库分发，请通过 [docs/DOWNLOADS.md](docs/DOWNLOADS.md) 获取并遵守各自上游协议（见 [NOTICE.md](NOTICE.md) 与 [docs/SCOPE.md](docs/SCOPE.md)）。
* **许可证**：本仓库自研脚本、网关代码与文档采用 [MIT License](LICENSE) 发布。
