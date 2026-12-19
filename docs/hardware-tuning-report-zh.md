# 参考硬件测试配置与本地大模型优化档案

> **记录日期**：2026-12-14（2026-12-17 增补 Gen 2/3；2026-12-18 增补 Gen 3.1–3.3 512K 全显存 `NVFP4` KV 突破；2026-12-19 增补 `POLYSES1` `nvfp4` 共享前缀防损坏与思考防循环加固）  
> **作用**：归档在参考消费级桌面平台（单张 16GB NVIDIA 显卡 + 8 核桌面 CPU + 32GB DDR5 + NVMe SSD）上的实测显存账本、全量 A/B 吞吐榜单、Gen 3.3 512K 稳速突破细则与被证伪的伪优化方案，供跨机器调优对照（AMD RX 9000 与 NVIDIA RTX 50 专属延伸调优见 [amd-rx9000-tuning-guide-zh.md](amd-rx9000-tuning-guide-zh.md) 与 [nvidia-rtx50-tuning-guide-zh.md](nvidia-rtx50-tuning-guide-zh.md)）。

> **2026-12-18 Gen 3.3 512K 全显存 `NVFP4` KV 突破摘要**：在 Gen 3 基础上叠加 Windows 异步 PLE 预取（`STRATA_QWEN4_PLE_AHEAD=1` + `4M` 热行缓存，比特级零漂移 `+8.4%`）+ 全 248K 无损草稿粗筛（`--draft-screen --draft-cache-boost 4`）+ `--vram-reserve-mib 832`，并将 KV 升级为原生未旋转 **`--ctx 524288 --kv nvfp4 --kv-block-cache 0`**（全显存动态 KV 池，彻底取消 5.3 GiB 锁页内存镜像并全程跑满融合 `STRATA_QSA_V3` Tensor Core 核）。参考 16GB RTX 4060 Ti 实测：空载内存直降 **`-5.95 GiB`** 至 **`9.77–10.27 GiB`**、0K 短代码 **`99.4–118.8 tok/s`**、中文思考 **`129.2 tok/s`**、488K 满载 **`1,759 pp/s` & `76.5–97.6 tok/s`**（`0` 次内存压力、跨 488K 严苛智力测试 **`15/15` 满分**、余显存 `782–910 MiB`），锁定 **`512K`** 为 16GB 单卡的精确物理甜点！
>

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

### 4. Gen 3.1 严格 100% 无损二次挖潜实测（2026-12-18，12 轮受控 A/B + 比特级零漂移验证）

在不触碰主模型权重、不改动路由分布、不压缩 KV 精度的前提下，针对 `strata-poly.exe` 内置的无损选项做 2 阶段受控 A/B（同机同 4 题：`code_greedy` 384 tok、`zh_think_greedy` 512 tok、`chat_temp1` 生产采样 512 tok、`long_prefill` 8,313 tok 预填充 + 256 tok 解码）：

| 测试组 | 核心无损变动 | 代码 (`temp=0`) | 中文思考 (`temp=0`) | 中文生产 (`temp=1.0`) | 8.3K 长文 (`pp / tg`) | 4 项均速 | 实测余显存 / RAM / 专家 | 结论 |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| **`C0_baseline`** | 原 Gen 3 基线 (`1088M` + 106K 词表) | `99.50` | `82.00` | `74.90` | `1,664.9 / 95.40` | **`87.95`** | `1,245M` / `13.39G` / `6,282` | 基线 |
| **`C1_ple_ahead`** | + `STRATA_QWEN4_PLE_AHEAD=1` + `4M` 热行缓存 | `102.50` | `87.20` | **`88.00`** | `1,634.1 / 103.60` | **`95.33` (+8.4%)** | `1,160M` / `13.65G` / `6,282` | ✅ 必开（Windows 默认关闭） |
| **`C2_draft_q4`** | + `--draft-head-q4` + `--draft-cache-boost 4` | `94.60` | `84.30` | `78.10` | `1,671.0 / 98.60` | `88.90` (+1.1%) | `1,167M` / `13.37G` / `6,212` | ❌ 逊于 `draft-screen` |
| **`C3_draft_screen`** | + `--draft-screen` (全 248K) + `boost 4` | `104.70` | `82.40` | `76.10` | `1,623.9 / 96.20` | `89.85` (+2.2%) | `1,243M` / `13.42G` / `6,193` | ✅ 代码草稿命中飙至 80.2% |
| **`C5_leviathan`** | + `--leviathan` (随机拒绝采样) | `91.30` | `76.60` | `69.80` | `1,623.7 / 97.60` | `83.83` (-4.7%) | `1,165M` / `13.39G` / `6,282` | ❌ 证伪淘汰 |
| **`TIE_C_vocab_832`** *(2 轮均值)* | `PLE_AHEAD` + `4M` + 106K 词表 + `boost 4` + `832M` | `104.20` | `87.75` | `83.45` | `1,714.6 / 106.65` | `95.51` (+8.6%) | `936M` / `13.30G` / `6,415` | 亚军 |
| **👑 `TIE_D_screen_832`** *(3 轮均值/峰值)* | **`PLE_AHEAD=1` + `4M` 行缓存 + `--draft-screen` + `boost 4` + `832M`** | **`112.00` (峰 `120.30`)** | **`90.90` (峰 `92.50`)** | **`84.87` (峰 `86.40`)** | **`1,715.5 / 101.40` (峰 `107.30`)** | **`97.29` (+10.6%)** *(加赛 `97.88` +11.3%)* | **`887–971M` / `12.55–13.5G` / `6,338`** | **👑 冠军采用！** |

* **严格无损数学实证**：在 `STRATA_FREEZE_EXPERTS=1 --window 1` 固定 GPU/CPU 专家切分下，`C0_baseline` 与 `STRATA_QWEN4_PLE_AHEAD=1 + STRATA_PLE_CACHE_ROWS=4194304` 在全部 4 题上的完整输出 SHA256 **100% 逐比特一致**（`BIT_IDENTICAL = True`）；`--draft-screen` 与 `--draft-cache-boost 4` 不触碰目标模型 `output.weight` 与任何主层权重，由主模型严格验证回滚，同样 **100% 数学无损**。

### 5. Gen 3.2 上下文扩容极限压测（2026-12-18：`200K` vs `256K` vs `384K` vs `512K`，无损 `q8_0 + bc4096`）

针对 16GB 显存 + 32GB DDR5 平台，采用无损 `q8_0` + `--kv-block-cache 4096` 将每档上下文实测填满至 ~94% 容量并追加 2 轮稳态追问 + 多点大海捞针召回：

| 上下文档位 | 空载 RSS / 余 RAM | 0K 短对话<br>*(代码 / 中文思考)* | 满载 Prefill | 满载 Decode /<br>满载稳态追问 | 大海捞针召回 | 显存专家<br>*(空载 → 满载回收后)* | `host RAM pressure` 表现<br>*(最低系统余内存)* | 工程定级 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| **`200K` (`204,800`)** | `12.55 GiB` / 余 `~11.5G` | `103–120` / `88.8–92.5` | `~1,715+` | — | 满分 | `6,338` | 无压力 | 原基线 |
| **`256K` (`262,144`)** | **`12.76–13.2 GiB`** / 余 `11.44G` | **`108.2` / `91.5 tok/s`** | **`2,004.1` (126K)**<br>**`1,958.5` (246K)** | **`51.7 tok/s`**<br>追问 **`50.0–51.7 tok/s`** | **`2/2 (100%)`** | **`6,339 → 5,871`** | **仅 1 次温和清缓**（最低余 **`4.05 GiB`**，零大熔断） | **`q8_0` 严格无损档甜点** |
| **`384K` (`393,216`)** | `14.21 GiB` / 余 `9.89G` | `114.1` / `89.4 tok/s` | `1,408–1,512` | `53.0 tok/s`<br>追问 `41.7–48.0 tok/s` | **`3/3 (100%)`** | `6,340 → 5,819` | 4 次，370K 跌至 `1.61 GiB` 并触发 1 次 `14.7 GiB` 大熔断 | 需 `nvfp4` 解决 |
| **`512K` (`524,288`)** | `15.72 GiB` / 余 `7.42G` | `102–111` / `84.6–91.0` | `1,280–1,418` | `52.7 tok/s`<br>追问 `36.5–37.8 tok/s` | **`4/4 (100%)`** | `6,331 → 5,711` | 7 次，490K 跌至 **`230 MiB`** 连续 `13–16 GiB` 大熔断 | 需 `nvfp4` 解决 |

### 6. Gen 3.3 全显存 `NVFP4` KV 跨代突破（2026-12-18：`384K / 512K` 末端速度翻倍、内存反降 `5.95 GiB`、`15/15` 长上下文智力满分）

将 `--kv q8_0 --kv-block-cache 4096` 升级为 **`--kv nvfp4 --kv-block-cache 0`**（原生未旋转 `NVFP4-G16`，`576 B/row` 缩小 `47.1%`，全显存动态池运行 `STRATA_QSA_V3` 融合 Tensor Core 核，彻底取消 5.3 GiB 锁页内存镜像与跨 PCIe 冷 KV 往返），同机严苛 14/15 分制长上下文智力与速度横评实测如下：

| 配置 | 空载 RSS / 专家 | 0K 代码 / 思考 | 361K–488K 满载 Prefill / Decode | 满载稳态追问 / 2048-tok 深度思考排 Bug | 满载 RAM / 最低余 RAM | 内存压力次数 | 严苛长上下文智力得分 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `384K q8_0 + bc4096` | `14.21G` / `6,340` | `115.2` / `137.0` | `1,517 pp` / `43.9 tg` | `47.6` / `55.7 tok/s` | `19.10G` / `3.0G` | 4 次 | 同等打平 |
| `384K nvfp4 + bc8192` | `12.10G` / `6,340` | `109.0` / `133.6` | `1,917 pp` / `52.4 tg` | `51.2` / `60.6 tok/s` | `15.52G` / `8.82G` | 0 次 | 同等打平 |
| `384K nvfp4 + bc0` *(全显存)* | `9.73G` / `6,376` | `110.6` / `122–132` | `1,891 pp` / **`101.8–103.5 tg`** | **`86.3–96.0`** / **`85.6–87.6 tok/s`** | `13.91G` / `10.37G` | **0 次** | **`14 / 14 (100%)`** |
| **👑 `512K nvfp4 + bc0`（现役默认）** | **`9.77G` / `6,373`** | **`118.8` / `129.2`** | **`1,759 pp` / `97.6 tg`** *(487K!)* | **`85.5`** / **`75.8–78.8 tok/s`** *(488K!)* | **`15.45G` / 余 `8.98G`** | **0 次** | **`15 / 15 (100%)`** |
| `1M nvfp4 + bc0` *(极限实测 `966K`)* | `9.83G` / `6,367` | `115.2` / — | `1,434 pp` / `40.9 tg` *(966K)* | `37.5 tok/s` *(966K 追问；注：250K–490K 段会掉至 `46.9–60.6`)* | `17.65G` / 余 `5.59G` | 4 次温和清缓（最低余 `3.90G`） | `10 / 11` *(4/4 大海捞针 & V1→V3 全对，无思考多算一次 10% 附加费)* |

* **一键生产验收（`512K + nvfp4` 默认）**：`一键启动服务.bat` 冷启 **`21.9 s`** 就绪（引擎加载 `19.2 s`），`/health` 确认 `max_context = 524288, images = True`；多模态视觉 `strata-vision.exe`（CPU 27 层）**`2.54 s`** 准确识图；原生 Anthropic `/v1/messages` **`0.25 s`** 响应；冷启首轮 `smoke_test.py` **`99.40 tok/s`**；运行中余显存 **`782–855 MiB`**、进程内存 **`10.27 GiB`**。
* **2026-12-19 稳定性加固**：`scripts/launch_polystrata.py` 在 `--kv nvfp4` 下默认保持 `--shared-prefix-mib 1024` 纯内存复用、自动关闭 `--shared-prefix-dir` 落盘以规避 PolyStrata `POLYSES1` 读盘损坏 Bug（支持 `--shared-prefix-disk` 按需开启，`q8_0` 等格式照常落盘）；同时默认启用 PolyStrata 原生 `reasoning_loop_recovery: "wrap"`、`reasoning_close_retry: True` 与 `degenerate_loop_guard: True`（并支持 `--reasoning-loop-recovery wrap|recover|stop|off` 与可选全局 `--reasoning-budget`，默认 `0` 不截断）。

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
