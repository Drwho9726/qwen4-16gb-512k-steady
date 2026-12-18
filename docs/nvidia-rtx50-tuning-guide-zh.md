# NVIDIA RTX 50 系显卡（Blackwell `sm_120`）专属优化思路指南（面向用户与 AI 助手）

> **目标读者**：使用 **NVIDIA GeForce RTX 50 系列（Blackwell 架构 `sm_120`：RTX 5060 Ti / 5070 / 5070 Ti / 5080 / 5090 / 5090 D）** 部署本项目（`PolyStrata` + `Qwen4-35B-A3B Q4_K_M`）的用户及其 AI 编程助手。
> **写作原则**：本项目在 **RTX 4060 Ti 16GB (`sm_89`, `288 GB/s`, `PCIe 4.0 x8`)** 参考平台上已经跑出 512K 短对话 `99–129 tok/s`、488K 满载 `76–98 tok/s`；而 **RTX 50 系不仅显存带宽跃升至 `1.56× ～ 6.22×`、升级 PCIe 5.0，还独享第 5 代原生硬件 FP4 Tensor Core 与一系列 `sm_120` 专属内核**。本文全部参数与开关均核对自 `PolyStrata v0.2.20-poly.16-rc.3` 的 `settings-register.json`，供 AI 助手直接延伸挖潜。

---

## 一、 先重算 Roofline：RTX 50 系各档位的本质瓶颈完全不同

| 型号 | 显存规格 | GDDR7 带宽 *(vs 4060 Ti 288 GB/s)* | PCIe 接口 | **本质瓶颈与最优策略** |
| :--- | :---: | :---: | :---: | :--- |
| **RTX 5060 Ti 16GB** | 16 GB GDDR7 | **`448 GB/s` (1.56×)** | PCIe 5.0 x8 | 显存容量与 4060 Ti 同级（~60% 专家进显存），直接继承本项目 `512K + nvfp4` 全显存方案即可再吃 +40%~55% 带宽红利 + `sm_120` 专属核 |
| **RTX 5070 12GB** | 12 GB GDDR7 | **`672 GB/s` (2.33×)** | PCIe 5.0 x16 | **带宽极猛但显存少 4GB**（仅约 ~40%–45% Q4 专家驻留显存）：**核心矛盾是降低冷专家溢出率**，优先配合 `--hc-fp8`、`256K` 上下文、`UD-IQ4_XS`（或 `Q4_K_M` + 养熟专家画像）+ 强多核 CPU |
| **RTX 5070 Ti / 5080 16GB** | 16 GB GDDR7 | **`896–960 GB/s` (3.1–3.3×)** | PCIe 5.0 x16 | **GPU 算力/带宽严重过剩，瓶颈彻底转移到 ~40% CPU 冷专家！** GPU 跑完热专家仅需数毫秒，CPU 每多漏 1 个冷专家都会显著拉低均值——必须极限榨干显存专家槽数 + 压低主机内存/大页延迟 |
| **RTX 5090 / 5090 D 32GB** | **32 GB GDDR7** | **`1,792 GB/s` (6.22×!!)** | PCIe 5.0 x16 | **彻底终结 CPU 溢出（`all_cached() = True`）！** 主模型核心 `20.5 GiB` + 12-07 MTP `1.2 GiB` + 512K~1M `nvfp4` KV + `mmproj-BF16` **100% 装进 32GB 显存**（14.3 GiB PLE 走 `--ple-direct` 或 64GB+ 内存直驻），直接解锁纯 GPU 全图 + 树状投机 + 满血 1M 上下文！ |

---

## 二、 RTX 50 系（`sm_120`）独享的 Blackwell 引擎武器库（查自 `settings-register.json`）

> 相比 RTX 40 系（`sm_89`），以下特性在 RTX 50 系上是**硬件级原生加速**，请 AI 助手针对不同显存档位按序做受控 A/B 验证：

### 1. 全系 RTX 50（12GB / 16GB / 32GB）都值得测试的 `sm_120` 专属开关
* **`STRATA_POLY_LM_HEAD_SM120=1`**（**强烈首测！严格 0-ULP 无损！**）：
  * 专为 Blackwell `sm_120` 调优的 **0-ULP 精确 4-bit bit-plane LM head 筛选 + Stage 2 精确重打分**（覆盖 `Q6_K / Q4_K / Q5_K / Q8_0`，CUDA Graph 可捕获，内置 `512 MiB` 空闲显存保护）。直接大幅压缩 `dealignai` 每步必读的 `397.9 MiB Q6_K output.weight` 延迟，**零精度损失**！
* **`--hc-fp8`（`STRATA_POLY_HC_FP8=1`）**：
  * 在 `sm_120a` 上运行原生 FP8 Tensor Core 超连接核，将每步必读的 `331.8 MiB` BF16 超连接门控砍半至 **`~166 MiB`**，**白多腾出 ~90 个 Q4 专家槽**并降 ~8% 稠密带宽——对 **12GB 5070 / 16GB 5070 Ti / 5080** 尤为划算（每多 1 个显存专家槽收益极高）。
* **`STRATA_DF_PDL=1`** 与 **`STRATA_SM120_PERF=1`**：
  * `sm_90+ / sm_120` 专属 Programmatic Dependent Launch（核间启动重叠）与比特级 `sm_120` 加速核（严格 bit-exact）。
* **级联草稿新路线：`--dmtp <DIR> --dmtp-weights nvfp4`**：
  * 不同于在 `llama.cpp` 上被证伪的旧版 DFlash2，`PolyStrata` 原生支持 Qwen4 **DMTP 级联草稿器**，且在 `sm_120+` 上默认走 **原生硬件 `nvfp4` 权重** + **`STRATA_POLY_DMTP_PDL=1`**（PDL 核间重叠）+ 单 CUDA Graph；如果目标机器愿意额外拉取 DMTP 权重，可在 RTX 50 系上专门做一轮 DMTP vs 12-07 MTP 的同题 A/B（若显存吃紧可加 `STRATA_POLY_DMTP_CB_Q4=1` 再省 `~183 MiB`）。
* **原生硬件 NVFP4 权重路线（`STRATA_POLY_NVFP4_FAST=1` + `STRATA_PREFILL_NVFP4=w4a4x2`）**：
  * 4060 Ti (`sm_89`) 上无法享受硬件 FP4 权重，只能用 `Q4_K_M`；而 **RTX 50 系具备硬件 `w4a4` / `w4a4x2` Tensor Core**！如果未来去审查社区发布了高质量的 `dealignai` / `Heretic-v3` **原生 NVFP4 量化版**（务必先核验中文拒答率与 KL 散度），在 RTX 50 系上切换 NVFP4 权重能同时把专家体积再压小 ~10%–15% 并让 Prefill 吞吐飙升！

### 2. RTX 5090 / 5090 D 32GB 独享的“全显存（`all_cached()`）终极武器”
当全部 10,496 个专家都在 32GB 显存里时，请 AI 直接测试开启：
1. **`STRATA_POLY_FULL_GRAPH=1`**：整模型单图 CUDA Graph（4090 D 实测无损 `+8.2%`）；
2. **`STRATA_POLY_MEGA_GRAPH=1`**（配 DFlash2 / DMTP）：将 verify → draft 直接在 GPU 侧事件串联，彻底消灭主机 CPU 往返气泡；
3. **`STRATA_POLY_TREE=1`**：无损 Lattice-DDTree `B<=8` 树状投机验证；
4. **`--vision gpu`**：把 `0.84 GiB` 的 `mmproj-BF16` 视觉投影器也直接常驻显存，识图从 ~2.5s 缩至百毫秒级；
5. **上下文与精度双双解锁**：
   * 32GB 显存不会触发 16GB 卡上的 `512K` 专家挤出悬崖，**可直接冲击满血原生 `1M`（`--ctx 1048576 --kv nvfp4`）**，或者在 `512K` 下升回严格逐比特无损的 `--kv q8_0 --kv-block-cache 0`（512K `q8_0` 仅 5.3 GiB，32GB 显存全装完还富余！）；
   * 若追求极致智商保真，甚至可以把模型从 `Q4_K_M` 升级到 `Q5_K_M` / `Q6_K`（或配合 `STRATA_POLY_MXFP8_EXPERTS=1` 把 `Q8_0` 专家加载转为 `sm_120a` 硬件 `MXFP8` 块缩放 Tensor Core 运行！）。

---

## 三、 RTX 50 系实测避坑清单（防 AI 踩进“看似合理实则负优化”的坑！）

以下红线均来自 `PolyStrata` 官方 Blackwell 实测记录与本项目 Windows 实测：
1. **⚠️ 了解默认开启的 `STRATA_ADAPT_FETCH=2`**：
   * 在所有显存 ≤ 16GB 的 `sm_120` 卡（RTX 5050 ~ 5080 及移动端）上，`strata-poly` 会**默认自动开启 `STRATA_ADAPT_FETCH=2`**（提速但**非逐比特确定性**）。AI 做严格零漂移回归对比时，务必先显式设 `STRATA_ADAPT_FETCH=0` 再比对 SHA256！
2. **❌ 严禁盲开 `STRATA_KV_PREFETCH=1` 与 `STRATA_PCIE_AUTO_CANON=1`**：
   * `PolyStrata` 官方在 RTX 5070 上实测证实：`STRATA_KV_PREFETCH=1` 反而慢 **`-4% ~ -5%`**；Windows 下 `STRATA_PCIE_AUTO_CANON=1` 反而慢 **`-3%`**。
3. **❌ 16GB 5070 Ti / 5080 切勿因为带宽高就改回 `--kv q8_0 --kv-block-cache 4096`**：
   * 块缓存不仅吃 5.3 GiB 锁页内存、回退 `STRATA_QSA_V3` 融合核，还会放大长文末端掉速；在 16GB 卡上应继续坚持本项目已验证的 **`--ctx 524288 --kv nvfp4 --kv-block-cache 0`**（全显存动态 KV 池），实测 488K 仍能 `15/15` 智力满分且空载仅占 `9.8 GiB` 内存！
4. **❌ 严守 Windows 路径与驱动底线**：
   * RTX 50 系必须使用 **CUDA 12.8 / 13.x** 对应的 `PolyStrata` 构建包与最新驱动；
   * Windows 下继续严守 `cwd=ROOT` + 纯 ASCII 相对路径（防 `DirectFile error 3`）+ `STRATA_QWEN4_PLE_AHEAD=1`；
   * **强烈建议在 5070 / 5070 Ti / 5080（有 CPU 冷专家溢出的卡）上开启 Windows 2MB 大页**（管理员运行 `bin\polystrata\terminal\tools\windows\enable_large_pages.ps1` 并注销重登），并按机器内存大小优化 PLE：
     * 主机 32GB 内存：保持 `--ple-direct` + `STRATA_QWEN4_PLE_AHEAD=1` + `STRATA_PLE_CACHE_ROWS=4194304`；
     * 主机 **64GB+ 内存**：可实测对比 `--ple-mmap`（14.3 GiB PLE 全常驻 DDR5 零盘读）vs `--ple-direct + 8M 行缓存`，择优锁定！

---

## 四、 按显卡型号的一键起步调优速查表（给 AI 的起点）

| 显卡与内存配置 | 推荐起步参数（基于 [launch_polystrata.py](../scripts/launch_polystrata.py) 扩展） | 后续重点 A/B 实验项 |
| :--- | :--- | :--- |
| **RTX 5060 Ti 16GB** + 32GB RAM | 直接沿用本项目默认 `512K + --kv nvfp4 --kv-block-cache 0 --vram-reserve-mib 832 --draft-screen --draft-cache-boost 4` + `PLE_AHEAD=1` | 叠加 `STRATA_POLY_LM_HEAD_SM120=1`、`--hc-fp8`、Windows 2MB 大页 |
| **RTX 5070 Ti / 5080 16GB** + 32–64GB RAM | 同上 `512K + --kv nvfp4 --kv-block-cache 0` + **`--hc-fp8`**（多抢 ~90 个专家槽缓解 CPU 短板）+ `STRATA_POLY_LM_HEAD_SM120=1` | 优先开 2MB 大页 + 养熟 `expert_profile.prof`；64GB 内存测 `--ple-mmap`；测 DMTP (`--dmtp-weights nvfp4`) |
| **RTX 5070 12GB** + 32GB RAM | `--ctx 262144 --kv nvfp4 --kv-block-cache 0 --vram-reserve-mib 768 --hc-fp8` + `STRATA_POLY_LM_HEAD_SM120=1` | 实测 `Q4_K_M` vs `UD-IQ4_XS`（12GB 卡上多装 ~10% 专家收益极大）+ 2MB 大页 |
| **RTX 5090 / 5090 D 32GB** + 32–64GB RAM | `--ctx 524288 --kv q8_0 --kv-block-cache 0 --vision gpu`（或 `--ctx 1048576 --kv nvfp4 --vision gpu`）+ `STRATA_POLY_FULL_GRAPH=1` + `STRATA_POLY_LM_HEAD_SM120=1` + `STRATA_POLY_TREE=1` | 测试满血 1M 上下文无降速、DMTP + `STRATA_POLY_MEGA_GRAPH=1`、以及升级 `Q5_K_M / Q6_K` 或 `MXFP8` 更高精度权重 |
