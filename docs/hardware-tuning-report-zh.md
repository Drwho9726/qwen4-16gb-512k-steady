# 参考硬件测试配置与本地大模型优化档案

> **记录日期**：2026-12-14  
> **作用**：归档在参考消费级桌面平台（单张 16GB NVIDIA 显卡 + 8 核桌面 CPU + 32GB DDR5 + NVMe SSD）上的实测显存账本、全量 A/B 吞吐榜单、蜂群压测结果与被证伪的伪优化方案，供跨机器调优对照。

---

## 一、 参考测试平台规格（Reference Benchmark Hardware）

| 项目 | 参考测试规格 | 对本地大模型部署的关键影响 |
| :--- | :--- | :--- |
| **操作系统** | Windows 11 Pro（64-bit，无 WSL） | 采用 Windows 原生 CUDA 版 `llama.cpp`，避免虚拟化显存与内存开销。 |
| **显卡（GPU）** | **NVIDIA GeForce RTX 4060 Ti 16GB**（`16,380 MiB`，Ada Lovelace `sm_89`，PCIe 4.0 x8） | 1. 桌面空闲下系统已占 ~`959 MiB`，**实际可用显存约 ~15.0 GiB**。<br>2. **原生支持 BF16、FP8、INT4/INT8 与 FlashAttention-2**，无需老卡魔改内核。<br>3. 显存位宽 128-bit（**~288 GB/s GDDR6 带宽**），需谨慎平衡显存常驻层数与 CPU 分流比例。 |
| **推理引擎与运行时** | `llama.cpp b13171` Windows x64 CUDA 预编译包 + CUDA 13.x 驱动运行时 | 支持 `llama_moe_cache` 动态热点专家缓存、`-kvu` 统一 KV 池、`-ctxcp` 检查点瘦身与内嵌 MTP-2 投机解码。 |
| **处理器（CPU）** | **AMD Ryzen 7 9700X**（8 核 16 线程，Zen 5 架构，支持 AVX-512） | 单核强且支持 AVX-512；当冷门 MoE 专家与 PLE 查表放在系统内存时表现优异，推荐 CPU 线程数设为物理核数 `-t 8 -tb 8`。 |
| **内存（RAM）** | **32 GB DDR5-6000 双通道**（可用 `31.61 GiB`，测试桌面空闲可用约 **19.2 GB**） | **重要红线**：桌面与应用已占约 12 GB；部署 `Qwen4-35B-A3B` 时应优先选 **`HC-` 紧凑版（查表仅 ~5.8 GB）**，防止触发 Windows 虚拟内存（pagefile）换页导致速度暴跌。 |
| **存储** | NVMe SSD（预留 ≥ 40 GB 可用空间） | 满足 22.6 GB 权重 + 10 GiB 磁盘缓存池高速落盘与恢复需求。 |
| **工具链** | Python 3.11+（运行时零第三方依赖） | 纯标准库运行 `smart_launch.py`、`cache_proxy.py` 与 `cache_manager.py`。 |

---

## 二、 针对 16GB 显存单卡的专属优化策略（以 `heabsy/Qwen4-35B-A3B-Uncensored-GGUF` 为例）

### 1. 为什么不能照搬“V100 16GB 演示”？
* **不需要 Volta 魔改**：`1Cat-vLLM`、`NInfer-volta`、`Strata-V100` 是为了绕开老卡无 BF16/FP8/FA2 的限制。RTX 4060 Ti 为 Ada 架构，原生支持 **FlashAttention-2（`-fa on`）** 与 **KV Cache 量化**，直接用主流 Windows 原生 **`llama.cpp` CUDA 版**更稳、兼容性最好。
* **带宽与内存决定选型边界**：128-bit 显卡带宽约 ~288 GB/s（约 V100 HBM2 的 1/3），且主机总内存为 32 GB（空闲约 19.2 GB）。优化核心目标是：**尽量把热计算与高频 MoE 专家留在 ~15 GB 显存内，且用 `HC-` 版把系统内存占用锁死在安全线以内。**

### 2. 三档推荐量化与取舍（均基于 `heabsy` 仓库）

> **实测 GGUF 张量精准拆解（`Qwen4-35B-A3B-Uncensored-HC-IQ3_S.gguf`，共 23,378,656,160 字节 / 21.77 GiB，912 个张量）：**
> * **PLE / N-gram 哈希查表（`per_layer_token_embd.weight`）**：**5,493.3 MiB**（5.36 GiB / 5.76 GB）→ 必放系统内存
> * **常驻非专家主干**（`token_embd` + `output` 1034.9 MiB + 40 层 `attn/DeltaNet/shared_exps` 1923.1 MiB）：**2,958.0 MiB**（2.89 GiB）
> * **40 个主层路由专家（`blk.00`..`blk.39` `ffn_*_exps`）**：每层精确 **332.0 MiB**，40 层合计 **13,280.0 MiB**（12.97 GiB）
> * **内嵌 MTP 预测层（`blk.40`，`nextn_predict_layers = 1`）**：**554.8 MiB**（`non_exp` 56.8 MiB + `routed_exp` 498.0 MiB）
> * **去掉 PLE 后的核心总重**：**16.40 GiB**（不含 `blk.40` 为 **15.86 GiB**）→ 物理上比 16GB 显卡空闲显存（~15.0 GiB）多出 ~1.4–2.5 GiB（含 KV Cache）。后续通过 **`HC-IQ3_XS`（核心 `15.38 GiB`）/ `HC-IQ3_XXS`（核心 `14.85 GiB`）/ `HC-IQ2_XL`（`14.13 GiB`）/ `HC-IQ2_M`（`13.11 GiB`）** 的远程 GGUF 头部实测对比发现：真正能零溢出纯塞 15GB 显存且留够 KV 的只有 `HC-IQ2_M`，但它会把 KL 散度恶化 2 倍以上（`0.0434 -> 0.0910`）；而保持 **`HC-IQ3_S`** 满血精度，配合正确的 **`llama_moe_cache` + `CPU-Share 0.85` 混合调度**，在 32K 下实测达到 **`79.7–83.1 tok/s`**！

#### 更小量化档位的实际张量拆解与“纯塞显存”取舍实测

| 模型文件 | 总大小 | PLE 查表 *(RAM)* | **核心总量 *(不含 PLE, 含 blk.40)*** | 损失 (`KL` / `Top-1`) | 16GB 显存实操结论 |
| :--- | :---: | :---: | :---: | :---: | :--- |
| **`HC-IQ3_S`** *(推荐默认)* | `21.77 GiB` | `5.36 GiB` | **`16.40 GiB`** (`+0.54 GiB` MTP) | **`0.0434` / `93.68%`** | **综合最优满血甜点**：不降智力，靠动态热点缓存跑 **`79.7–83.1 tok/s`** |
| `HC-IQ3_XS` | `20.76 GiB` | `5.36 GiB` | `15.38 GiB` | `0.0513` / `93.20%` | 加上 32K KV/计算（~1.1 GiB）后仍超 15.6 GiB，无法零溢出 |
| `HC-IQ3_XXS` | `20.22 GiB` | `5.36 GiB` | `14.85 GiB` | `0.0580` / `92.58%` | 加上 KV/计算 ~15.9 GiB，仍差 ~0.3–0.8 GiB（除非踢掉 MTP 或 `token_embd`） |
| `HC-IQ2_XL` | `19.51 GiB` | `5.36 GiB` | `14.13 GiB` | `0.0694` / `91.98%` | 仅极限净桌面无他用时勉强进 15.3 GiB，2-bit 精度滑坡较明显 |
| `HC-IQ2_M` | `18.49 GiB` | `5.36 GiB` | `13.11 GiB` | `0.0910` / `90.79%` | 可纯显存常驻，但 `KL` 翻倍、Top-1 掉 ~3%，不建议为了纯塞牺牲智力 |

| 优先级 / 场景 | 推荐文件 | 总大小 / 查表内存 | 损失数据<br>*(KL / Top-1)* | 16GB + 32GB 适配解析 |
| :--- | :--- | :---: | :---: | :--- |
| **首选甜点**<br>*(智力 + 速度 + 32GB 内存安全平衡)* | **`HC-IQ3_S`**<br>*(或 **`HC-IQ3_XS`**)* | `23.4 GB` / `~5.8 GB`<br>*(`22.3 GB` / `~5.8 GB`)* | `KL 0.0434` / `93.68%`<br>*(`0.0513` / `93.20%`)* | **最贴合 16GB + 32GB 平台**：5.8 GB 查表放内存后宽裕；通过 `-ncmoe` 与动态热点缓存分流冷专家，保住较好智力与流畅速度。 |
| **极致保真**<br>*(写复杂代码/推理为主，可接受稍慢)* | **`HC-IQ4_XS`**<br>*(或 **`HC-Q4_K_M`**)* | `26.6 GB` / `~5.8 GB`<br>*(`29.0 GB` / `~5.8 GB`)* | `KL 0.0266` / `95.20%`<br>*(`0.0233` / `95.45%`)* | 比标准版 `Q4_K_M`（占 11.5 GB 查表内存）安全得多，避免撑爆 32GB 内存；约需把 6–9 GB 专家层通过 `-ncmoe` 分流到内存。 |
| **极速纯显存**<br>*(优先求快，普通日常/轻聊)* | **`HC-IQ2_M`**<br>*(或 **`HC-IQ2_XL`**)* | `19.8 GB` / `~5.8 GB`<br>*(`20.9 GB` / `~5.8 GB`)* | `KL 0.0910` / `90.79%`<br>*(`0.0694` / `91.98%`)* | `HC-IQ2_M` 核心约 14.0 GB，能零专家溢出进 15 GB 可用显存，但 2-bit 精度损失明显。 |

> **避坑提醒**：32GB 内存主机**不要下载不带 `HC-` 的标准 `Q4_K_M`（34.7 GB）或 `Q5_K_M`（38.1 GB）**——它们仅查表就要占 11.5 GB 内存，再加上 8–12 GB 无法进 16GB 显存的溢出专家，合计接近 20–23 GB 内存，极易触发系统虚拟内存卡顿。

---

### 3. 参考平台实测最优 Windows 原生 `llama.cpp` 满血混合调度与 83+ tok/s 突破

经对参考硬件链路（**PCIe 4.0 x8** + **高性能电源方案** + **Ryzen 7 9700X Zen 5 AVX-512** + **32GB DDR5-6000**）及 `HC-IQ3_S.gguf`（内部混合精度：注意力与共享专家保留 `Q8_0`，`down_exps` 为 `IQ4_XS`，`gate/up_exps` 为 `IQ3_XXS`，仅 PLE 为 `Q2_0`）进行多轮受控 A/B 实测，确认以下结论：

#### （1）满血原则（零思考阉割）
* 全面移除 `--reasoning-budget` 上限与 `--no-reasoning-preserve`，保持模型原生 `preserve_reasoning = true` 与无限制深度思考，绝不因追求少吐 token 而截断思考链或影响复杂多轮推理质量。

#### （2）真实专家偏态统计与 `llama_moe_cache` + `CPU-Share` 突破 `83.1 tok/s`
* 利用内置 `LLAMA_MOE_CACHE_TRACE` 对全模型 40 层（每层 256 个专家、每次激活 8 个）采样实测发现，`Qwen4-35B-A3B` 存在显著的**专家激活二八效应**：
  * **Top 10%（26/256 个）专家** 承接了 **58.7%** 的激活；
  * **Top 25%（64/256 个）专家** 承接了 **83.7%** 的激活；
  * **Top 50%（128/256 个）专家** 承接了 **97.1%** 的激活！
  * **跨领域测试（中文系统架构 vs 英文 C++20）**：Top-64 高频专家在不同语言/任务间平均仍有 **46.8%** 重合度（部分层高达 **73.4%**），而深层（第 19/24/30–38 层）偏态比浅层更集中。
* **为什么正确配比后动态缓存反超静态切层冲上 `83.1 tok/s`？**
  1. 早期误用 `-lm mmap` + `cpu-share 0.20` 且显存撞进 `16,016 MiB` WDDM 悬崖；
  2. 切换为 `-lm none` + `GGML_CUDA_FORCE_MMQ=1` + 留出 `>550 MiB` 安全显存余量后：
     * **`-ncmoe 16 --moe-cache-mib 1800 --moe-cache-cpu-share 0.85`**：仅留 24 层全驻留 GPU，把 16 层中的高频专家（~1.30 MiB/个）动态装入 `1800 MiB` 显存缓存池（命中率 **76.6%–84.5%**），剩下的冷门未命中 **85% 交给闲置 CPU 在内存中就地并发算完**，绕开 PCIe 4.0 x8 上传拥堵！实测 **`79.7–83.1 tok/s`**，且显存仍空余 **`1,322–1,323 MiB`**；
     * **`-ncmoe 18 --moe-cache-mib 3100 --moe-cache-cpu-share 0.85`**：缓存池扩大到 `3100 MiB`，命中率达 **`86.17%–88.04%`**，实测 **`78.1–82.7 tok/s`**、长预填充 **`1,411–1,445 tok/s`**；
     * 若开启纯图内查询 `--moe-cache-cpu-share 0.0` + `LLAMA_MOE_CACHE_IN_GRAPH=1`（`-ncmoe 16 --moe-cache-mib 2500`）：命中率达 **`89.48%`**，实测 **`80.7 tok/s`**；
     * 带 MoE Cache 时 **`-b 2048 -ub 1024`** 综合最快；纯静态 `-ncmoe 9` 配 `-ub 2048` 预填充可达 **`1,799.8 tok/s`**；
     * 尝试用 `-ot` 逆向单把深层送入缓存虽让命中率升到 `93.42%`，但破坏 GPU 连续层分组导致大批量预填充反降至 `1,138–1,248 tok/s`，因此**保持连续 `-ncmoe` 切层综合最优**。

#### （3）32K → 1M 上下文显存与状态扩展规律实测（`HC-IQ3_S`）

得益于 Qwen4 **30 层 Gated DeltaNet 线性循环 + 仅 10 层全注意力（`head_kv=2, dim=256`）+ Indexer** 混合结构，上下文增长极其节省：
* **30 层 Gated DeltaNet 状态（RS）**：从 32K 到 1,048,576 (1M) **恒定仅占 `63.09–68.13 MiB`**，完全不随上下文膨胀！
* **KV Cache 精确增量**（含 `blk.40` MTP 1 层草稿 KV 的总计）：

| 上下文窗口 | 目标主干 KV (`f16` / `q8_0` / `q4_0`) | 含 MTP 总 KV (`q8_0`) | CUDA 计算缓冲 (`q8_0`) | `HC-IQ3_S` 16GB 参考平台适配与实测表现 |
| :---: | :---: | :---: | :---: | :--- |
| **32K** (`32,768`) | `800` / `425` / `225 MiB` | **`505 MiB`** | `373–520 MiB` | `-ncmoe 16 + Cache 1800`：**`79.7–83.1 tok/s`**（余 ~1.3 GiB 显存） |
| **64K** (`65,536`) | `1,600` / `850` / `450 MiB` | **`1,010 MiB`** | `~520–860 MiB` | `-ncmoe 15..16 + Cache 1200..1500`：流畅 65–75+ tok/s |
| **128K** (`131,072`) | `3,200` / `1,700` / `900 MiB` | **`2,020 MiB`** | `557 MiB` *(+MTP 315)* | **已实测通过**：`-ncmoe 20 + Cache 1400`（`-ncmoe 18` 实测 `52.2 tok/s`, PP `860.9`） |
| **200K（默认）** (`204,800`) | `5,000` / `2,656` / `1,406 MiB` | **`3,156.25 MiB`** | `~1,319 MiB` *(线性插值含 MTP)* | **已实测通过**：单槽 `-ncmoe 24` 余 `865–925 MiB`、`61.8–78.6 tok/s`；3 槽 `-ncmoe 27` 见第 (9) 节 |
| **256K（按需可扩）** (`262,144`) | `6,400` / `3,400` / `1,800 MiB` | **`4,040 MiB`** | `877 MiB` *(+MTP 525)* | **已实测通过**：`-ncmoe 24 + Cache 1200` 实测 **`56.4 tok/s`**（`-ncmoe 26 + Cache 1400` 约留 `282 MiB` 空闲） |
| **512K** (`524,288`) | `12,800` / `6,800` / `3,600 MiB` | `~8,080 MiB` | `1,341 MiB` | `q8_0` 需将绝大部分专家置 CPU（`-ncmoe 35+`）；或切 `q4_0` KV |
| **1M** (`1,048,576`) | `25,600` / `13,600` / `7,200 MiB` | `16,160 MiB` (`q8_0`) | `2,519 MiB` | **超出 16GB 物理甜点**：`1M q8_0` 仅 KV+计算就达 `16.18 GiB` 已超 16GB 卡极限，需 ≥24–32GB 显存 + ≥64GB 内存 |

#### （4）“用户习惯追踪 + 全机协同调度”落地方案与前沿技术对照

* **已落地的用户习惯启动器**（`scripts/smart_launch.py` + `scripts/start_4_smart_habit_adaptive.bat`）：
  1. **坦诚边界**：`HC-IQ3_S.gguf` 将每层 256 个专家打包为单个 3D 张量（`dims=[2048, 512, 256]`），原生 `llama.cpp` `-ot` 无法按“专家 ID 切片”静态锁显存，而是靠内置 `llama_moe_cache`（`ClassLRU`，CRF 半衰期 128 tokens）按 1.30 MiB 专家粒度动态驻留热门专家。
  2. **闭环机制**：用户可随时执行 `--profile` 对 `logs/habit_prompts.txt` 跑真实路由轨迹统计生成 `logs/expert_profile.json`；每次启动时 `smart_launch.py` 自动探测当前显存/内存空闲余量并动态配比 `(-ncmoe, --moe-cache-mib, --moe-cache-cpu-share)`，就绪后自动用高频领域提示词执行 **1 次超短预热（`max_tokens=1`）**，提前把热门专家装进显存缓存。
* **业界底层前沿方案对照**：
  * **`KTransformers`**：支持离线统计 `torch.topk` 高频专家并按单专家切片静态固化在 GPU + CPU AVX-512/AMX 算冷专家，主要面向 Linux 环境与 Safetensors/专用格式；
  * **`Strata` / `extended-strata-moe`**：支持 Windows CUDA，采用独立 `.strata` 分包格式，与社区 GGUF 不通用；
  * **`ik_llama.cpp`**：重构了 MoE 混合算子内核，需本机配置 CUDA CMake 环境自编译。

#### （5）参考平台实测核心榜单（`HC-IQ3_S`, `MMQ=1`, `-lm none`, `MTP-2`, `FA on`）

| 启动配置 | 显存占用（余量） | 缓存命中率 | 预填充 (`2.7K` 长文) | 生成 (`TG`) | 对应一键脚本 |
| :--- | :---: | :---: | :---: | :---: | :--- |
| **`-ncmoe 16` + `Cache 1800` + `CPU-Share 0.85`** *(32K 推荐)* | `14,785–14,786 MiB` *(余 **`1,322 MiB`**)* | `76.55%` | `1,375–1,400 tok/s` | **`79.7–83.1 tok/s`** | 用 `start_4` 加 `--ctx 32768 --parallel 1` |
| **`-ncmoe 18` + `Cache 3100` + `CPU-Share 0.85`** | `15,427–15,536 MiB` *(余 `572–681 MiB`)* | **`86.17%–88.04%`** | `1,411–1,445 tok/s` | **`78.1–82.7 tok/s`** | **`scripts/start_2_max_speed_tight_vram.bat`** |
| `-ncmoe 16` + `Cache 2500` + `IN_GRAPH (0.0)` | `15,487 MiB` *(余 `621 MiB`)* | **`89.48%`** | `1,397 tok/s` | **`80.7 tok/s`** | 图内纯 GPU 缓存查询备选 |
| `-ncmoe 16` + `Cache 2500` + `CPU-Share 0.85` | `15,481 MiB` *(余 `627 MiB`)* | `84.53%` | **`1,522.4 tok/s`** | `78.5 tok/s` | 均衡长预填充场景 |
| `-ncmoe 9` + `-b 4096 -ub 2048` *(无缓存)* | `15,813 MiB` *(余 `295 MiB`)* | — | **`1,799.8 tok/s`** | `72.6 tok/s` | 纯预填充极限吞吐配置 |
| **128K 上下文**：`-c 131072 -ncmoe 18 + Cache 1600` | `15,896 MiB` *(余 `212 MiB`)* | `72.77%` | `860.9 tok/s` | `52.2 tok/s` | **`scripts/start_3_long_ctx_128k.bat`** *(留更宽余量)* |
| **200K 单槽版**：`-c 204800 -ncmoe 24 + Cache 1300..1400 + --poll 0` + `mmproj(CPU)` + `FFmpeg` | `15,148–15,263 MiB` *(余 **`845–960 MiB`**)* | 动态热点缓存 + 磁盘 KV | 基准 PP **`683.2 tok/s`** *(KV 命中复用 0.36s)* | 基准 TG **`78.0–78.6 tok/s`** | `--ctx 204800 --parallel 1` |
| **200K 3 槽蜂群版（当前默认）**：`-c 204800 -np 3 -ncmoe 27 + Cache 1200..1400` + `-ctxcp 6 -cms 2048` | 空载余 **`770 MiB`**；24 并发后余 **`626–658 MiB`** | 动态热点缓存 + 4 项网关增强 | 3.6K PP **`1,166.9 tok/s`** *(跨槽前缀命中 99.4%)* | 单流 **`63–70 tok/s`**；3 槽聚合 **`113.0 tok/s`** | **`一键启动服务.bat`** / **`scripts/start_1_recommended_balanced.bat`** |
| **256K 极限扩展**：`-c 262144 -ncmoe 26 + Cache 1400` | `~15,826 MiB` *(220K 实测余 `282 MiB`)* | `60.16%+` | `798.7 tok/s` *(24 层)* | **`56.4 tok/s`** | 用 `--ctx 262144` 按需临时切换 |

#### （6）10 GiB 热度 × 时间衰减磁盘缓存架构（`cache_manager.py` + `cache_proxy.py`）
* **双层持久化复用**：所有启动脚本统一经由透明网关（`127.0.0.1:8090` → 后端 `8091`）协同工作：
  1. **多会话 KV + Gated DeltaNet 状态快照（`cache/kv_slots/`）**：通过 `--slot-save-path` 在每次长对话完成后落盘保存状态；跨会话切换或服务重启后自动识别最长历史前缀并通过 `/slots/{id}?action=restore` 恢复，避开长文本 Prefill 重算。
  2. **确定性问答快照（`cache/responses/`）**：当 `temperature <= 0.05` 或附带 `X-Cache-Response: on` 时实现 0ms 复用，避免干扰正常 WebUI 高温随机生成与“重新生成”功能。
* **淘汰与保存时长算法**：
  * **硬空间上限**：`10 GiB`（`10,737,418,240` 字节，超限自动按低分裁剪至 `95%` 水位线）。
  * **双保存时长（TTL）**：闲置默认保留 **`168` 小时（7 天）**、最长生命期 **`30` 天**，到期自动物理清理。
  * **指数时间衰减热度（半衰期 $\tau = 24\text{h}$）**：每次命中按 $H \leftarrow H \cdot 2^{-\Delta t/\tau} + w$ 更新，驱逐时按空间加权保留分 $H_{\text{eff}} / \max(1,\ \text{MiB}^{0.25})$ 清理过期僵尸大缓存。
  * 实时统计看板：`http://127.0.0.1:8090/cache/stats`（支持 JSON `?format=json`）。

#### （7）Agent / DeepSeek Harness (`dsh`) 就绪配置（已端到端验证）
* **模型别名与模板**：`llama-server` 挂载 `-a Qwen4-35B-A3B-Uncensored,qwen4-35b-a3b`（`/v1/models` 返回简洁 ID `Qwen4-35B-A3B-Uncensored`），配合原生 `--jinja` 模板稳定输出 OpenAI `tool_calls`、Anthropic `thinking/tool_use` 与 `reasoning_content` / `preserve_reasoning`。
* **网关针对 Agent 工具循环的专项增强**：
  1. **多轮工具前缀持久化与命中**：`norm_messages_for_key` 保留 `tool_calls`、`tool_call_id`、`name`，并将 `"content": null` 归一化为空串；`kv_candidates` 支持单次多工具并行回调向前回溯对齐前缀；实测第二轮流式续写 TTFT 降至 **`0.36s` (`HIT-KV-RAM`)**。
  2. **工具定义 Schema 隔离防串台**：`resp_key` 与 `kv_key` 均将 `tools`、`tool_choice`、`parallel_tool_calls`、`response_format` 纳入哈希签名，不同工具集下的同提示词请求严格隔离。
  3. **全端点 SSE 流式直通**：`_passthrough` 对 `text/event-stream` 按行边读边刷，实测 **Anthropic `/v1/messages`**（`thinking` + `tools` + `stream: true`）与 **OpenAI `/v1/responses`** 均直接可用。

#### （8）图像/视频多模态与极端调优结论（200K 实测）
* **多模态组件**：
  * 视觉编码器：`models/mmproj-Qwen4-35B-A3B-Uncensored-F16.gguf`（`899,283,648` 字节，`qwen3vl_merger` 无损 F16 动态分辨率，`--image-min-tokens 1024 --image-max-tokens 4096 --mtmd-batch-max-tokens 2048`）；
  * 视频解码器：`bin/ffmpeg/ffmpeg.exe` 与 `bin/ffmpeg/ffprobe.exe`（`6.1.1-essentials`，配合 `--video-fps 2.0 --video-timestamp-interval 2000 --video-ffmpeg-dir`，≤96 帧 / 48 秒视频零压缩无损直通，超长视频按 `1280px / CRF 20` 清晰保护性抽帧）；
  * 按需双级缓存：`RAM -cram 2048 MiB`（配合瘦身检查点 `-ctxcp 6 -cms 2048 --cache-idle-slots`）+ `SSD 10 GiB` 热度时间衰减池。
* **反直觉但由实测证伪/证实的极端调优结论**（RTX 4060 Ti 16GB + Ryzen 7 9700X Windows WDDM）：
  1. **慎用硬核绑核 + `--poll 100`**：实测 `-C 0x5555 --cpu-strict 1 --poll 100 -tb 16` 会挤压 Windows CUDA 驱动/内核提交线程，导致 200K 生成从 `75.27 tok/s` 暴跌至 `50.89 tok/s`；改回 OS 协同调度 `-t 8 -tb 8` + **`--poll 0 --poll-batch 0`**，速度冲至 **`78.37 tok/s`** 且彻底消除空转占核。
  2. **MTP-2 优于 MTP-3**：`--spec-type draft-mtp --spec-draft-n-max 2`（`78.01 tok/s`）显著高于 `n-max 3`（`74.87 tok/s`）。
  3. **纯文本模式开启 `--cache-reuse 256`**：实测达 **`78.56 tok/s`**（余 `921 MiB`），无负开销并增强局部前缀移动复用。
  4. **动态 `mmproj` 放置策略**：200K 下若强行 `--mmproj-offload` 放 GPU，会挤占 3 层 LLM（`ncmoe 24→27`）使全部文本降速 `-6 tok/s`（`78.0→72.45 tok/s`）；由 `smart_launch.py` 在 `200K` 自动选用 `--no-mmproj-offload` 走 CPU 编码（512×512 仅 `2.54s`、2s 视频 `3.60s`），在 **`32K`** 宽裕显存时自动切换 `--mmproj-offload` 放 GPU（`1.40s` 出图）。
* **动态输入实测表现**：
  * 动态图分辨率：`512×512` 占 `1,051 tokens`（保 GUI Grounding 精度）、`1600×1200` 扩至 `1,927 tokens`；兼容 `image_url`、`input_image` 与 Anthropic `image/base64` 块；
  * 动态长视频保护：默认 ≤96 帧（48s）无损直通；开启 `X-Dynamic-Video-Frames: 8` 测试 20s `800×600` MP4 时，网关调用 `ffprobe/ffmpeg` 自动高清重采（`1280px/CRF20`, `prompt_n = 1,974`）且连续追问命中 `HIT-KV-RAM`（`cached_tok = 2,442`）。

#### （9）蜂群多槽真并行、百级突发防打崩与内存/缓存瘦身架构
* **统一共享 200K KV 池**：`llama-server` 启用 `-np 3 -kvu -cb` 后，3 个槽位全部显示 `n_ctx = 204,800`——单 Agent 独跑时仍可用满整整 200K，多子代理并跑时动态共享 200K 池并执行连续批处理。
* **多槽实测对照与最终选型（200K + 无损多模态 + MTP-2 + `-cram 2048`）**：
  * 单槽串行 (`-np 1`, `-ncmoe 24`)：4 子代理总耗时 `13.40s`（聚合 `47.8 tok/s`），单流 `65.27 tok/s`；
  * **3 槽并行（当前默认 `-np 3`, `-ncmoe 27 + Cache 1200..1400`, `-ctxcp 6 -cms 2048`, `-lm none`）**：
    * 同配置受控 A/B 实测（`-np 3, -ncmoe 26`）：把 `-ctxcp` 从 `32` 降到 **`6`** 后，6 轮长会话 `.bin` 体积从 **`1,420.7 MiB` 骤降至 `535.2 MiB`（瘦身 `2.65×`）**，宿主机工作集内存从 `14.21 GiB` 降至 **`13.43 GiB`**（相比 `-np 4` 的 `15.64 GiB` 节省 **`2.21 GiB`**），单流 **`70.1 tok/s`**、3.6K 预填充 **`1,166.9 tok/s`**、3 槽蜂群聚合 **`113.0 tok/s`**，跨槽 3.6K 共享前缀命中 **`3,385 / 3,404`（`99.44%`，`185 ms`）**；
    * **默认生产自适应切层（`13/40` GPU 层 `-ncmoe 27` + 动态 `1200–1400 MiB` MoE Cache，`EXTRA_SLOT_VRAM_MIB = 570.0`）**：
      * 实测 1 层路由专家精确体积为 `332.00 MiB`（`348.13 MB`）；空载余 **`770 MiB`** 显存，全 5 套压测（含多模态、6 并发、24 并发风暴、4 项命中率增强）收尾仍稳留 **`626–658 MiB`** 显存，宿主机工作集内存 **`14.49 GiB`**，6 并发耗时 **`14.31s`**（`6/6 HTTP 200`），24 并发突发风暴耗时 **`25.37s`**（`24/24 HTTP 200`、21 路排队心跳保活、0 断开、0 超时），4 子代理共享前缀耗时 **`6.46s`**；
  * 4 槽并行（可选 `--parallel 4`, `-ncmoe 29 + Cache 1200..1400`）：空载余 `898 MiB`、24 并发压测后余 `713 MiB`，内存工作集 `15.64 GiB`。
* **实测证伪的“伪优化”（坚决不采用）**：
  1. **`-lm mmap`（实测负优化）**：在 Windows 下与 `llama_moe_cache` 组合时，`mmap` 反而把整个 `21.77 GiB` 文件页拖进工作集，宿主机物理内存占用从 `13.43 GiB` 飙升至 **`19.85 GiB`（多吃 `+5.73 GiB`）**，且单流暴跌 `-19%`（`70.1 → 56.9`）、预填充暴跌 `-30%`（`1,166.9 → 816.7`）、3 槽蜂群暴跌 `-25%`（`113.0 → 84.4`）；因此坚持 **`-lm none`**；
  2. **`zstd` 实时压缩 `.bin`（实测性价比过低）**：对真实 `215.8 MiB` `kv_*.bin` 跑 `zstd L1` 仅压到 `196.0 MiB`（压缩比仅 **`1.10×`**，因 `q8_0` KV 与浮点状态高熵），却增加 `0.42s` 往返延迟与额外瞬态内存，性价比远不如 **`-ctxcp 6`（立瘦 `2.65×` 且 0 开销）**。
* **针对蜂群突发风暴（100+ 子代理并发）与 10 GiB 缓存命中率的 9 项网关加固（`cache_proxy.py` + `cache_manager.py`，均 0 显存开销）**：
  1. **高积压监听队列（`SwarmHTTPServer`）**：将 Python 标准库默认仅 `5` 的 TCP `request_queue_size` 扩至 **`256`** 并启用 `TCP_NODELAY`；
  2. **硬上限并发槽 + 有界公平 FIFO 队列 + HTTP 429 背压**：GPU 侧硬封顶 3 槽并行；超 3 并发进入有界 FIFO 队列（上限 `max_queue = 64`），每 4 秒节流发送 `: swarm-queued` / `: swarm-heartbeat` SSE 心跳保活（客户端断连即时撤出释放名额）；超过 `3 + 64 = 67` 并发立即返回 OpenAI 规范 `HTTP 429` + `Retry-After: 5`（`code: swarm_queue_full`）；
  3. **全历史 `assistant` 边界回溯匹配（`HIT-KV-*-BACKTRACK`）**：从末尾向前回溯最多 16 个历史 `assistant` 边界并按最长优先命中，修复工具回调后追加 `[image_url]` / `<system-reminder>` `user` 消息导致的 KV 漏命中；
  4. **持久化 `prefix_aliases` + 最瘦共享前缀根锚定**：`prefix_aliases` 直接写入 `cache_index.json` 并在重启后自动校验恢复，且始终锁定磁盘上体积最小的有效 `.bin`（实测跨槽 5.2K 跳过 `99.6%` 预填充，`4,876ms → 188ms`，10× 提速）；
  5. **模糊前缀分桶近似路由 + 引擎原生 Token 级 LCP（`HIT-KV-*-FUZZY`）**：为长系统提示词额外建立 `tools + system[:4096]` 与 `tools + system[:1536]` 近似桶（实测不同尾部新会话命中 `HIT-KV-RAM-FUZZY`，`1.21s` vs 冷算 `4.33s`，提速 `3.6×`，真实复用 `2,646` tokens）；
  6. **工具列表全链路规范排序（`_canonicalize_tools`）**：在转发给 `llama-server` 与计算缓存哈希之前同步对 `tools` 数组确定性排序；
  7. **同会话链式祖父快照前置回收（`record_lineage_and_prune`）**：多轮线性会话在写入新轮 `T_N` 到索引**之前**先回收已过时的线性祖父快照 `T_{N-2}`（始终保留最瘦共享根 + 上一轮回滚点 + 最新轮，不触碰多分支节点或活跃槽位）；
  8. **Single-Flight 确定性请求合流**：多子代理同时发来相同低温度请求时仅放行 1 路进 GPU 计算，其余挂起共享返回 `HIT-RESPONSE-COALESCED`（8 路并发实测 1 次 GPU 推理 + 7 路合流）；
  9. **全协议统一纳管**：OpenAI `/v1/chat/completions`、`/v1/responses` 与 Anthropic `/v1/messages` 共用 `SlotPool`，可通过 `--parallel 1|3|4` 随时调整并行槽位数。
