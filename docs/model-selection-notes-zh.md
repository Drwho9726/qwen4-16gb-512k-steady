# Qwen4-35B-A3B 去审查版选型与降显存部署备忘录（早期初选归档）

> [!NOTE]
> **历史初版备忘提示（2026-12-17 修订注记）**：本文为 `2026-12-14` 初期围绕 `heabsy` 仓库 KL 榜单整理的初选调研记录。经后续真机与 2026-12-17 社区 10 模型中文 Q4 横评验证：
> * **`heabsy` 全系（停更于 12-13）** 在中文与思考模式下仍残留约 **`28.4%`** 拒答率，**已明确淘汰并列入避坑名单**；
> * 随着 **`PolyStrata`** 引擎解锁单卡 16GB 稳跑满血 **`Q4_K_M`**（`74–99 tok/s`），本项目现役主力已定型为中文 Q4 榜第一的 **`dealignai/Qwen4-35B-A3B-UNCENSORED-GGUF`（`Q4_K_M`）**（Mean KL `0.0349`、HarmBench-240 `0` 硬/`0` 软、参考平台 16 轮 `0/16` 拒答与零说教）。
> 最新选型结论、避坑名单与实测对比请直接查阅 **[model-evolution-archive-zh.md](model-evolution-archive-zh.md)**，下载直链请查阅 **[DOWNLOADS.md](DOWNLOADS.md)**。

> **整理日期**：2026-12-14  
> **基座模型**：`Qwen/Qwen4-35B-A3B`（35B MoE 骨干 / ~3B 激活 + 约 20B PLE/N-gram 查表 + 2B MTP 模块，原生 1M 上下文，Apache 2.0）  
> **筛选原则**：在彻底消除不必要拒答的同时，尽量保持原版分布（KL 散度越低、智力与代码/工具调用保留越完整），并筛选支持低显存高效运行的技术与量化版本。

---

## 一、 早期锁定的前五名候选模型及对应量化版本（2026-12-14 调研快照）

排序依据 `heabsy/Qwen4-35B-A3B-Uncensored` 仓库在同口径测试集上的 **KL 散度（相对原版 BF16 偏离度，越低越无损）**：

| 排序 | 模型 / 作者 | 原版仓库 & 现成量化仓库（Hugging Face） | KL 散度 | 拒答率<br>*(同口径对比)* | 现成量化与压缩版本情况 | 核心定位 |
| :---: | :--- | :--- | :---: | :---: | :--- | :--- |
| **1** | **heabsy** *(注：2026-12-17 中文实测已淘汰)* | 底模：`heabsy/Qwen4-35B-A3B-Uncensored`<br>量化：`heabsy/Qwen4-35B-A3B-Uncensored-GGUF` | **0.0148** | **1.1%**<br>*(英文 3/263)* | 标准档 + 省内存专项 `HC-`（High-Compression）系列 | 初期英文直答无损度高，但后续实测中文与思考拒答偏高（~28.4%），已淘汰。 |
| **2** | **synthetic0x** *(Gen 2 归档)* | 量化：`synthetic0x/Qwen4-35B-A3B-Heretic-GGUF` | **0.0283** | **0.0%** | 18 档 `imatrix` + `SMX4_L`/`SMX3_XL` + `V2-DenseOnly` LoRA | 需配 `V2-DenseOnly` LoRA 清零；已作为 Gen 2 归档保留。 |
| **3** | **LyJonathan** | 底模：`LyJonathan/Qwen4-35B-A3B-abliterated` | **0.0326** | **0.0%** | 原始权重，需自行转 GGUF 或参考 Mac MLX 衍生版 | 传统残差流投影消融代表作。 |
| **4** | **aimeri (heretic)** | 底模：`aimeri/Qwen4-35B-A3B-heretic`<br>衍生：`Gamb3/Qwen4-35B-A3B-Heretic-GGUF` | **0.0339** | **0.8%**<br>*(2 例)* | 注意区分 `heretic`（KL 0.0339）与 `heretic-uncensored`（KL 0.0737） | 基于 Heretic 框架。 |
| **5** | **akumaburn (LiberShift)** | 底模：`akumaburn/Qwen4-35B-A3B-LiberShift`<br>Swift 衍生：`akumaburn/Swift-Qwen4-35B-A3B-LiberShift-MACaQ-GGUF` | **0.0349** | **0.8%** | Swift 衍生版有 MACaQ-R 及 mradermacher GGUF | 采用 LiberShift 重定向路线。 |

> **后续补充（2026-12-17 现役与备选）**：当前现役首选 **`dealignai/Qwen4-35B-A3B-UNCENSORED-GGUF`（`Q4_K_M`）**，高保真与中英专攻备选为 **`OS-Software/Qwen4-35B-A3B-Uncensored-Heretic-v3-GGUF`** 与 **`yanauto/Qwen4-35B-A3B-Heretic`**（详见 [model-evolution-archive-zh.md](model-evolution-archive-zh.md) 与 [DOWNLOADS.md](DOWNLOADS.md)）。

---

## 二、 降低显存占用且保持输出速度的核心技术（通用原理）

1. **把 20B PLE / N-gram 查表（`per_layer_token_embd.weight`）卸载到系统内存或直读 NVMe SSD**：直接省下 5.4–14.3 GB 显存；在 `PolyStrata` 下通过 `--ple-direct` 直读 NVMe，无需压缩 PLE 为 `Q2_0`。
2. **全局单专家动态显存池 / 动态混合精度量化**：`PolyStrata --vram-pool` 按单专家粒度把 60% 全模型 Q4 专家驻留 16GB 显存（实测聊天命中 95.2%–97.0%），突破 `llama.cpp` 整层硬切 `-ncmoe` 的上限。
3. **无损 Host-KV 块缓存（`--kv q8_0 --kv-block-cache 4096`）与 FlashAttention**：结合 Qwen4 30 层 Gated DeltaNet 恒定状态与仅 10 层全注意力结构，使 200K 上下文既无损又不挤占专家显存。
4. **开启原生 2B MTP 投机解码**：配合 `dealignai` 12-07 `mtp-Q4_K_M` + 106K EN+CJK 精选词表，草稿接受率达 `69%–77%`（实测优于 `DFlash2`）。
5. **高阶方案对照（V100 16GB / Linux 生态）**：老卡 Volta（`sm_70`）可参考 `1Cat-vLLM`、`NInfer-volta`、`Strata-V100`、`EXL3` 或 `ik_llama.cpp`；消费级 Ada/Ampere/Blackwell Windows 平台推荐优先 `PolyStrata` CUDA 13，备选主线 `llama.cpp` CUDA。

---

## 三、 后续调优档案索引

* 三代演进、避坑名单与回溯手册：**[model-evolution-archive-zh.md](model-evolution-archive-zh.md)**
* 参考平台全量实测榜单与显存账本：**[hardware-tuning-report-zh.md](hardware-tuning-report-zh.md)**
* 外部大型文件官方/镜像直链与 SHA256：**[DOWNLOADS.md](DOWNLOADS.md)**
