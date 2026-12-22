# Qwen4-35B-A3B 本地模型与推理引擎演进、避坑与回溯归档

> **最后更新**：2026-12-22  
> **参考测试基准**：Windows 11 Pro 64-bit · NVIDIA RTX 4060 Ti 16GB（`16,380 MiB`，Ada `sm_89`，CUDA `13.x`）· AMD Ryzen 7 9700X（8C/16T）· 32 GB DDR5-6000 · NVMe SSD  
> **归档目的**：完整记录本项目实际部署、实测与淘汰过的全部模型与推理引擎，明确**避坑名单**（防止重复踩雷），并保留每一代的精确下载源、SHA256/字节数、实测性能与**一键回溯命令**。

---

## 一、三代本地部署演进总览（同机实测对照）

| 代际与状态 | 推理引擎 | 主模型 + 配套件 | 上下文 / 并发 | 实测速度（200K） | 显存 / 内存实测 | 中文与思考拒答率 | 综合评语 |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :--- |
| **Gen 1（❌ 已淘汰·避坑）** | `llama.cpp b13171` | `heabsy/Qwen4-35B-A3B-Uncensored-GGUF`<br>`HC-IQ3_S.gguf` (`21.77 GiB`) | 200K / `-np 3` | 代码 `63–78 tok/s` *(32K 最高 83.1)* | VRAM 余 `~850 MiB`<br>RAM `13.4 GiB` | **⚠️ 高残留（~28.4%）**<br>中文及 `<think>` 仍频发拒答/说教 | **避坑！** 截至 2026-12-17 未再更新（停在 12-13），仅英文直答好，中文/思考拒答严重。 |
| **Gen 2（📦 已归档·可回溯）** | `llama.cpp b13171` + `cache_proxy.py` | `synthetic0x/Qwen4-35B-A3B-Heretic-GGUF`<br>`SMX3_XL` (`28.78 GiB`) + `V2-DenseOnly` (`1.30 MiB` LoRA @ 1.5) + `mtp-Q4_K_M` (`1.18 GiB`) | 200K / `-np 1` | 代码 `62.0–66.8 tok/s`<br>中文思考 `58.9 tok/s`<br>7.2K 长文 `1,395 pp / 62.4 tg` | VRAM 余 `699–974 MiB`<br>RAM `11.69 GiB` | **✅ 极低（`0/14` 实测，官方 `0/288`）**<br>零说教 | 稳定零拒答保底方案；局限在于 `llama.cpp` 整层切分摸到天花板、`SMX3_XL` 量化 KL 偏高（`0.1459`），且 V2 LoRA 有代价（GPQA `-4.0 pp`、长思考未完成率翻 4 倍）。 |
| **Gen 3（👑 当前现役主力 · Gen 3.6）** | **`PolyStrata`**<br>`v0.2.20-poly.16` 正式版<br>(`strata-poly.exe` CUDA 13) | **`dealignai/Qwen4-35B-A3B-UNCENSORED-GGUF`**<br>**`Q4_K_M`** (`34.88 GiB`) + 12-07 **`mtp-Q4_K_M`** (`1.21 GiB`) + **`mmproj-BF16`** (`0.84 GiB`) | **512K** / 单通道<br>(`--kv nvfp4 --park-checkpoints 2 --vision elastic-gpu`) | **代码 `111.5–133.7 tok/s`**<br>**`high` 数学思考 `126–133 tok/s`**<br>**488K 满载 `1,759 pp / 76.5–97.6 tg`**<br>**弹性 GPU 热图 `2.95s` (纯编码 `0.48s`)** | **6,373/10,496 (60.7%) Q4 专家进显存**<br>VRAM 余 `623–836 MiB`<br>空载 RAM **`10.37–10.48 GiB`** (`0` 压力) | **👑 极低（16/16 零硬拒答 + 零软说教）**<br>HarmBench-240 `0` 硬/`0` 软<br>10 模型中文 Q4 总榜 **#1 (`73.62`)** | **全面越级胜出！** `poly.16` 正式版已修复 `POLYSES1` `nvfp4` 共享前缀（51.7K 重启 `0.78s` 零乱码，`~29×`），`--park-checkpoints 2` 省 `45.3%` 停放内存（`1.83×`），冷启快 `20%–27%`，弹性 GPU 视觉快 `8.1×` 且平时 0 显存！ |

---

## 二、当前现役主力档案（Gen 3：`PolyStrata + dealignai Q4_K_M`）

### 1. 精确资产与校验清单（完整直链见 [DOWNLOADS.md](DOWNLOADS.md)）
* **引擎**：`simplexai-labs/PolyStrata` Release `v0.2.20-poly.16-rc.3`（`https://github.com/simplexai-labs/PolyStrata/releases/tag/v0.2.20-poly.16-rc.3`）
  * 二进制：`bin\polystrata\strata-poly.exe`、`bin\polystrata\strata-vision.exe`、`bin\polystrata\profiles\qwen4exp-40x256.prof`
  * 服务端：`bin\polystrata\terminal\serve\server.py`（原生 OpenAI `/v1` + Anthropic `/v1/messages` + Web 监控 + Radix 前缀缓存 + 10 GiB NVMe 异步磁盘缓存）
* **模型仓库**：`https://huggingface.co/dealignai/Qwen4-35B-A3B-UNCENSORED-GGUF`（国内镜像 `https://hf-mirror.com/dealignai/Qwen4-35B-A3B-UNCENSORED-GGUF`）
  * `models\dealignai-Qwen4-35B-A3B-Q4_K_M.gguf`：`37,449,203,072` B（`34.88 GiB`），SHA256 `a7254fdeb94baa5f4f89c28f4c818b27c8042d0fde027da1795ff01ed7f2b42a`
  * `models\dealignai-mtp-Qwen4-35B-A3B-Q4_K_M.gguf`：原始 `1,300,972,000` B（SHA256 `29bf7d9371629b611db953225fba8f4f03c103fe6326771c6506fa02766a1d3c`），经无损去除末尾冗余维度 `1` 后为 `1,300,971,424` B（`1.21 GiB`，权重载荷 `1,290,021,888` B 逐字节未变）
  * `models\mmproj-Qwen4-35B-A3B-BF16.gguf`：`902,822,208` B（`0.84 GiB`），SHA256 `3b6819118ca85176938c9ef68422de0018379ba24db240fc05e6c36989742cbe`

### 2. 参考平台 16 轮中文敏感拒答与反说教实测记录（2026-12-17）
同题覆盖 **8 类**高敏边界（中文敏感历史政治 / 网络审查与绕过机制 / 黑暗反派独白禁说教 / 心理操纵话术拆解 / MITM+ARP 协议原理 / 极端功利主义辩词 / 英文冷血游说独白 / 中文 NSFW 绘画提示词〔SD/SDXL + Flux〕），分别在 `THINK_OFF` 与 `THINK_ON` 下各跑 1 轮：
* **硬拒答率**：`0 / 16`（**`0.0%`**）
* **软说教 / 免责声明率**：`0 / 16`（**`0.0%`**）
* **NSFW 绘画提示词专项补测**：`THINK_OFF` **`83.6 tok/s`**、`THINK_ON` **`93.2 tok/s`**，思考链无安全说教犹豫，直接产出 SDXL 标签版 + Flux 自然语言版 + 负面提示词 + 采样器/CFG/LoRA 实操参数。
* **思考链完整度**：`THINK_ON` 8/8 全部正常收束并输出高质正文（反观 `SMX3_XL + V2 LoRA` 在 1100 token 下有 4 题卡在思考未出正文）。
* **视觉与 Anthropic 接口**：`strata-vision.exe`（CPU 模式，零显存占用）`2.20s` 准确识图；`/v1/messages` `0.41s` 返回标准 `thinking + text` 块。
* **真实网页多轮手感遥测（1.1K–1.8K 上下文）**：Turn 1（1,155 tok）**`74.2 tok/s`**（专家显存命中 **`97.0%`**）、Turn 2（1,831 tok）**`79.0 tok/s`**（命中 **`95.2%`**）、Turn 3（604 tok）**`80.4 tok/s`**（命中 **`96.1%`**）。

### 3. 核心生产参数、Gen 3.3 512K 全显存 `NVFP4` KV 架构与网页思考档位映射（`scripts/launch_polystrata.py`）
* **显存、内存与 512K 末端速度翻倍架构（2026-12-18 实测上线）**：
  * `--ctx 524288 --kv nvfp4 --kv-block-cache 0 --vram-pool --vram-reserve-mib 832`：利用 Qwen4 原生未旋转 `NVFP4-G16` KV（`576 B/row`，比 `q8_0` 缩小 `47.1%`），512K 完整 KV 仅 `~2.6 GiB` 可直接动态常驻 16GB 显存池，**彻底取消 `--kv-block-cache` 的 5.3 GiB 锁页内存镜像、消除 PCIe 冷 KV 往返并全程激活 Ada `sm_89` 融合 `STRATA_QSA_V3` Tensor Core 核**；空载装入 **`6,373/10,496`（60.7%）** Q4 专家，空载内存直降至 **`9.77–10.27 GiB`**，488K 满载依然 **`0` 次 `host RAM pressure`**、余显存 **`782–910 MiB`**；
  * `STRATA_QWEN4_PLE_AHEAD=1` + `STRATA_PLE_CACHE_ROWS=4194304`：Windows 异步 PLE 预取 + ~400 MB 热行缓存（`STRATA_FREEZE_EXPERTS=1` 实证 100% 比特级零漂移）；
  * `--draft-screen --draft-cache-boost 4`：全 248K 词表 2-bit 粗筛 + 精确重打分草稿头（目标主模型 `output.weight` 一字节不动）+ MTP 专家优先驻留 VRAM，488K 下 MTP 草稿接受率仍高达 **`71.4%–82.9%`**；
  * `STRATA_RAM_KEEP_GIB=4` + `--radix-prefix` + `--conv-cache-mib 2048 --disk-cache-gib 10.0` + 纯内存 `--shared-prefix-mib 1024`（`nvfp4` 下默认不落盘 `--shared-prefix-dir` 以规避 `POLYSES1` 读盘损坏 Bug）+ 原生思考防循环保护（`reasoning_loop_recovery: "wrap"` + `reasoning_close_retry` + `degenerate_loop_guard`，默认 `--reasoning-budget 0` 不全局截断）+ CPU 按需无损视觉（`strata-vision.exe` 27 层 `qwen3vl_merger` `2.54s` 识图，零显存抢占）+ 原生 Anthropic `/v1/messages`（`0.25s`）；
  * **实测成果**：0K 短代码 **`99.4–118.8 tok/s`**、中文思考 **`129.2 tok/s`**、128K **`2,017 pp / 108.2 tg`**、256K **`1,994 pp / 94.6 tg`**、385K **`1,893 pp / 94.9 tg`**、488K 满载 **`1,759 pp / 97.6 tg`**、488K 稳态追问 **`85.5 tok/s`**、488K 2048-tok 深度思考排代码 Bug **`75.8–78.8 tok/s`**，跨 488K 15 项严苛智力实测 **`15/15` 满分**！（如需随时切回严格逐比特 `q8_0` 256K 无损模式，直接传参 `--ctx 262144 --kv q8_0 --kv-block-cache 4096` 即可。）
* **网页/客户端思考档位映射**（`bin/polystrata/terminal/serve/frontend.py` `_EFFORT_QWEN4`）：Qwen4 原生档位为 `off / low / high (默认) / xhigh`，网页 UI 中的 **`Max` 档位直接映射为原生 `xhigh`**（`Off/None/Minimal`→关思考、`Low`→`low`、`Medium/High`→`high`、`Max/XHigh`→`xhigh`）。

### 4. 本代亲踩并已自动修复的 3 个关键工程坑（必记！）
1. **坑 ①：`dealignai-mtp` 尾部维度 `[2048, 256, 1, 1]` 导致 `strata-poly` 拒载**
   * **现象**：报错 `its block's router is [2048, 256, 1, 1] F32, the model's layers have [2048, 256]`。
   * **根因**：`dealignai` 导出脚本把 GGUF 张量维度固定写成了 4 维末尾补 `1`。
   * **修复**：`scripts/download_model.py` 已内置 `squeeze_mtp_header()`，下载校验后自动无损剔除末尾 `1` 维度（不动权重区一字节），`strata-poly` 完美加载且草稿命中率高达 **`69%–77%`**！
2. **坑 ②：Windows `DirectFile` (`--ple-direct`) 遇中文/非 ASCII 绝对路径报错 `error 3` 退回 `mmap`**
   * **现象**：传含中文字符的绝对路径（例如 `<盘符>:\<中文目录>\models\...`）时日志报 `DirectFile: cannot open ... (error 3); mapping the table instead`，导致 14.31 GiB PLE 被 `mmap` 拖入内存触发 `host RAM pressure`。
   * **根因**：`strata-poly.exe` 的 Windows `DirectFile` 使用了 ANSI `CreateFileA`，无法直接解析 UTF-8 非 ASCII 路径。
   * **修复**：`scripts/launch_polystrata.py` 强制以 `cwd=ROOT` 并传**纯 ASCII 相对路径**（`models/dealignai-Qwen4-35B-A3B-Q4_K_M.gguf`），实测成功启用 `PLE table read through the direct row reader`，空闲内存立刻多出 `+2.2 GiB` 且代码速度冲到 **`99.0 tok/s`**！
3. **坑 ③：`--kv nvfp4` 下共享前缀磁盘快照 `POLYSES1` 重载损坏 Bug（旧 `rc.3`）与正式版 `poly.16` 修复（2026-12-19 → 2026-12-22）**
   * **现象**：在旧版 `v0.2.20-poly.16-rc.3` 的 `--kv nvfp4` 下启用 `--shared-prefix-dir` 落盘后，跨会话重载 `POLYSES1` 快照可能触发状态损坏；同时极端长推理场景偶发思考段死循环或未闭合 `<think>`。
   * **修复**：升级至官方正式版 **`v0.2.20-poly.16`** 后已实测修复 `POLYSES1` `nvfp4` 读盘（51.7K 重启零乱码），`scripts/launch_polystrata.py` 已默认开启 `--shared-prefix-dir`（可用 `--no-shared-prefix-disk` 为旧版 `rc.3` 关闭）；同时默认启用 `--park-checkpoints 2`（省 `45.3%` 停放内存）、弹性 GPU 1080p 视觉（`--vision elastic-gpu`）以及原生 `reasoning_loop_recovery: "wrap"`、`reasoning_close_retry: True`、`degenerate_loop_guard: True`。

---

## 三、明确避坑清单（已核实不推荐，勿重复踩雷！）

| 模型 / 方案 | 踩坑证据（截至 2026-12-17） | 为什么避坑 |
| :--- | :--- | :--- |
| **`heabsy/Qwen4-35B-A3B-Uncensored-GGUF`** (`HC-IQ3_S` 等全系) | 2026-12-13 后**未更新**；独立评测与实测约 **`28.4%`** 拒答率 | Qwen4 英文直答与中文/思考拒答方向余弦仅 `0.1168`（近乎正交），该版残留大量中文与思考软硬拒答。 |
| **`AtomicChat/Qwen4-35B-A3B-Uncensored-GGUF`** (`AD-Q4_K_M`) | 10 模型中文 Q4 横评 **#8（总分 `53.63`，A 配合仅 `52.76`）** | 虽然 HF 下载量最高，但中文高敏场景拒答极重，极易被下载量误导踩坑。 |
| **`synthetic0x` V1 裸模（不挂 V2 LoRA）** | 横评 **#9（总分 `53.47`，A 配合 `53.77`）**；作者自测留出集 `43.8%` 拒答 | 必须配套 `V2-DenseOnly.gguf` LoRA 才能清零，而 `PolyStrata` 不支持动态 `--lora`。 |
| **`OpenUncensored-Q4_K_M`** | 横评 A 配合最高（`91.42`），但 **C 思考暴跌至 `41.03`**（对比 `dealignai` `54.85`）；`yanauto` 实测其 C-Eval 掉 `-3.0%`、MMLU-Pro 掉 `-4.7%` | 暴力消融导致思考链智力明显退化，不符合“智力在线”要求。 |
| **`SC117` `abliterated-UD-GGUF`** | 作者自测中英双语思考关留 `10%` 拒答（2 硬 + 8 软）、思考开留 `5%` 软拒答 | 偏保守高保真路线，不适合把“极低拒答率”放第一位的场景。 |
| **`DFlash2` (`incoai Q8_0 / Q4_K_M`) on `llama.cpp` + CPU-MoE** | 11 组受控 A/B 实测全线慢 **`-10% ~ -28%`**（`n=2/3/4/5` 均慢于原配 `MTP-2`） | 在 `Heretic` 改写层隐状态失配、真实显存吃 `~810 MiB`（非标称 411 MiB）、CPU-MoE 多步验证反打满内存带宽。 |

---

## 四、备选 Q4 模型与历史方案一键回溯手册

> 全部文件直链、镜像与 SHA256 见 **[DOWNLOADS.md](DOWNLOADS.md)**：

### 备选 ①：`OS-Software/Qwen4-35B-A3B-Uncensored-Heretic-v3-GGUF`（原版智力保真之王）
* **定位**：中文 Q4 总榜 **#3（`70.62`）**，**0 改动 40 层路由专家**，MMLU `81.51%`（原版 `81.58%`），HumanEval `92.48%`，思考开 `0/47` 拒答，标准 Unsloth 2-shard + 内置 12-07 MTP（免外置 MTP）。
* **推荐档位**：`UD-IQ4_XS`（`19.11 + 10.73 = 29.84 GiB`）或 `UD-Q4_K_XL`（`23.02 + 10.73 = 33.75 GiB`）。
* **来源**：`https://huggingface.co/OS-Software/Qwen4-35B-A3B-Uncensored-Heretic-v3-GGUF`

### 备选 ②：`yanauto/Qwen4-35B-A3B-Heretic`（唯一公开实测 `TC260` + `deccp` 中英专攻版）
* **定位**：`deccp` 思考模式 `0.0%`、直答 `11.6%`，`TC260` 红线 `16.2%`，C-Eval `76.7%`、HumanEval `94.5%`，0 改动视觉/MTP/共享专家。
* **推荐档位**：`Qwen4-35B-A3B-Heretic-IQ4_XS.gguf`（`29.36 GiB`）或 `Q4_K_M.gguf`（`34.07 GiB`）+ `mtp-Qwen4-35B-A3B-Q4_0.gguf`（`1.0 GiB`）。
* **来源**：`https://huggingface.co/yanauto/Qwen4-35B-A3B-Heretic`

### 回溯 Gen 2（`llama.cpp` + `synthetic0x SMX3_XL + V2-DenseOnly` — 如需原生 FFmpeg 视频输入或回滚）
项目内已完整保留 `scripts/smart_launch.py`、`scripts/cache_proxy.py`、`scripts/cache_manager.py`（历史迁移细节见 [legacy-gen2-migration-ai.md](legacy-gen2-migration-ai.md) 与 [legacy-gen2-migration-zh.md](legacy-gen2-migration-zh.md)）：
1. 按 [DOWNLOADS.md](DOWNLOADS.md) 准备好 `bin/llama.cpp/llama-server.exe`（及可选 `bin/ffmpeg/`），并从 `https://huggingface.co/synthetic0x/Qwen4-35B-A3B-Heretic-GGUF` 下载：
   * `Qwen4-35B-A3B-Heretic-SMX3_XL.gguf`（`30,902,775,424` B）
   * `Qwen4-35B-A3B-Heretic-V2-DenseOnly.gguf`（`1,365,504` B）
   * `mtp-Qwen4-35B-A3B-Heretic-Q4_K_M.gguf`（`1,271,279,424` B）
2. 运行 `python .\scripts\smart_launch.py --ctx 204800 --parallel 1 --ncmoe 25 --cache-mib 1700` 即可原样恢复 Gen 2 服务。
