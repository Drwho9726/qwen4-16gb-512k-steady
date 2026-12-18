# AMD RX 9000 系显卡（RDNA 4）专属优化思路指南（面向用户与 AI 助手）

> **目标读者**：使用 **AMD Radeon RX 9000 系列（RDNA 4 架构：`gfx1201` / `gfx1200`）** 部署本项目（`PolyStrata` + `Qwen4-35B-A3B Q4_K_M`）的用户及其 AI 编程助手（Claude Code / Cursor / Antigravity / Codex 等）。
> **写作原则**：本项目主干脚本是在 **Windows + NVIDIA RTX 4060 Ti 16GB (`sm_89`, CUDA 13)** 参考平台上实测压测定型的。**AMD RDNA 4 的显存带宽、PCIe 通道、ROCm/HIP 运行时及 `PolyStrata` 内核默认开关与 NVIDIA 截然不同**——切忌盲目照搬 CUDA 参数！请 AI 助手严格按本文的硬件画像、已核实引擎开关（全部核对自 `PolyStrata v0.2.20-poly.16-rc.3` 源码配置表 `settings-register.json`）与受控 A/B 方法论在目标机上做针对性调优。

---

## 一、 先重算 Roofline：AMD RX 9000 系 vs 本项目基线（RTX 4060 Ti 16GB）

| 型号 | 架构目标 | 显存规格 | 显存带宽 *(vs 4060 Ti 288 GB/s)* | Infinity Cache & PCIe | 核心优化矛盾与定位 |
| :--- | :---: | :---: | :---: | :---: | :--- |
| **RX 9070 XT** | `gfx1201` | 16 GB GDDR6 (256-bit) | **`640 GB/s` (2.22×)** | 64 MB IC · PCIe 5.0 | **带宽充沛但 16GB 仍需放 ~40% 冷专家在内存**；GPU 侧算得极快，瓶颈迅速转移到 **CPU 冷专家同步、HIP 队列开销与 KV 存放策略** |
| **RX 9070** | `gfx1201` | 16 GB GDDR6 (256-bit) | **`640 GB/s` (2.22×)** | 64 MB IC · PCIe 5.0 | 同 9070 XT，显存带宽优势几乎完全一致，Decode 理论上限比 4060 Ti 高一倍以上 |
| **RX 9060 XT 16GB** | `gfx1200` | 16 GB GDDR6 (128-bit) | `~320 GB/s` (1.11×) | 32 MB IC · PCIe 5.0 | 带宽与 4060 Ti 接近，但 PCIe 5.0 更宽；适合复刻本项目的 16GB 混合调度 |
| **RX 9060 XT 8GB** | `gfx1200` | 8 GB GDDR6 (128-bit) | `~320 GB/s` | 32 MB IC · PCIe 5.0 | 显存偏紧，需压缩上下文（`131072`）+ 关 GPU 视觉 + 考虑 `UD-IQ4_XS` |
| **Radeon AI PRO R9700** *(工作站)* | `gfx1201` | **32 GB** GDDR6 (256-bit) | **`640 GB/s` (2.22×)** | 64 MB IC · PCIe 5.0 | **32GB 显存可 100% 装下全部 10,496 个 Q4 专家 + MTP + 512K KV（零 CPU 溢出！）**，直接进入纯 GPU 终极形态 |

**核心认知转变**：
* 在 4060 Ti（`288 GB/s` + `PCIe 4.0 x8`）上，最大的天敌是“窄显存带宽”和“窄 PCIe”；
* 在 **RX 9070 / 9070 XT（`640 GB/s` + `PCIe 5.0`）** 上，硬件底子强得多，真正的天敌变成了 **① 操作系统与 ROCm/HIP 驱动栈选择**、**② HIP 后端下默认关闭的 `opt-in` 融合核/门铃优化**、**③ 无法用 CUDA 专属 `--kv nvfp4` 后的替代 KV 路线**。

---

## 二、 严禁照搬 4060 Ti 脚本的 5 个硬差异（AI 适配必改清单）

1. **必须替换引擎二进制与显存查询工具**
   * 下载 `PolyStrata` Releases 中对应的 **ROCm / HIP 构建包**（`strata-poly` HIP 版），而非 CUDA 版（见 [DOWNLOADS.md](DOWNLOADS.md)）；
   * 本项目 [launch_polystrata.py](../scripts/launch_polystrata.py) 中的 `get_system_resources()` 调用了 `nvidia-smi`，在 AMD 上必须改为 `amd-smi` / `rocm-smi`（Linux 下 `strata-poly` 已内置 `STRATA_KERNEL_VRAM_FREE=1` 直接读 sysfs 精确显存，默认生效）。
2. **严禁直接套用 `--kv nvfp4`（CUDA SM80+ 专属！）**
   * 核对 `strata-poly --help` 确认：`--kv nvfp4` 仅限 NVIDIA CUDA SM80+；
   * **AMD HIP 的 KV 替代路线（必须按下面两档做 A/B + 15 分制长文智力核验）**：
     * **高速省内存首选：`--kv q4_0`**（GGML 4-bit KV，体积同样比 `q8_0` 缩小 **`47%`**，在 16GB 9070 XT 上可尝试 **`--kv q4_0 --kv-block-cache 0` 全显存动态池**跑 256K–512K，既免去 5 GiB 锁页内存镜像又避开块缓存回退；**务必先用跨全文大海捞针 + 三跳计算核验 `q4_0` KV 精度是否掉分**！）；
     * **严格高精度保底：`--kv q8_0 --kv-block-cache 4096`**（256K 下在 32GB 主机内存极其稳健；若主机内存有 64GB，可放心上 384K–512K）。
3. **操作系统选择直接决定上限：强烈优先原生 Linux + ROCm（6.4.1+ / 7.x）**
   * **原生 Linux（一等公民）**：
     * `STRATA_QWEN4_PLE_AHEAD=1` 在 Linux 上随 `--ple-direct` 自动生效，且无 Windows `CreateFileA` 非 ASCII 路径坑；
     * 支持完整 VMM `--vram-pool`（含 `STRATA_POLY_STAGE_FIT` 自动裁切预填充暂存区）及 `STRATA_GDN_CHUNKED=1`（Linux `gfx12` 默认开，R9700 实测 `+3.5%`）；
     * 可直接用系统大页（Transparent Huge Pages / hugetlbfs）加速冷专家内存读取。
   * **Windows HIP（可用，但坑更多）**：
     * 同样必须严守本项目 **红线 #11**（`cwd=ROOT` + 纯 ASCII 相对路径，否则 `--ple-direct` 退回 `mmap`）并显式设 `STRATA_QWEN4_PLE_AHEAD=1` + `STRATA_PLE_CACHE_ROWS=4194304`；
     * Windows HIP 显存留白由引擎的 **`STRATA_WDDM_MARGIN_MIB`**（默认 `1024 MiB`）与 **`STRATA_WDDM_OTHERS`** 共同控制，不要强行把 `--vram-reserve-mib` 压得过低；
     * 保留默认的 `STRATA_POLY_WARMUP=1`（9070 XT Windows 实测启动时多花 4s 预热 hipBLASLt，彻底消除首轮请求卡顿）。
   * **WSL2（`/dev/dxg` 无 `/dev/kfd`）**：ROCm 7.2.4 `librocdxg` 存在 VMM 等长映射约束，保持引擎自动启用的 `STRATA_VMM_EQUAL_PIECES` 与 `STRATA_VMM_READDRESS` 行为即可，切勿手动强改。
4. **勿触碰 RDNA 4 已验证的驱动避坑默认项**
   * 引擎在 RDNA 4 上已**自动设置 `DEBUG_HIP_DYNAMIC_QUEUES=0`**（即 `STRATA_HIP_DYNAMIC_QUEUES` 默认保护），用于规避 RDNA 4 动态队列导致的 copy/compute 序列化死锁与卡顿（`#5162 / #5649 / #6127`），**切勿设为 `1`**！
   * RDNA 4 专属默认加速开关（保持默认开启，勿回退）：`STRATA_GFX12_EXP8=1`（`EXP_MODE=8` WMMA 融合分发）、`STRATA_ATTN_MERGE_V2=1`、`STRATA_EXPDEC=1`、`STRATA_EXPDEC_DOWN=1`、`STRATA_SCORES_THREAD=1`、`--prompt-int8`（RDNA3/RDNA4 默认开）。
5. **模型与草稿头通用不变**
   * 主模型 `dealignai-Qwen4-35B-A3B-Q4_K_M.gguf`、经去尾维 `1` 归一化的 `dealignai-mtp-Qwen4-35B-A3B-Q4_K_M.gguf`、`mmproj-Qwen4-35B-A3B-BF16.gguf` **与 NVIDIA 完全通用**；
   * `--draft-screen`（全 248K 2-bit 粗筛草稿头）与 `--draft-head-q4`、`--draft-cache-boost 4` **均已原生支持 HIP**，直接复用即可！

---

## 三、 给 AI 编程助手的 AMD RX 9000 系专属受控 A/B 挖潜清单

> **核心发现（查自 `PolyStrata settings-register.json`）**：多项在 CUDA 上已经默认开启、提速高达 `+10% ~ +23%` 的 Qwen4 底层核，在 **HIP 后端出于保守默认处于 `opt-in`（关闭）状态**！请 AI 在用户机器上**每次只开 1 项**，配合 `STRATA_FREEZE_EXPERTS=1 --window 1` 验完零漂移与稳定性再叠加：

| 优先级 | 候选开关（环境变量 / 参数） | 机制与来源依据 | 适用机型 & 预期方向 |
| :---: | :--- | :--- | :--- |
| **P0** | **`STRATA_QWEN4_BELL=1`** + **`STRATA_POLY_BELL_MULTI=1`** | GPU Doorbell 门铃 + 多行投机验证门铃，消除 partial-VRAM 溢出时 CPU 路由器轮询等待（CUDA 实测路由等待 `2.9ms → 0.2ms`，MTP 提速 `+15%~+23%`） | **RX 9070 XT / 9070 / 9060 XT 16GB 首测必冲！**（9070 XT GPU 算得极快，最怕等 CPU 门铃） |
| **P0** | **`STRATA_POLY_MOE_FUSED=1`** | 2-launch 融合 MoE 分组核（`gate+up+SwiGLU+Q8_1` + Mode-8 LDS down，CUDA 实测 `+15.5%`、0-ULP 一致） | 全系 RX 9000 均值得首测（先验证 HIP 稳定性与零漂移） |
| **P0** | **`--kv q4_0 --kv-block-cache 0`** vs **`--kv q8_0 --kv-block-cache 4096`** | 复刻本项目的“去块缓存”大招：检验 `q4_0` 全显存 KV 能否像 NVIDIA 的 `nvfp4` 一样让 256K–512K 末端速度翻倍且省 5 GiB 内存 | 16GB 9070/9070 XT 必测；**必须同步跑跨全文大海捞针 + 三跳计算校验 `q4_0` 精度** |
| **P1** | **`STRATA_POLY_HIP_GROUPED=1`** | 启用 RDNA 4 矩阵核分组 Prefill（`gemm_iq_f16_grouped`，`gfx11` 默认开、`gfx12` 需 opt-in） | 测长文（8K–256K）Prefill `tok/s` 增幅 |
| **P1** | **`STRATA_POLY_ASYNC_RETURN=1`** | Prefill 结束时异步释放暂存区并边 Decode 边流回专家（CUDA 实测 `+8.2%`） | 适合配合 `--kv-block-cache` 或超长 Prefill 场景 |
| **P1** | **`--draft-screen --draft-cache-boost 4`** + **`STRATA_QWEN4_PLE_AHEAD=1`** + **`STRATA_PLE_CACHE_ROWS=4194304`** | 与 4060 Ti 相同，验证全 248K 粗筛 + 异步 PLE 预取在 HIP + 高带宽卡上的协同增益 | 全系必测（尤其 64GB 内存机器可将 `STRATA_PLE_CACHE_ROWS` 扩至 `8388608` 或测 `--ple-mmap`） |
| **P2** *(仅 32GB R9700 / 双卡)* | **`STRATA_POLY_FULL_GRAPH=1`** + **`STRATA_POLY_TREE=1`** + **`--vision gpu`** | 全部 10,496 专家驻留显存（`all_cached()`）后，解锁整模型单图 Graph + 无损 Lattice-DDTree 树状验证 + 视觉进 GPU | **32GB R9700 专属终极形态**（16GB 卡勿开） |

---

## 四、 给 AI 的落地调试 SOP（防翻车流程）

1. **先跑基线体检**：确认 ROCm / HIP 版本、`gfx1200/gfx1201` 识别正常，用最稳基线（`--ctx 262144 --kv q8_0 --kv-block-cache 4096 --vram-pool --ple-direct --draft-screen --draft-cache-boost 4`）跑通短代码 + 中文思考 + 128K 长文，记录基线速度、余显存与进程内存；
2. **逐项 A/B 解锁 HIP `opt-in` 核**：按上表 `P0 → P1` 顺序单项开关，记录每一项的净提速，**任何一项出现降速、报错或 `STRATA_FREEZE_EXPERTS=1` 输出不一致即刻证伪淘汰**；
3. **测试上下文悬崖与 KV 精度**：在 `256K / 384K / 512K` 对比 `--kv q4_0` 全显存 vs `--kv q8_0`，务必跑多针召回 + 跨分片条件运算 + 埋藏代码排错，确认智力不掉再定型默认上下文；
4. **重视 CPU 与内存侧配合**：RX 9070 XT 带宽高达 `640 GB/s`，冷专家只要多落到 CPU 就会成短板——确保 `--threads` 填**真实物理核数**（别填超线程数），开启系统大页，并通过真实日常对话养熟 `logs/polystrata_expert_profile.prof` 把 VRAM 专家命中率推到 `96%+`！
