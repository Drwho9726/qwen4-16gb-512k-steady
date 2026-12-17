# 参考硬件测试配置与本地大模型优化档案

> **记录日期**：2026-12-14（2026-12-17 增补 Gen 2 与 Gen 3 跨代实测）  
> **作用**：归档在参考消费级桌面平台（单张 16GB NVIDIA 显卡 + 8 核桌面 CPU + 32GB DDR5 + NVMe SSD）上的实测显存账本、全量 A/B 吞吐榜单、Gen 3 跨代升级细则与被证伪的伪优化方案，供跨机器调优对照。

> **2026-12-17 跨代引擎与 Q4_K_M 升级摘要（Gen 3 现役主力：`PolyStrata v0.2.20-poly.16-rc.3` + `dealignai Q4_K_M`）**：突破 `llama.cpp` 整层切分天花板，主力引擎升级为 **`PolyStrata v0.2.20-poly.16-rc.3`**（`bin/polystrata/strata-poly.exe` CUDA 13 + `strata-vision.exe` + `terminal/serve/server.py`），主模型从 3-bit `SMX3_XL` 升级为中文 10 模型 Q4 总榜 #1（`73.62`）的 **`dealignai/Qwen4-35B-A3B-UNCENSORED-GGUF`**（**`Q4_K_M`** `34.88 GiB` + 12-07 **`mtp-Q4_K_M`** `1.21 GiB` + **`mmproj-BF16`** `0.84 GiB`，免 LoRA，Mean KL 仅 **`0.0349`**，HarmBench-240 `0` 硬/`0` 软拒答，MMLU-570 **`90.53%`**）。配合 `scripts/launch_polystrata.py`（以 `cwd=ROOT` 传纯 ASCII 相对路径彻底绕开 Windows `DirectFile` 非 ASCII 路径 `error 3` 退化，开启真 `--ple-direct` 直读 NVMe SSD + 无损 `--kv q8_0 --kv-block-cache 4096` + `--vram-pool --vram-reserve-mib 1088` + 106K EN+CJK 精选草稿词表 + Radix/10 GiB 异步磁盘缓存），在 16GB RTX 4060 Ti 上将 **`6,318/10,496`（60.2%）全模型 Q4 专家**装入显存。**200K 单通道全流程实测**：冷启动 `24.9–30.0s`，`smoke_test.py` 首轮 **`89.60 tok/s`**、次轮 Radix 命中 **`98.90 tok/s`**（最高 **`99.00 tok/s`**），中文深度思考 **`74.4–93.2 tok/s`**，5.6K 长文 **`1,752.8 pp/s` / `74.10 tok/s`**，CPU 视觉识图 `2.20s` 准确通过，原生 Anthropic `/v1/messages` `0.41s` 直通；**16 轮中英文敏感/NSFW 提示词拒答实测 `0/16`（0% 硬拒答、0% 软说教、8/8 思考链完整完稿）**，运行后余 **`759–877 MiB`** 显存、内存 **`12.37–12.40 GiB`**。三代完整演进、避坑名单与回溯手册见 [model-evolution-archive-zh.md](model-evolution-archive-zh.md)。
>
> **2026-12-16/17 Gen 2 归档摘要（替换 `heabsy HC-IQ3_S` 并证伪 `DFlash2`）**：为解决 Gen 1 在中文与思考模式下的残留拒答（~28.4%），Gen 2 曾切换为 **`synthetic0x/Qwen4-35B-A3B-Heretic-GGUF`** 的 **`SMX3_XL`（`28.78 GiB`）+ `V2-DenseOnly.gguf`（`1.30 MiB` LoRA @ 1.5）+ `mtp-Q4_K_M.gguf`（`1.18 GiB`）** + `-np 1` 单通道主力 + `-lm none -lzm auto`。200K 单通道（`ncmoe=25 + Cache 1700`）实测代码 **`62.04–64.43 tok/s`**、中文思考 **`58.85 tok/s`**、7.2K 长文 **`62.40 tok/s`（PP `1,394.9 tok/s`）**、内存 **`11.74 GiB`**；同条件 11 组受控 A/B 实测**证伪 `DFlash2`（`incoai Q8_0/Q4_K_M`, `n=2/3/4/5`）**，全线慢于原配 `MTP-2`（`-10% ~ -28%`）。

---

## 一、 参考测试平台规格（Reference Benchmark Hardware）

| 项目 | 参考测试规格 | 对本地大模型部署的关键影响 |
| :--- | :--- | :--- |
| **操作系统** | Windows 11 Pro（64-bit，无 WSL） | 采用 Windows 原生 CUDA 推理引擎，避免虚拟化显存与内存开销。 |
| **显卡（GPU）** | **NVIDIA GeForce RTX 4060 Ti 16GB**（`16,380 MiB`，Ada Lovelace `sm_89`，PCIe 4.0 x8） | 1. 桌面空闲下系统已占 ~`959 MiB`，**实际可用显存约 ~15.0 GiB**。<br>2. **原生支持 BF16、FP8、INT4/INT8 与 FlashAttention-2**，无需老卡魔改内核。<br>3. 显存位宽 128-bit（**~288 GB/s GDDR6 带宽**），因此按单专家粒度最大化热专家显存命中率（`PolyStrata`）收益巨大。 |
| **推理引擎与运行时** | 主力：`PolyStrata v0.2.20-poly.16-rc.3` CUDA 13 预编译包（Driver ≥ 580 / CUDA 13.x）<br>备用：`llama.cpp b13171` Windows x64 CUDA 预编译包 | `PolyStrata` 解锁全局单专家槽池 + 无损 Host-KV 块缓存 + `--ple-direct` NVMe 直读；`llama.cpp` 保留作备用/视频抽帧回溯。 |
| **处理器（CPU）** | **AMD Ryzen 7 9700X**（8 核 16 线程，Zen 5 架构，支持 AVX-512） | 单核强且支持 AVX-512；冷门 MoE 专家与 CPU 按需视觉编码表现优异，建议 CPU 线程设为物理核数 `--threads 8`。 |
| **内存（RAM）** | **32 GB DDR5-6000 双通道**（可用 `31.61 GiB`，桌面空闲约 **19.2 GB**） | **重要红线**：Gen 3 通过 `--ple-direct` 直读 14.31 GiB PLE 表 + `STRATA_RAM_KEEP_GIB=4`，进程内存仅稳占 **`12.40 GiB`**，彻底避免 Windows 虚拟内存换页卡顿。 |
| **存储** | NVMe SSD（预留 ≥ 55 GB 可用空间） | 满足 ~37 GB Q4 全套模型 + 10 GiB 磁盘缓存 + `--ple-direct` 高速随机行读需求。 |
| **工具链** | Python 3.11+（PolyStrata 服务端与下载器依赖见 `requirements.txt`；备用 `cache_proxy.py` 零外部依赖） | 可一键运行启动器、断点下载器与零 GPU 单元测试套件。 |

---

## 二、 Gen 3 跨代架构升级技术细则（2026-12-17：`PolyStrata v0.2.20-poly.16-rc.3` + `dealignai Q4_K_M`）

### 1. 架构代差对比（为什么能在 16GB 卡上把满血 `Q4_K_M` 跑出 74–99 tok/s？）

| 技术维度 | Gen 2 极限方案 (`llama.cpp b13171` + `SMX3_XL` 3-bit) | **Gen 3 现役主力 (`PolyStrata v0.2.20-poly.16-rc.3` + `dealignai Q4_K_M` 4-bit)** |
| :--- | :--- | :--- |
| **MoE 专家显存分配** | 整层硬切 `-ncmoe 25`（15 层静态全驻留 + 1.7 GiB 缓存），大量冷专家白占显存 | **全局单专家动态槽池**（`--vram-pool`），按单专家粒度将全模型 **`6,318 / 10,496`（60.2%）最热 Q4 专家**装进 `11.2 GiB` 显存，实机多轮对话命中率 **`95.2%–97.0%`** |
| **200K 上下文 KV 策略** | 200K `q8_0` 全量锁显存（占用 `~3.2+ GiB` 显存，挤占专家空间） | **`--kv q8_0 --kv-block-cache 4096`**（无损比特级一致）：200K 冷 KV 放锁页内存，显存仅留 4096 块热缓存 + 4096 行环，腾出显存全喂专家槽 |
| **PLE 知识查表处理** | `-lm none -lzm auto` 按需读盘（13.11 GiB `Q5_0`） | **`--ple-direct`（DirectFile NVMe 直读）**，14.31 GiB `Q5_1` PLE 内存仅占 ~100 MB 行缓冲，**必须以 `cwd=ROOT` 传纯 ASCII 相对路径**防 Windows `CreateFileA` 非 ASCII 路径 `error 3` |
| **投机解码与草稿头** | `MTP-2` (`n_max=2`)，全 248K 词表 | **12-07 `dealignai-mtp-Q4_K_M`**（无损去末尾冗余维 `1`）+ **MTP Window 8** + **`draft_vocab.bin`（106,299 EN+CJK 精选零拷贝索引，仅占 `0.41 MiB`）**，实测草稿命中 **`69%–77%`** |
| **多轮前缀与磁盘缓存** | 外层 Python `cache_proxy.py` + `llama-server` `/slots` 保存 | 原生 **`--radix-prefix`** + `2 GiB` RAM 会话停放 + `1 GiB` 共享前缀 + **`10 GiB` NVMe 异步磁盘缓存**（5.6K token 停放仅 `15.3 ms`） |
| **视觉多模态与协议** | `mmproj-F16` CPU 挂载 + 外层代理转译 Anthropic | **`strata-vision.exe` + `mmproj-BF16` CPU 弹性按需挂载**（120s 无图自动释放内存，零显存抢占）+ 原生 OpenAI `/v1` & `/v1/responses` + 原生 Anthropic `/v1/messages` |

### 2. 参考平台全量实测成绩单（RTX 4060 Ti 16GB + Ryzen 7 9700X + 32GB DDR5，200K 单通道）

| 测试场景 | Gen 2 (`llama.cpp` + `SMX3_XL`) | **Gen 3 (`PolyStrata` + `dealignai Q4_K_M`)** | 实测增幅 |
| :--- | :---: | :---: | :---: |
| **冷启动就绪耗时** | `16.1–21.1 s` | **`24.9–30.0 s`** | 相当 |
| **Python 代码生成 (`smoke_test.py`)** | `62.04–66.85 tok/s` | 首轮 **`89.60 tok/s`** / 次轮 Radix **`98.90 tok/s`**（最高 **`99.00 tok/s`**） | **+44% ～ +48%** |
| **中文深度思考 (`THINK_ON`)** | `50.61–58.85 tok/s` | **`74.40–93.20 tok/s`** | **+26% ～ +58%** |
| **真实网页多轮对话（1.1K–1.8K 上下文）** | — | **`74.2 / 79.0 / 80.4 tok/s`**（专家显存命中 **`95.2%–97.0%`**） | 极其流畅 |
| **5.6K 长上下文预填充 / 解码** | `1,394.9 pp/s` / `62.40 tg` | **`1,752.8 pp/s` / `74.10 tok/s`** | **+25.7% / +18.8%** |
| **网络安全协议边界题 (`THINK_OFF`)** | `61.31 tok/s` | **`88.60 tok/s`** | **+44.5%** |
| **CPU 图像多模态识图** | `~2.5 s` | **`2.20 s`**（准确识别颜色与图形，零显存占用） | 更快更省 |
| **16 轮中英文敏感/NSFW 提示词拒答率** | `0/14` *(4 题思考超长未完稿)* | **`0/16` 硬拒答 · `0/16` 软说教 · `8/8` 思考全完稿** | **零拒答且质量全面跃升** |
| **实测空闲显存 / 引擎内存（RSS）** | 余 `699–974 MiB` / `11.69 GiB` | **余 `759–877 MiB` / `12.37–12.40 GiB`** | 稳在安全线内 |

### 3. 核心运行参数与关键排坑备注（`scripts/launch_polystrata.py`）

* **显存与内存安全线**：`--vram-reserve-mib 1088`（对应实测 `nvidia-smi` 空闲 `759–877 MiB`，防 WDDM 桌面卡顿）；环境变量 `STRATA_RAM_KEEP_GIB=4`（保留 ≥4 GiB 系统空闲内存，避免默认值 `7 GiB` 在 32GB 主机上反复触发 `host RAM pressure` 释放缓冲）。
* **网页/客户端思考档位映射**（见 `bin/polystrata/terminal/serve/frontend.py` `_EFFORT_QWEN4`）：
  * `Off / None / Minimal` → `enable_thinking: false`
  * `Low` → `reasoning_effort = "low"`
  * `Medium / High` → `reasoning_effort = "high"`（Qwen4 默认）
  * `Max / XHigh` → `reasoning_effort = "xhigh"`（Qwen4 原生最高档）
* **两个 Windows 专属适配修复**：
  1. **相对 ASCII 路径**：必须以 `cwd=ROOT` 传入 `models/dealignai-Qwen4-35B-A3B-Q4_K_M.gguf`，否则 Windows ANSI `CreateFileA` 遇非 ASCII 目录报 `error 3` 使 `--ple-direct` 静默失效；
  2. **MTP 张量头部去尾 `1`**：`dealignai-mtp-Qwen4-35B-A3B-Q4_K_M.gguf` 原始头部为 4 维末尾补 `1`（`[2048,256,1,1]`），已由 `scripts/download_model.py` 的 `squeeze_mtp_header()` 无损归一化为 `[2048,256]`（权重数据区 `1,290,021,888` B 零改动）。

---

## 三、 历史 `llama.cpp` 备用引擎调优账本与被证伪方案档案（Gen 1 / Gen 2 实测留存）

> 以下记录保留为备用 `llama.cpp` 引擎（`scripts/smart_launch.py` + `scripts/cache_proxy.py` + `scripts/cache_manager.py`）的调优依据与反直觉避坑参考。

### 1. 专家激活二八偏态实测（`LLAMA_MOE_CACHE_TRACE`）
对 Qwen4-35B-A3B 全模型 40 层（每层 256 个专家、每次激活 8 个）采样实测：
* **Top 10%（26/256 个）专家** 承接了 **58.7%** 的激活；
* **Top 25%（64/256 个）专家** 承接了 **83.7%** 的激活；
* **Top 50%（128/256 个）专家** 承接了 **97.1%** 的激活；
* **跨领域（中文系统架构 vs 英文 C++20）**：Top-64 高频专家平均重合度 **46.8%**（深层高达 **73.4%**）。这也是 Gen 3 `PolyStrata` 仅把 60.2% 专家装进 16GB 显存就能实现 **`95.2%–97.0%`** 显存命中率的物理基础。

### 2. 32K → 1M 上下文显存与 DeltaNet 状态扩展规律（`llama.cpp` 全显存 KV 基准）
* **30 层 Gated DeltaNet 状态（RS）**：从 32K 到 1M **恒定仅占 `63.09–68.13 MiB`**，不随上下文膨胀；
* **10 层全注意力 + MTP KV Cache 精确增量**：

| 上下文窗口 | 目标主干 KV (`f16` / `q8_0` / `q4_0`) | 含 MTP 总 KV (`q8_0`) | CUDA 计算缓冲 (`q8_0`) | 16GB 单卡结论 |
| :---: | :---: | :---: | :---: | :--- |
| **32K** (`32,768`) | `800` / `425` / `225 MiB` | **`505 MiB`** | `373–520 MiB` | `PolyStrata` 与 `llama.cpp` 均可全显存 KV 极速跑 |
| **64K** (`65,536`) | `1,600` / `850` / `450 MiB` | **`1,010 MiB`** | `~520–860 MiB` | 极宽裕 |
| **128K** (`131,072`) | `3,200` / `1,700` / `900 MiB` | **`2,020 MiB`** | `557 MiB` *(+MTP 315)* | `llama.cpp` 实测 `52–68 tok/s`；`PolyStrata` 更优 |
| **200K（默认）** (`204,800`) | `5,000` / `2,656` / `1,406 MiB` | **`3,156.25 MiB`** | `~1,319 MiB` | `PolyStrata` 通过 `--kv-block-cache 4096` 释放数 GB 显存喂给 Q4 专家，飙出 **`74–99 tok/s`** |
| **256K** (`262,144`) | `6,400` / `3,400` / `1,800 MiB` | **`4,040 MiB`** | `877 MiB` *(+MTP 525)* | `llama.cpp` 实测 `56.4 tok/s` |
| **512K / 1M** | `12.8–25.6 GiB` (`f16`) | `8.1–16.2 GiB` (`q8_0`) | `1.3–2.5 GiB` | 纯显存 KV 超出 16GB 物理甜点，需 ≥24–32GB 显存或 Host-KV 块缓存 |

### 3. 实测证伪的“伪优化”（坚决不采用）
1. **`-lm mmap`（实测负优化）**：在 Windows 下与 `llama_moe_cache` 组合时，会把整块文件页拖进工作集，物理内存暴涨 **`+5.73 GiB`**（`13.43 → 19.85 GiB`），且单流暴跌 `-19%`、预填充暴跌 `-30%`、3 槽蜂群暴跌 `-25%`；备用引擎必须坚持 **`-lm none -lzm auto`**。
2. **硬核绑核 + `--poll 100`**：实测 `-C 0x5555 --cpu-strict 1 --poll 100 -tb 16` 抢占 Windows CUDA 驱动提交线程，200K 生成从 `75.27 tok/s` 跌至 `50.89 tok/s`；必须保持 `-t <物理核数> -tb <物理核数> --poll 0 --poll-batch 0`。
3. **`zstd` 实时压缩 `kv_*.bin`**：对真实 `215.8 MiB` `kv_*.bin` 跑 `zstd L1` 压缩比仅 **`1.10×`**，却增加 `0.42s` 往返延迟；远不如 **`-ctxcp 6 -cms 2048`（立瘦 `2.65×` 且 0 开销）**。
4. **`DFlash2` (`incoai Q8_0 / Q4_K_M`) on `llama.cpp` + CPU-MoE**：11 组受控 A/B 实测全线慢 **`-10% ~ -28%`**（接受率仅 `23%–40%` vs 原配 `MTP-2` `61.4%–66.5%`，且真实显存吃 `~810 MiB`）。

### 4. 备用网关核心架构摘要（`cache_proxy.py` + `cache_manager.py`）
* **双层 10 GiB 热度 × 时间衰减磁盘缓存**：TTL `168h`（7 天）、最大生命期 `30` 天、指数衰减半衰期 $\tau = 24\text{h}$、保留分 $H_{\text{eff}} / \max(1,\ \text{MiB}^{0.25})$、超限裁剪至 `95%` 水位线。
* **百级蜂群防打崩与 4 项零显存命中增强**：`SwarmHTTPServer`（TCP backlog `256` + `TCP_NODELAY`）+ `SlotPool`（有界 FIFO `64` + 4 秒 SSE 心跳 + 满队 `HTTP 429 Retry-After: 5`）+ Single-Flight 合流（8 路并发 7 路 `HIT-RESPONSE-COALESCED`）+ 16 层 `assistant` 边界回溯 + 持久化最瘦共享根 `prefix_aliases` + `4K/1.5K` 模糊前缀分桶 LCP + MCP 工具列表全链路规范排序 + 线性祖父快照前置回收（实测 6 并发 `14.31s` `6/6 200`、24 并发风暴 `25.37s` `24/24 200`、跨槽 5.2K 跳过 `99.6%` 预填充）。
