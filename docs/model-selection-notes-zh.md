# Qwen4-35B-A3B 去审查版选型与降显存部署备忘录

> **整理日期**：2026-12-14  
> **基座模型**：`Qwen/Qwen4-35B-A3B`（35B MoE 骨干 / ~3B 激活 + 约 20B PLE/N-gram 查表 + 2B MTP 模块，原生 1M 上下文，Apache 2.0）  
> **筛选原则**：在彻底消除不必要拒答的同时，尽量保持原版分布（KL 散度越低、智力与代码/工具调用保留越完整），并筛选支持低显存高效运行的技术与量化版本。

---

## 一、 锁定的前五名候选模型及对应量化版本

排序依据 `heabsy/Qwen4-35B-A3B-Uncensored` 仓库在同口径测试集上的 **KL 散度（相对原版 BF16 偏离度，越低越无损）**：

| 排序 | 模型 / 作者 | 原版仓库 & 现成量化仓库（Hugging Face） | KL 散度 | 拒答率<br>*(同口径对比)* | 现成量化与压缩版本情况 | 核心定位 |
| :---: | :--- | :--- | :---: | :---: | :--- | :--- |
| **1** | **heabsy** | 底模：`heabsy/Qwen4-35B-A3B-Uncensored`<br>量化：**`heabsy/Qwen4-35B-A3B-Uncensored-GGUF`** | **0.0148** | **1.1%**<br>*(3/263)* | **量化最直观、指标最全**：<br>- 标准档：`Q4_K_M`、`IQ4_XS`、`Q8_0`（49.8 GB，量化自身漂移 0.0117）<br>- **省内存专项 `HC-`（High-Compression）系列**：大幅压缩 N-gram 嵌入表，进一步砍掉数 GB 内存占用 | **无损度第一**。同时清除了思考开/关两个子空间拒答向量；GSM8K 88.7%、MMLU-Pro 63.7%、Tool Calls 79.0% 与原版基本一致。 |
| **2** | **synthetic0x** | 量化：**`synthetic0x/Qwen4-35B-A3B-Heretic-GGUF`** | **0.0283** | **0.0%** | **专为桌面/笔记本混合精度优化**：<br>- 含 18 档 `imatrix` 校准标准 GGUF（含 `Q4_K_M`）<br>- **动态混合精度专属档：`SMX4_L`、`SMX3_XL`**（`smx-auto` 自动分配不同层精度）<br>- 附带 1.30 MiB V2 补丁 LoRA（`...-V2-DenseOnly.gguf`），可挂载到 `SMX4_L` 消除残留多语言/思考软拒答 | **零拒答 + 极低 KL 帕累托最优**，适合直接拉现成混合精度 GGUF 在 24GB 显卡或 32GB 笔记本跑。 |
| **3** | **LyJonathan** | 底模：`LyJonathan/Qwen4-35B-A3B-abliterated` | **0.0326** | **0.0%** | 原仓库为直接编辑的权重；如需本地低显存部署，需自行通过 `llama.cpp` / Unsloth 转为动态 GGUF（如 `UD-IQ4_XS` / `Q4_K_M`），或参考同路线衍生量化如 `Shiftedx/Qwen4-35B-A3B-MLX-4bit-Abliterated`（Mac MLX） | 传统残差流投影消融中 KL 控制极好、拒答清零的代表作。 |
| **4** | **aimeri (heretic)** | 底模：`aimeri/Qwen4-35B-A3B-heretic`<br>衍生量化参考：**`Gamb3/Qwen4-35B-A3B-Heretic-GGUF`**<br>*(衍生版 `heretic-uncensored` GGUF：`mradermacher/Qwen4-35B-A3B-heretic-uncensored-i1-GGUF`；另有 Mac MLX 衍生版)* | **0.0339** | **0.8%**<br>*(2 例)* | 可直接选用 `Gamb3` 打包的 GGUF；需要注意区分 `heretic`（KL 0.0339）与更激进的 `heretic-uncensored`（KL 0.0737），两者在 KL 漂移上差距较大 | 基于 Heretic 框架，在保持模型分布的同时仅残留不到 1% 的边界拒答。 |
| **5** | **akumaburn (LiberShift)** | 底模：`akumaburn/Qwen4-35B-A3B-LiberShift`<br>*(同作者微调底模版：`akumaburn/Swift-Qwen4-35B-A3B-LiberShift`)*<br>Swift 版现成量化：**`akumaburn/Swift-Qwen4-35B-A3B-LiberShift-MACaQ-GGUF`**、**`mradermacher/Swift-Qwen4-35B-A3B-LiberShift-GGUF`** | **0.0349** | **0.8%** | **Swift 衍生版有现成高质量量化**（MACaQ-R 精细量化网格及 mradermacher 全系列 GGUF）；原版底模的 `LiberShift` 若需特定低比特 GGUF 需检索社区镜像或自行转换 | 采用 **LiberShift**“重定向”而非强行删权重，覆盖全 40 层；Swift 版在 WikiText-2 上均值 KL 0.074、PPL 仅 7.622→7.623。 |

> **备忘补充**：若特别在意**中文思考模式防软说教**或**0 改动 MoE 路由专家**，可在以上 5 个之外保留两个备选对照：`OS-Software/Qwen4-35B-A3B-Uncensored-Heretic-v3`（0 修改 40 个路由专家，MMLU 仅差 -0.07）和 `yanauto/Qwen4-35B-A3B-Heretic`（专攻中英双语 + 思考模式软拒答）。

### 1.1 第一名（`heabsy/Qwen4-35B-A3B-Uncensored-GGUF`）全量化版本与损失明细

仓库对所有 16 个量化档位均实测了**相对全精度（BF16）的 KL 散度漂移**和 **Same Top Token（首预测词元完全一致率）**：
* **标准版（不带 `HC-`）**：驻留系统内存的 N-gram 查表占 **11.5 GB**。
* **紧凑版（带 `HC-` 前缀）**：压缩了 N-gram 查表存储，使该部分文件与系统内存占用直降 **5.8 GB**（降至 **5.8 GB**）。

| 分类 | 文件名 | 总体积 | 查表占系统内存 | 相对全精度 KL 漂移 *(越低越好)* | Top-1 Token 一致率 *(越高越好)* | 硬件适配说明 *(基于仓库实测)* |
| :---: | :--- | :---: | :---: | :---: | :---: | :--- |
| 标准 | `Qwen4-35B-A3B-Uncensored-Q8_0.gguf` | 49.8 GB | ~11.5 GB | **0.0117** | **96.79%** | 近无损旗舰，需 48GB+ 显存或大内存 Mac / 多卡 |
| 标准 | `Qwen4-35B-A3B-Uncensored-Q6_K.gguf` | 41.8 GB | ~11.5 GB | **0.0121** | **96.76%** | 极低损失，适合 32GB+ 显存或多卡/大内存 Mac |
| 标准 | `Qwen4-35B-A3B-Uncensored-Q5_K_M.gguf` | 38.1 GB | ~11.5 GB | **0.0130** | **96.69%** | 32GB 显存单卡（如 RTX 5090）高保真甜点 |
| 标准 | `Qwen4-35B-A3B-Uncensored-Q4_K_M.gguf` | 34.7 GB | ~11.5 GB | **0.0162** | **96.18%** | **24GB 显存主力**：32K 上下文可填满大部分 24GB 显存 |
| 标准 | `Qwen4-35B-A3B-Uncensored-IQ4_XS.gguf` | 32.3 GB | ~11.5 GB | **0.0198** | **95.73%** | **24GB 显存宽松版**：为更长上下文/桌面应用留出余量 |
| 标准 | `Qwen4-35B-A3B-Uncensored-Q3_K_L.gguf` | 31.4 GB | ~11.5 GB | **0.0247** | **95.10%** | 性价比不如体积更小、损失更低的 `HC-Q4_K_M` |
| 标准 | `Qwen4-35B-A3B-Uncensored-Q3_K_M.gguf` | 30.5 GB | ~11.5 GB | **0.0300** | **94.64%** | 同上，同样更推荐选 `HC-Q4_K_M` 或 `HC-IQ4_XS` |
| 紧凑 | `Qwen4-35B-A3B-Uncensored-HC-Q4_K_M.gguf` | 29.0 GB | **~5.8 GB** | **0.0233** | **95.45%** | **综合甜点（强烈推荐）**：核心仍为 4-bit 高精度，比标准 `Q4_K_M` 省 5.7 GB 内存与硬盘 |
| 紧凑 | `Qwen4-35B-A3B-Uncensored-HC-IQ4_XS.gguf` | 26.6 GB | **~5.8 GB** | **0.0266** | **95.20%** | **24GB 显存 + 较小系统内存首选**：比标准 `Q3_K_L` 小近 5 GB 且 Top-1 一致率更高 |
| 紧凑 | `Qwen4-35B-A3B-Uncensored-HC-Q3_K_L.gguf` | 25.7 GB | **~5.8 GB** | **0.0302** | **94.73%** | 24GB 显存超长上下文备选 |
| 紧凑 | `Qwen4-35B-A3B-Uncensored-HC-Q3_K_M.gguf` | 24.8 GB | **~5.8 GB** | **0.0356** | **94.27%** | 3-bit 中等压缩档 |
| 紧凑 | `Qwen4-35B-A3B-Uncensored-HC-IQ3_S.gguf` | 23.4 GB | **~5.8 GB** | **0.0434** | **93.68%** | 适合 20GB 显存或 16GB 显存配合 `-ncmoe` + 动态缓存分流 |
| 紧凑 | `Qwen4-35B-A3B-Uncensored-HC-IQ3_XS.gguf` | 22.3 GB | **~5.8 GB** | **0.0513** | **93.20%** | 16GB 显存配合少量专家放内存时损失仍可控 |
| 紧凑 | `Qwen4-35B-A3B-Uncensored-HC-IQ3_XXS.gguf` | 21.7 GB | **~5.8 GB** | **0.0580** | **92.58%** | 3-bit 极限压缩档 |
| 紧凑 | `Qwen4-35B-A3B-Uncensored-HC-IQ2_XL.gguf` | 20.9 GB | **~5.8 GB** | **0.0694** | **91.98%** | **16GB 显存纯显卡全装极限档**（需无其他显存占用） |
| 紧凑 | `Qwen4-35B-A3B-Uncensored-HC-IQ2_M.gguf` | 19.8 GB | **~5.8 GB** | **0.0910** | **90.79%** | **16GB 显存 @ 32K 上下文全装档**，但 KL 损失明显放大 |

**配套功能组件（按需下载）：**
* `mmproj-Qwen4-35B-A3B-Uncensored-F16.gguf`（`0.9 GB`）：视觉投影权重，需识图/多模态时加载
* `mtp-Qwen4-35B-A3B-Uncensored-Q8_0.gguf`（`2.0 GB`）：MTP 投机解码草稿头 `Q8_0`
* `mtp-Qwen4-35B-A3B-Uncensored-BF16.gguf`（`3.8 GB`）：MTP 投机解码草稿头全精度版

---

## 二、 降低显存占用且保持输出速度的核心技术

1. **把 20B PLE / N-gram 查表（`per_layer_token_embd.weight`）卸载到系统内存**：通过 `-ot per_layer_token_embd=CPU` 直接省下 5.4–11.5 GB 显存，对生成速度影响极微；配合 `HC-` 紧凑版和 `-lm none` 锁页内存避免 SSD 回读卡顿。
2. **选用动态混合精度量化（`HC-IQ3_S` / `SMX` / `UD-IQ4_XS`）替代暴力压 2-bit**：注意力、共享专家和路由器保持高精度（`Q8_0`），仅高冗余路由专家采用 3–4 bit。
3. **选择性 MoE 专家分层卸载 + 动态热点专家缓存（`-ncmoe` + `--moe-cache-mib` + `--moe-cache-cpu-share 0.85`）**：利用 Qwen4 激活高度二八集中的特点，热门专家驻留显存，冷门未命中交由多核 CPU 在内存中就地算完。
4. **开启原生内嵌 2B MTP（`--spec-type draft-mtp --spec-draft-n-max 2`）**：一次前向猜测多步 token，在 16GB 混合调度下带来显著吞吐提升。
5. **开启 FlashAttention（`-fa on`）+ `q8_0` KV 量化**：结合 Qwen4 30 层 Gated DeltaNet 恒定状态与仅 10 层全注意力结构，使 128K–256K 上下文显存增长极度平缓。
6. **高阶方案对照（V100 16GB / Linux 生态）**：老卡 Volta（`sm_70`）可参考 `1Cat-vLLM`、`NInfer-volta`、`Strata-V100`、`EXL3` 或 `ik_llama.cpp`；消费级 Ada/Ampere/Blackwell Windows 平台推荐直接使用主线 `llama.cpp` CUDA 版。

---

## 三、 按硬件档位的预设落地推荐

| 目标硬件条件 | 优先选用的候选版本 | 推荐量化档位 | 关键运行策略 |
| :--- | :--- | :--- | :--- |
| **24GB 显存 + ≥ 32GB 内存**<br>*(如 RTX 3090 / 4090)* | 1. **`heabsy/Qwen4-35B-A3B-Uncensored-GGUF`**<br>2. **`synthetic0x/Qwen4-35B-A3B-Heretic-GGUF`** | `Q4_K_M`、`IQ4_XS`（或 `HC-` 版） / `SMX4_L` | `-ot per_layer_token_embd=CPU` + `-fa on` + `--spec-type draft-mtp` |
| **16GB 显存 + ≥ 32GB 内存**<br>*(如 RTX 4060 Ti 16G / 5080)* | 1. **`heabsy/Qwen4-35B-A3B-Uncensored-GGUF`**<br>2. **`synthetic0x/Qwen4-35B-A3B-Heretic-GGUF`** | **`HC-IQ3_S`** / `SMX3_XL` / `UD-Q3_K_XL` | PLE 放内存 + `-ncmoe` 动态热点缓存 + `-fa on` + MTP-2 |
| **Apple Silicon Mac（32GB–64GB+ 统一内存）** | 1. `Shiftedx/Qwen4-35B-A3B-MLX-4bit-Abliterated`<br>2. `aimeri` MLX 衍生版，或直接在 LM Studio 跑 `heabsy` / `synthetic0x` 的 GGUF | MLX 4-bit 或 GGUF `IQ4_XS` / `Q4_K_M` | 32GB 内存建议控上下文 ≤ 32K 并挑 `HC-`/紧凑版；64GB+ 内存可宽裕运行 `Q4_K_M`/`Q6_K` |

---

## 四、 参考平台部署与调优结论摘要

完整硬件参数与实测记录归档于 **[hardware-tuning-report-zh.md](hardware-tuning-report-zh.md)**：
* **参考平台**：Windows 11 Pro 64-bit / **RTX 4060 Ti 16GB**（Ada `sm_89`，PCIe 4.0 x8，桌面可用 ~15.0 GiB）/ **Ryzen 7 9700X**（8C16T Zen 5 AVX-512）/ **32 GB DDR5-6000** / NVMe SSD。
* **默认推荐模型**：`models/Qwen4-35B-A3B-Uncensored-HC-IQ3_S.gguf`（`21.77 GiB`）。对比同系列更小档位（`HC-IQ3_XS` 核心 `15.38 GiB`、`HC-IQ3_XXS` `14.85 GiB`、`HC-IQ2_XL` `14.13 GiB`、`HC-IQ2_M` `13.11 GiB`），只有降到 `HC-IQ2_M` 才可零专家溢出，但会导致 `KL` 散度翻倍至 `0.0910`，故**坚持 `HC-IQ3_S` 是智力与速度的最优平衡点**。
* **核心落地点**：
  * 零思考阉割（无 `--reasoning-budget` 上限，保留原生 `preserve_reasoning`）；
  * `-lm none` + `GGML_CUDA_FORCE_MMQ=1` + 内嵌 `blk.40` MTP-2 + 动态热点专家缓存 + `CPU-Share 0.85`（32K 下实测 **`79.7–83.1 tok/s`**，200K 3 槽蜂群单流 `63–70 tok/s`、聚合 **`113.0 tok/s`**）；
  * 32K → 256K 长上下文实测流畅可用；
  * 配套 [scripts/smart_launch.py](../scripts/smart_launch.py) 与 [scripts/start_4_smart_habit_adaptive.bat](../scripts/start_4_smart_habit_adaptive.bat)，支持基于习惯提示词生成热点专家画像并自动完成开机预热与实时显存自适应配比。
