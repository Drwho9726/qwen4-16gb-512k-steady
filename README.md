# qwen4-16gb-512k-steady

[![License: MITNC-1.0](https://img.shields.io/badge/License-MITNC--1.0-red.svg)](LICENSE)

面向消费级单张 **16GB NVIDIA 显卡**（RTX 40 系列 `sm_89` 通用，Windows 原生 CUDA 13 + 24GB 内存稳妥 / 参考 32GB + NVMe SSD）的 **Qwen4-35B-A3B Swift Heretic `UD-Q4_K_XL` · 512K 全段稳速本地推理方案**——**彻底解决「雷霆大思考」冗长兜圈**（保留精炼推理效率、0 改动 40 层路由专家）、`dealignai Q4_K_M` 仍通过 `--model-preset dealignai` 保留备份，短对话 **`92.8–96.9 tok/s`**（`Swift` `CUM_SCALE=0.70`）/ `dealignai` 历史基线最高 **`133.7 tok/s`**，**512K 全显存动态 `NVFP4` KV**，并附 **AMD RX 9000（RDNA 4）** 与 **NVIDIA RTX 50（Blackwell）** 专属优化延伸指南。

[English README](README_EN.md) | [外部大模型与引擎下载清单](docs/DOWNLOADS.md) | [AI 助手必读 SOP (AGENTS.md)](AGENTS.md) | [人类零基础部署指南](docs/deployment-guide-zh.md) | [演进与避坑归档](docs/model-evolution-archive-zh.md) | [RX 9000 调优](docs/amd-rx9000-tuning-guide-zh.md) | [RTX 50 调优](docs/nvidia-rtx50-tuning-guide-zh.md) | [范围与隐私说明](docs/SCOPE.md)

> [!IMPORTANT]
> **按角色选择入口：**
> * 🤖 **AI 编程助手（Claude Code / Codex / Cursor / Antigravity / DeepSeek Harness 等）**：**先完整阅读 [AGENTS.md](AGENTS.md)**（或 [CLAUDE.md](CLAUDE.md)），严格按 6 步 SOP 执行并遵守 **13 条实测工程红线**（包括 `--ple-direct` 必须传纯 ASCII 相对路径、`poly.16` 下已启用 `POLYSES1` 共享前缀磁盘持久化而旧 `rc.3` 需禁用、MTP 必须去尾维 `1`，以及备用引擎红线）；若目标机为 AMD RX 9000 或 NVIDIA RTX 50，请额外阅读对应专属优化指南。
> * 🧑 **无 AI 辅助的人类用户**：按 [docs/DOWNLOADS.md](docs/DOWNLOADS.md) 与 [docs/deployment-guide-zh.md](docs/deployment-guide-zh.md) 备齐外部大文件，之后双击根目录 **`一键启动服务.bat`** 开启、双击 **`一键关闭服务.bat`** 安全关闭。
> * 📦 **需要手动下载模型/引擎，或想替换平替模型**：直接查看 **[docs/DOWNLOADS.md](docs/DOWNLOADS.md)**（含全部官方与国内镜像直链、字节数与 SHA256）和 **[docs/dependency-replacement-guide-zh.md](docs/dependency-replacement-guide-zh.md)**。

---

## 一、 核心能力与现役实测（Gen 3.10 · `Swift UD-Q4_K_XL`，参考硬件实测）

> **最新升级摘要（`v0.5.0` / Gen 3.10，2026-12-23）**：主力底座切换为 **`OS-Software/Swift-Qwen4-35B-A3B-Uncensored-Heretic-GGUF`（`UD-Q4_K_XL`，`33.75 GiB` 双分片，内置 `Q5_K` MTP）**：
> * **解决「雷霆大思考」**：基于 `ukisai/Swift-Qwen4-35B-A3B`（仅改 44 个 2D 投影张量、**0 改动全部 40 层路由专家**、30 个内置 MTP 张量逐位保留），延续精炼高效的思考链，告别冗长兜圈，MMLU 仅 `-0.25 pt`（`p = 0.126` 统计无显著差异）、WebUI 拒答 `207/208 → 3/208`。
> * **Gen 3.8 → Gen 3.9 → Gen 3.10 调优实测**（`PolyStrata v0.2.20-poly.16` + RTX 4060 Ti 16GB）：
>   * 新增 `q8_planes` 原位重排（250 个 `Q8_0` 稠密张量，`0 MiB` 额外显存）、`--snap-dtype bf16`（`Top-1 = 100.0%`）、`--vram-reserve-mib 896`（有效余量 `976 MiB`）、`STRATA_PLE_THREADS=8`（匹配物理核避免 32 线程争用）、**`STRATA_POLY_MTP_CUM_SCALE=0.70`**（`MTP window 8`，阈值 `0.43 → 0.30`）以及 **`--leviathan --stochastic-mtp --draw-temp 1.2`**（数学精确无损拒绝采样）。
>   * **实测吞吐**：冷启加载 **`21.4–21.7 s`**，`5,642–5,643 / 10,496` 路由专家常驻显存（`11.0 GiB`）、`5,503` 专家锁页内存（`10.8 GiB`）；Gen 3.9 `256 tok` **`92.8–96.9 tok/s`（`+12.3%`）**；Gen 3.10 Leviathan `512 tok` 实测最高 **`104.3 tok/s`**（草稿接受 **`333 / 485 = 68.7%`**），区间 `86.6–104.3 tok/s`；`6.8K` / `7.6K` 长提示词生成 **`75.3 / 70.1 tok/s`**。
>   * **一键回退备份**：`dealignai Q4_K_M` 仍完整保留，启动传 `--model-preset dealignai` 即可切回（见下方 Gen 3.6 历史对照账本）。

> **历史基线口径说明（Gen 3.6 · `dealignai Q4_K_M`）**：下列 `0K–488K` 全段稳速表采集于参考桌面平台（Windows 11 Pro / RTX 4060 Ti 16GB Ada `sm_89` `288 GB/s` / Ryzen 7 9700X / 32 GB DDR5-6000 / NVMe SSD）运行 **`PolyStrata v0.2.20-poly.16`** + **`dealignai/Qwen4-35B-A3B-UNCENSORED-GGUF`（`Q4_K_M` + 12-07 `mtp-Q4_K_M` + `mmproj-BF16`）**。三代演进见 [docs/model-evolution-archive-zh.md](docs/model-evolution-archive-zh.md)，全量压测账本见 [docs/hardware-tuning-report-zh.md](docs/hardware-tuning-report-zh.md)。

| 上下文深度 | Prefill 速度 | Decode / 追问稳态速度 | 进程内存 (RSS) & 内存压力 | 严苛长上下文智力核验 |
| :---: | :---: | :---: | :---: | :---: |
| **0K 短中代码** | — | **`99.4–118.8 tok/s`**（峰值 `120.3`） | **`9.77–10.27 GiB`** · `0` 次压力 | `6,373/10,496`（60.7%）专家进显存 |
| **0K 中文深度思考** | — | **`129.2 tok/s`** | 余显存 **`782–910 MiB`** | 16 轮中文/思考/NSFW 提示词 **`0/16` 拒答、`0/16` 说教** |
| **128K 长上下文** | **`2,017 pp/s`** | **`108.2 tok/s`** | `0` 次压力 | 全程融合 `STRATA_QSA_V3` Tensor Core 核 |
| **256K 长上下文** | **`1,994 pp/s`** | **`94.6 tok/s`** | `0` 次压力 | 全程无块缓存回退 |
| **385K 长上下文** | **`1,893 pp/s`** | **`94.9 tok/s`** | `0` 次压力 | `14/14`（100%） |
| **488K 满载（512K 窗口）** | **`1,759 pp/s`** | 首答 **`97.6`** · 追问 **`85.5`** · 2K 深度思考排 Bug **`75.8–78.8 tok/s`** | **`15.45 GiB`**（系统仍余 `8.98 GiB` · **`0` 次压力**） | **`15 / 15`（100% 满分）** |

> **一句话总结**：在 288 GB/s 显存带宽的消费级 RTX 4060 Ti 16GB 上，**Gen 3.6 (`PolyStrata v0.2.20-poly.16` · `v0.4.0`)** 把 **1080p 看图速度（端到端 `8.1×`，纯编码 `45.6×`）、跨重启 51.7K 长前缀恢复（`~29×`）、2 GiB 内存缓存利用率（`1.83×`）、引擎冷启动速度（`-20% ~ -27%`）和系统稳定性** 这 5 个日常体感最痛的短板全部 100% 无损一次性补齐。

### Stage 0 (`poly.16-rc.3`) → Stage 3 (`poly.16` 正式版) 实测对比

| 领域 / 指标 | 升级前 (Stage 0) | 升级后 (现役 Stage 3) | 实测提升幅度 |
| :--- | :---: | :---: | :--- |
| **1080p 看图（纯编码）** | `21.7 - 22.3 s` (CPU) | **`0.48 s`** (GPU) | 快 **`45.6×`** (`-97.8%`) |
| **1080p 看图（第 2 张+端到端）** | `23.88 s` | **`2.95 s`**（同图缓存 `0.22 s`） | 快 **`8.1×`** (`-87.6%`) |
| **1080p 看图（第 1 张冷启）** | `26.00 s` | **`19.31 - 19.79 s`** | 快 **`24% - 26%`** |
| **重启恢复 51.7K 长前缀** | 读盘乱码 / 重算 `22.8 s` | **`0.78 s`**（零乱码恢复） | TTFT 快 **`~29×`** |
| **2 GiB 内存缓存容量（16K 对话）** | `557.7 MiB / 条` | **`305.1 MiB / 条`** | 省 **`45.3%`**（多放 **`1.83×`** 条对话） |
| **引擎冷启动加载耗时** | `27.0 s` | **`19.6 - 21.6 s`** | 快 **`20% - 27%`** |
| **引擎空载内存 (RSS)** | `11.51 GiB` | **`10.37 - 10.48 GiB`** | 省 **`~1.0 - 1.1 GiB`** |
| **余显存（无图状态）** | `605 MiB` | **`623 - 836 MiB`** | 多出 **`+18 ~ +231 MiB`** 安全余量 |
| **短代码 Decode (256 tok)** | `122.3 tok/s` | **`124.4 - 133.7 tok/s`** | **`+1.7% ~ +9.3%`** |
| **中文解释 Decode (256 tok)** | `94.0 tok/s` | **`93.8 - 95.8 tok/s`** | 持平（`-0.2% ~ +1.9%`） |
| **`high` 深度数学思考 Decode** | `118.9 tok/s` | **`126.0 - 133.2 tok/s`** | **`+6.0% ~ +12.0%`** |
| **17K / 54K Prefill** | `2,048 tok/s` (17K) | `1,997-2,006` (17K) / **`2,161`** (54K) | 持平（54K Decode **`140.8 tok/s`**） |
| **稳定性与防思考循环** | 假内存告警刷屏 / `rc.3` | **`#800 + #759 + #811 + wrap` 护栏** | 零误报、无弹窗闪框、防卡死循环 |
| **智力 / OCR / 拒答率** | 基准满分 | **`5/5` 满分 · OCR 精确** | `0%` 降智、100% 无损 |

> *注：弹性 GPU 视觉在发图后的 120 秒驻留窗口内，纯文字速度仅微降 `-4.3% ~ -4.8%`，闲置满 120 秒自动退出并把显存 100% 还给主模型。*

### 大周期总提升（`llama.cpp` 3-bit → `PolyStrata rc.3` → `poly.16` 512K）

| 领域 / 指标 | Gen 2 (`llama.cpp` + 3-bit) | Gen 3.0 (`PolyStrata rc.3` · 200K) | 现役 Gen 3.6 (`poly.16` · 512K) | 累计总提升 |
| :--- | :---: | :---: | :---: | :--- |
| **底座量化精度** | 3-bit `SMX3_XL` | `Q4_K_M`（满血 Q4） | **`Q4_K_M`**（满血 Q4） | 画质 / 智力跨代升档 |
| **上下文窗口** | `200K` | `200K` | **`512K`**（全显存 `NVFP4`） | **`2.56×`** 容量 |
| **Python 代码生成** | `62.0 - 66.9 tok/s` | `89.6 - 98.9 tok/s` | **`111.5 - 133.7 tok/s`** | 约 **`~2.0×`** |
| **1080p 看图（热 GPU）** | `~2.5 s`（低效整层切分） | `~22 - 24 s`（CPU） | **`2.95 s`**（平时 0 显存） | 兼得 0 预占与秒看图 |
| **488K 满载追问稳态** | 不支持 | 不支持 | **`76.5 - 97.6 tok/s`** | 半百万字依然流畅 |
| **中文敏感题拒答率** | `0/14`（部分未完稿） | `0/16`（全完稿） | **`0/16` 硬拒答 · `0/16` 说教** | 稳居零拒答 |

* **512K 全段稳速不掉速的核心秘密（全显存动态 `NVFP4` KV）**：由 [scripts/launch_polystrata.py](scripts/launch_polystrata.py) 以 `--ctx 524288 --kv nvfp4 --kv-block-cache 0 --vram-pool --vram-reserve-mib 832 --ple-direct --draft-screen --draft-cache-boost 4` + `STRATA_QWEN4_PLE_AHEAD=1` + `4M` 热行缓存启动：原生未旋转 `NVFP4-G16` 将 512K KV 压缩 **`47.1%`**（满载仅 `~2.6 GiB`），彻底取消 5.3 GiB 锁页内存镜像与块缓存回退，释放 **`-5.95 GiB`** 空载内存并全程跑满 Ada `sm_89` 融合 `STRATA_QSA_V3` Tensor Core 核，将 488K 末端稳态速度直接翻倍！
* **满血 Q4_K_M 零拒答 + 完整思考链（免 LoRA）**：采用中文 10 模型 Q4 总榜 #1（`73.62`）的 **`dealignai Q4_K_M`**（`34.88 GiB`，Mean KL `0.0349`，HarmBench-240 `0` 硬/`0` 软拒答，MMLU-570 `90.53%`）+ 12-07 独立 **`mtp-Q4_K_M`**（`1.21 GiB`，下载器自动无损去尾维 `1`）+ 无损 **`mmproj-BF16`**（`0.84 GiB`）。
* **跨显卡优化延伸指南**：新增 [docs/amd-rx9000-tuning-guide-zh.md](docs/amd-rx9000-tuning-guide-zh.md)（AMD RDNA 4 `gfx1200/gfx1201` HIP 门铃/融合核与 `q4_0/q8_0` KV 策略）与 [docs/nvidia-rtx50-tuning-guide-zh.md](docs/nvidia-rtx50-tuning-guide-zh.md)（NVIDIA Blackwell `sm_120` `LM_HEAD_SM120` / `--hc-fp8` / DMTP / 5090 32GB 全图与 1M 满血配置）。
* **原生全协议 + 思考防循环保护 + 弹性 GPU 1080p 视觉 + 多级前缀缓存**：单端口 `http://127.0.0.1:8090` 同时提供 OpenAI (`/v1/chat/completions`, `/v1/responses`)、原生 Anthropic (`/v1/messages`，直连 Claude Code)、实时 Web 监控看板、原生思考防循环保护（`reasoning_loop_recovery: "wrap"` + `reasoning_close_retry` + `degenerate_loop_guard`，默认无全局截断 `--reasoning-budget 0`）、Radix + `--park-checkpoints 2`（停放内存立省 **`45.3%`**）+ 官方 `poly.16` 已修复的 `POLYSES1` `--shared-prefix-dir` 磁盘持久化 + `10 GiB` NVMe 异步磁盘会话缓存，以及默认 **弹性按需 GPU 1080p 视觉**（`--vision elastic-gpu`：纯文本平时 **0 显存占用**，发图按需借用 `1,472 MiB`，热图 **`2.95s`（比 CPU 快 `8.1×`）**，闲置 `120s` 自动归还显存）；原 `llama.cpp` + 纯标准库缓存网关（[cache_proxy.py](scripts/cache_proxy.py) + [cache_manager.py](scripts/cache_manager.py) + [smart_launch.py](scripts/smart_launch.py)）完整保留作可选回溯与原生视频抽帧备选。

---

## 二、 系统架构与 5 大跨代工程突破（Gen 3.6 定型架构）

```mermaid
flowchart TD
    Client["客户端 / Agent<br/>(浏览器 WebUI / OpenCode / Claude Code / Cursor / Cherry Studio)"]
    Server["PolyStrata 统一服务端 (bin/polystrata/terminal/serve/server.py :8090)<br/>OpenAI /v1 & /v1/responses | 原生 Anthropic /v1/messages | fit_max_tokens | 实时监控看板"]
    Vision["弹性 GPU 1080p 视觉子引擎 (strata-vision.exe · elastic-gpu)<br/>mmproj-Qwen4-35B-A3B-BF16.gguf (平时 0 显存，发图借 1,472 MiB，120s 自动归还)"]
    Engine["strata-poly.exe CUDA 13 核心引擎 (scripts/launch_polystrata.py 启动)<br/>全局单专家动态槽池 | 512K 全显存动态 NVFP4 KV (融合 QSA v3 核) | 12-07 MTP + 全 248K 粗筛"]
    GPU["16GB NVIDIA GPU (VRAM Pool 11.3 GiB + 保留 782~910 MiB 安全垫)<br/>6,373 / 10,496 (60.7%) Q4 专家常驻显存 + 按需动态借还 512K NVFP4 KV (488K 满载仅 ~2.6 GiB)"]
    CPU["8 核桌面 CPU + 32GB DDR5<br/>剩余 4,123 冷专家锁页就地算 (绕开 PCIe 4.0 x8) + 0 内存 KV 镜像 + 2 GiB 停放 + 1 GiB 共享前缀 (空载 RSS 9.8 GiB)"]
    SSD["NVMe SSD (纯 ASCII 相对路径直读，零内存膨胀)<br/>--ple-direct + STRATA_QWEN4_PLE_AHEAD=1 异步预取 14.31 GiB PLE + 4M 热行缓存 (~400 MB) + 10 GiB 磁盘会话缓存"]

    Client --> Server
    Server -- "图像请求" --> Vision
    Server <--> Engine
    Engine <--> GPU
    Engine <--> CPU
    Engine <--> SSD
```

1. **打破“整层硬切”瓶颈**：`PolyStrata` 按单专家粒度动态管理显存槽，将 `6,373/10,496`（60.7%）最热 Q4 专家装入 16GB 显存（实机多轮聊天命中 **`95.2%–97.0%`**），未命中的 ~4% 冷专家交由多核 CPU AVX-512 在锁页内存就地算完只回传 4 KB 向量，彻底绕开消费级卡狭窄的 PCIe 通道。
2. **打破“长上下文末端掉速 + 32GB 内存爆仓”瓶颈**：旧方案 `--kv q8_0 --kv-block-cache 4096` 在 512K 下需吃 `5.3 GiB` 锁页内存镜像（触发 7 次大熔断）、回退融合 `STRATA_QSA_V3` 核并拖慢末端至 `36.5 tok/s`；改用原生未旋转 `--kv nvfp4 --kv-block-cache 0` 后，空载内存直降 **`-5.95 GiB`** 至 `9.77–10.27 GiB`（488K 满载 **`0` 次压力**）、全程跑满融合 `STRATA_QSA_V3` 核，488K 末端稳态翻倍至 **`76.5–97.6 tok/s`** 且跨 488K 严苛智力测试拿下 **`15/15`** 满分，并实测锁定 **`512K (524,288)` 为 16GB 卡的精确物理甜点**。
3. **打破“32GB 内存扛不住 35 GB Q4 模型”瓶颈**：[launch_polystrata.py](scripts/launch_polystrata.py) 强制 `cwd=ROOT` + 纯 ASCII 相对路径绕开 Windows `DirectFile` 非 ASCII 路径 `CreateFileA error 3`，并显式开启 Windows 默认关闭的 **`STRATA_QWEN4_PLE_AHEAD=1`** 异步预取 + **`STRATA_PLE_CACHE_ROWS=4194304`**（~400 MB 热行缓存），已通过 `STRATA_FREEZE_EXPERTS=1` 实证 **100% 比特级零漂移**且全线提速 **`+8.4%`**。
4. **全 248K 无损草稿粗筛 + MTP 专家优先驻留（`--draft-screen --draft-cache-boost 4`）**：无损修正上游 12-07 `dealignai-mtp` 尾部冗余维度 `1` 后，用全 248K 词表 2-bit 粗筛 + 精确重打分替代截断词表（目标模型 `output.weight` 一字节不动，严格验证回滚），叠加 `--vram-reserve-mib 832` 后 488K 下 MTP 接受率仍高达 **`71.4%–82.9%`**。
5. **中文零拒答 + 不说教 + 弹性 GPU 1080p 多模态**：淘汰中文/思考残留 ~28% 拒答的 `heabsy` 与外挂有损 LoRA 的 `SMX3_XL`，选用免 LoRA 的 `dealignai Q4_K_M` 搭配 **`--vision elastic-gpu`** 弹性视觉编码器（`strata-vision.exe`：纯文本平时 **0 显存占用**，发图按需借用 `1,472 MiB`，热图 **`2.95s` / 快 `8.1×`**，闲置 `120s` 自动归还；也可切回 `--vision cpu`）。

---

## 三、 外部大型文件快速下载表（不随仓库打包）

完整直链、国内镜像、校验命令与备选模型请查看 **[docs/DOWNLOADS.md](docs/DOWNLOADS.md)**：

| 组件 | 放置目录 | 体积 | 官方下载链接 / 自动命令 |
| :--- | :--- | :---: | :--- |
| **PolyStrata 引擎**（`v0.2.20-poly.16` 正式版） | `bin/polystrata/` | 预编译包 + `terminal/` | [GitHub Releases](https://github.com/simplexai-labs/PolyStrata/releases) / [v0.2.20-poly.16](https://github.com/simplexai-labs/PolyStrata/releases/tag/v0.2.20-poly.16) |
| **主模型 `dealignai-Qwen4-35B-A3B-Q4_K_M.gguf`** | `models/` | `34.88 GiB` | [HF 直链](https://huggingface.co/dealignai/Qwen4-35B-A3B-UNCENSORED-GGUF/resolve/main/Qwen4-35B-A3B-Q4_K_M.gguf) \| [hf-mirror](https://hf-mirror.com/dealignai/Qwen4-35B-A3B-UNCENSORED-GGUF/resolve/main/Qwen4-35B-A3B-Q4_K_M.gguf) |
| **12-07 草稿头 `dealignai-mtp-Qwen4-35B-A3B-Q4_K_M.gguf`** | `models/` | `1.21 GiB` | [HF 直链](https://huggingface.co/dealignai/Qwen4-35B-A3B-UNCENSORED-GGUF/resolve/main/mtp-Qwen4-35B-A3B-Q4_K_M.gguf) \| [hf-mirror](https://hf-mirror.com/dealignai/Qwen4-35B-A3B-UNCENSORED-GGUF/resolve/main/mtp-Qwen4-35B-A3B-Q4_K_M.gguf) |
| **视觉投影器 `mmproj-Qwen4-35B-A3B-BF16.gguf`** *(可选)* | `models/` | `0.84 GiB` | [HF 直链](https://huggingface.co/dealignai/Qwen4-35B-A3B-UNCENSORED-GGUF/resolve/main/mmproj-Qwen4-35B-A3B-BF16.gguf) \| [hf-mirror](https://hf-mirror.com/dealignai/Qwen4-35B-A3B-UNCENSORED-GGUF/resolve/main/mmproj-Qwen4-35B-A3B-BF16.gguf) |
| **备用 `llama.cpp` / `FFmpeg`** *(可选，仅回溯或视频用)* | `bin/llama.cpp/`<br>`bin/ffmpeg/` | 按需 | [llama.cpp Releases](https://github.com/ggml-org/llama.cpp/releases) \| [gyan.dev FFmpeg](https://www.gyan.dev/ffmpeg/builds/) |

---

## 四、 需要安装的套件与 30 秒快速开始

* **基础软件与驱动**：Windows 10/11 x64、NVIDIA 驱动 ≥ `580`（CUDA `13.x`）、**Python `3.11+`**
* **Python 依赖套件（`requirements.txt`）**：`requests`、`numpy`、`jinja2`、`regex`、`pyyaml`、`tqdm`、`pillow`、`psutil`
* **外部推理引擎与模型权重**：上方下载表中的 `PolyStrata` 预编译包 + `dealignai Q4_K_M` + `12-07 MTP`（+ 可选 `mmproj-BF16`）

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

# 启动服务（默认 512K 全显存 NVFP4 KV；也可直接双击根目录 一键启动服务.bat）
.\一键启动服务.bat --no-pause

# 如需切回严格无损 256K q8_0 KV，可传参覆盖：
# .\一键启动服务.bat --no-pause --ctx 262144 --kv q8_0 --kv-block-cache 4096

# 冒烟测速验收
python .\scripts\smoke_test.py --no-think --max-tokens 256

# 安全关闭（也可直接双击根目录 一键关闭服务.bat）
.\一键关闭服务.bat --no-pause
```

* 网页对话与监控看板：`http://127.0.0.1:8090`（思考档位 `Max` 自动映射 Qwen4 原生 `xhigh`）
* OpenAI / Agent Base URL：`http://127.0.0.1:8090/v1`（Model：`Qwen4-35B-A3B-Uncensored`，Key：`sk-local`，Context：`524288`）
* Anthropic / Claude Code Base URL：`http://127.0.0.1:8090`（原生 `/v1/messages`）

---

## 关联开源生态与组合效果（推荐搭配 OpenCode 桌面端）

本仓库提供底层满血 512K 推理服务，与下列独立开源仓库联动后，可组成**零显存空占、无黑框自动唤醒、自带语音与联网检索的本地 AI 编程工作站**：

| 关联项目 | 需额外安装的套件 | 联动后的核心效果 |
| :--- | :--- | :--- |
| **[Drwho9726/opencode-local-addons](https://github.com/Drwho9726/opencode-local-addons)** | OpenCode Desktop `v2.6+`（自动唤醒代理纯 Python 标准库；聚合搜索需 Node.js `>= 18`；语音插件见下行） | • **静默按需自动唤醒**：平时不占 1 MB 显存，在 OpenCode 发消息时由 `127.0.0.1:18096` 代理无黑框静默拉起本项目 `scripts/launch_polystrata.py`（自动避让 Windows Hyper-V 保留端口 `8090 -> 18090`），就绪后无缝续答<br>• **自动释显存**：默认 30 分钟闲置休眠 + 退出 OpenCode 自动停服释放 ~15 GB 显存<br>• **512K 双档位与仪表盘**：日常 64K / 复杂任务 128K 一键切换、常驻上下文占比环 + 实时 `tok/s` 测速条、单模型严格隔离的 `qwen35b` 静默提智 Skills<br>详见 [本地大模型联动手册](https://github.com/Drwho9726/opencode-local-addons/blob/main/docs/INTEGRATION_LOCAL_LLM.md) |
| **[Drwho9726/sensevoice-fast-asr](https://github.com/Drwho9726/sensevoice-fast-asr)** *(可选)* | Python 包 `sherpa-onnx`、`numpy`、`sounddevice` + ~239 MB INT8 模型权重 | 与上述 OpenCode 套件组合，为本地 35B 补齐 **纯 CPU（0 显存）实时灰字语音输入**，绝不与 16GB 显卡上的 Qwen4-35B 抢显存。 |

### 3. 运行单元测试（无需 GPU、模型或外网）

```bash
python -m pip install -r requirements.txt -r requirements-dev.txt
ruff check .
python -m pytest -q
```

---

## 五、 仓库目录结构

```text
qwen4-16gb-512k-steady/
├── 一键启动服务.bat / 一键关闭服务.bat          # Windows 一键启停（CRLF + UTF-8 无 BOM）
├── AGENTS.md / CLAUDE.md                      # AI 助手强制 SOP 与 13 条工程红线
├── README.md / README_EN.md                   # 中英双语总览
├── docs/
│   ├── DOWNLOADS.md                           # 全部外部大文件官方/镜像直链与 SHA256 清单
│   ├── deployment-guide-zh.md                 # 人类零基础部署指南
│   ├── amd-rx9000-tuning-guide-zh.md          # AMD RX 9000 系（RDNA 4）专属调优指南
│   ├── nvidia-rtx50-tuning-guide-zh.md        # NVIDIA RTX 50 系（Blackwell）专属调优指南
│   ├── dependency-replacement-guide-zh.md     # 协议边界、平替寻源与换模型改码清单
│   ├── model-evolution-archive-zh.md          # 三代演进实测对照、中文拒答避坑名单与回溯手册
│   ├── hardware-tuning-report-zh.md           # 参考硬件实测数据（含 200K~1M 曲线与 q8_0 vs nvfp4 对比）
│   ├── model-selection-notes-zh.md            # 早期选型调研归档（附修订注记）
│   ├── legacy-gen2-migration-ai.md            # 历史 Gen 1 -> Gen 2 迁移技术规范（回溯参考）
│   ├── legacy-gen2-migration-zh.md            # 历史 Gen 1 -> Gen 2 人类阅读版（回溯参考）
│   └── SCOPE.md                               # 项目范围、隐私与许可边界声明
├── scripts/
│   ├── launch_polystrata.py                   # Gen 3.6 主力启动器（poly.16 + 512K NVFP4 + 弹性 GPU 视觉 + 停放瘦身）
│   ├── download_model.py                      # 16 线程断点续传 + SHA256 + MTP 去尾维下载器
│   ├── wait_health.py                         # 健康轮询与实时规格摘要（兼容 PolyStrata 与备用网关）
│   ├── check_system.ps1                       # 启动前 Python / CUDA / 显存 / 文件 / 端口体检
│   ├── smoke_test.py                          # API 与生成速度冒烟验收
│   ├── smart_launch.py / cache_proxy.py / cache_manager.py  # 备用 llama.cpp 与可选缓存网关
│   ├── inspect_gguf_header.py / tune_benchmark.py           # 远程 GGUF 头部探测与 A/B 测速
│   └── start_1~4*.bat                         # 512K NVFP4 / 32K q8_0 / 128K q8_0 / 自定义传参快捷脚本
├── examples/quickstart_client.py              # 纯标准库最小客户端示例
├── tests/                                     # 零硬件依赖单元测试与卫生回归检查
├── bin/polystrata/ & bin/llama.cpp/ & bin/ffmpeg/  # 空目录占位（.gitignore 排除二进制）
├── models/ & cache/                           # 空目录占位（模型由用户下载，缓存运行时生成）
└── logs/habit_prompts.txt                     # 通用习惯提示词模板
```

---

## 六、 局限性与许可证

* **平台倾向**：主力启动器 `launch_polystrata.py`、硬件探测与 `.bat` 封装面向 **Windows 10/11 + NVIDIA CUDA 13.x（驱动 ≥ 580）**；AMD RDNA 4 / Linux ROCm 与 NVIDIA Blackwell 调优方案详见 [docs/amd-rx9000-tuning-guide-zh.md](docs/amd-rx9000-tuning-guide-zh.md) 与 [docs/nvidia-rtx50-tuning-guide-zh.md](docs/nvidia-rtx50-tuning-guide-zh.md)；备用缓存网关 `cache_manager.py` / `cache_proxy.py` 为跨平台纯 Python 标准库。
* **不打包外部资产**：模型权重、`PolyStrata` / `llama.cpp` / CUDA 二进制、`FFmpeg`、本机运行缓存与本地备份均不随本仓库分发，请通过 [docs/DOWNLOADS.md](docs/DOWNLOADS.md) 获取并遵守各自上游协议（见 [NOTICE.md](NOTICE.md) 与 [docs/SCOPE.md](docs/SCOPE.md)）。
* **许可证**：本仓库自研脚本、网关代码与文档采用 [MIT + NO CLAUDE License (MITNC-1.0)](LICENSE)（`LicenseRef-MITNC-1.0`）发布；第三方上游组件沿用各自原许可（见 [NOTICE.md](NOTICE.md)）。
