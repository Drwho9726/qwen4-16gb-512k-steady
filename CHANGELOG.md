# Changelog

所有重要变更记录在此文件。格式参考 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，版本号遵循语义化版本。

## [0.5.0] - 2026-12-23

### Added

- **默认模型切换为 `OS-Software/Swift-Qwen4-35B-A3B-Uncensored-Heretic-GGUF`（`UD-Q4_K_XL`，`33.75 GiB` 双分片，Gen 3.8 / Gen 3.9）**：保留 `ukisai/Swift-Qwen4-35B-A3B` 精炼推理效率，**解决「雷霆大思考」冗长兜圈**（仅改 44 个 2D 投影张量、0 改动 40 层路由专家、30 个内置 `Q5_K` MTP 张量逐位保留）。
- **双模型预设与隔离缓存**：`scripts/launch_polystrata.py` 新增 `MODEL_PRESETS` 与 `--model-preset swift|dealignai`（默认 `swift`，一键回退 `dealignai Q4_K_M` + 外挂 `12-07` MTP），分别使用独立 `pack_*` / `logs/polystrata_*_profile.prof` / `cache/polystrata_*` 目录，零互相污染。
- **Gen 3.9 / Gen 3.10 MTP 与 Leviathan 精确无损拒绝采样**：默认启用 `--snap-dtype bf16`（`Top-1 = 100.0%`）、`--vram-reserve-mib 896`（有效余量 `976 MiB`）、`STRATA_PLE_THREADS=8`、`STRATA_POLY_MTP_CUM_SCALE=0.70`（`256 tok` 从 `86.3` 提至 **`92.8–96.9 tok/s`，`+12.3%`**）以及 **`--leviathan --stochastic-mtp --draw-temp 1.2`**（新增 `--leviathan auto|on|off`、`--no-stochastic-mtp`、`--draw-temp`；`512 tok` 实测最高 **`104.3 tok/s`**，接受率 `333/485 = 68.7%`）。
- **完整下载清单校验**：`docs/DOWNLOADS.md` 补充 `Swift UD-Q4_K_XL` 双分片与 `mmproj-BF16` 官方/镜像直链及精确 SHA256。

### Changed

- 同步更新 `一键启动服务.bat`、`scripts/check_system.ps1`（移除本机硬编码 Python 路径，保持仓库卫生测试通过）、`README.md`、`README_EN.md` 与单元测试 `tests/test_polystrata_and_downloader.py`。

## [0.4.0] - 2026-12-22

### Added

- **弹性按需 GPU 1080p 视觉（Gen 3.6 默认）**：`scripts/launch_polystrata.py` 默认视觉模式切换为 **`--vision elastic-gpu`**（新增 `--vision-max-tokens 2048`、`--vision-elastic-mib 1472`、`--vision-idle-s 120` 与可测 `build_vision_cfg()`），纯文本平时 **0 显存占用**，发图按需借用 `1,472 MiB`，热图纯编码 **`0.48 s`（`45.6×`）**、端到端 **`2.95 s`（`8.1×`，同图缓存 `0.22 s`）**、首图冷启 **`19.31 - 19.79 s`（快 `24% - 26%`）**，闲置 `120 s` 自动卸载归还显存（保留 `cpu` / `gpu` / `off` 选项）。
- **无损停放检查点瘦身（Gen 3.5 默认）**：新增 **`--park-checkpoints 2`**（`0` 保留全部），16K 对话从 `557.7 MiB` 降至 **`305.1 MiB`**（省 **`45.3%`**，2 GiB 内存多放 **`1.83×`** 条对话）。
- **实测对比榜单入档**：在 `README.md`、`README_EN.md`、`docs/hardware-tuning-report-zh.md` 与 `docs/model-evolution-archive-zh.md` 补全 Stage 0 (`rc.3`) → Stage 3 (`poly.16`) 14 项指标对照表及 `Gen 2 → Gen 3.0 → Gen 3.6` 大周期累计提升表（冷启动 `27.0 s → 19.6–21.6 s` 快 `20%–27%`、空载内存 `11.51 → 10.37–10.48 GiB`、短代码 `124.4–133.7 tok/s`、`high` 数学思考 `126.0–133.2 tok/s`、54K Prefill `2,161 tok/s` / Decode `140.8 tok/s`、跨重启 51.7K 长前缀 `0.78 s` 快 `~29×`）。

### Changed

- **升级至官方正式版 `PolyStrata v0.2.20-poly.16`（Gen 3.4）**：正式版已修复 `--kv nvfp4` 下 `POLYSES1` 共享前缀磁盘重载损坏 Bug（51.7K 重启 `0.78 s` 零乱码，相比重算 `22.8 s` 快 `~29×`），`scripts/launch_polystrata.py` 默认重新开启 `--shared-prefix-dir` 持久化并将开关调整为 `--no-shared-prefix-disk`（回退旧版 `rc.3` 时传参关闭）。
- **增补 3 项已证伪方案档案**：在 `docs/hardware-tuning-report-zh.md` 记录淘汰 `--stage-ring 1 --stage-next 1`、`--snap-dtype bf16` 与 `Piggy12/Qwen4-35B-A3B-dmtp`（`q8`）的实测证据，避免重复踩坑。
- **保留开源仓既有更新**：完整保留 `MITNC-1.0` 许可标识与 `OpenCode` 关联开源生态集成说明；同步更新 `README.md`、`README_EN.md`、`AGENTS.md`、`CLAUDE.md`、`docs/DOWNLOADS.md`、`docs/SCOPE.md`、`docs/deployment-guide-zh.md`、`docs/model-evolution-archive-zh.md`、`NOTICE.md`、`pyproject.toml`、`CITATION.cff` 与单元测试。

## [0.3.1] - 2026-12-19

### Fixed

- **规避 `--kv nvfp4` 下 PolyStrata `POLYSES1` 共享前缀读盘损坏 Bug**：`scripts/launch_polystrata.py` 在 `--kv nvfp4` 模式下默认保持 `--shared-prefix-mib 1024` 纯内存共享前缀复用、跳过 `--shared-prefix-dir` 落盘持久化（新增 `--shared-prefix-disk` 按需显式开启；`q8_0` 等非 `nvfp4` KV 格式仍照常启用磁盘持久化）。

### Added

- **原生思考防循环、闭合重试与退化循环守卫**：`scripts/launch_polystrata.py` 新增 `--reasoning-loop-recovery`（`wrap|recover|stop|off`，默认 `wrap`）与可选全局 `--reasoning-budget`（默认 `0` 无全局截断），并在生成的 `PolyStrata` 服务端配置中默认启用 `reasoning_loop_recovery: "wrap"`、`reasoning_close_retry: True` 与 `degenerate_loop_guard: True`。
- **可测配置构造与扩展单元测试**：抽离 `should_use_shared_prefix_disk()` 与 `build_server_config()`，在 `tests/test_polystrata_and_downloader.py` 中新增 `nvfp4`/`q8_0` 共享前缀落盘策略及思考防循环/预算配置回归测试；同步更新 `AGENTS.md`（升级为 13 条工程红线）、`CLAUDE.md`、`README.md`、`README_EN.md` 与归档文档。

## [0.3.0] - 2026-12-18

### Added

- **Gen 3.3 512K 全段稳速不掉速架构**：`scripts/launch_polystrata.py` 默认升级为 **`--ctx 524288 --kv nvfp4 --kv-block-cache 0 --vram-reserve-mib 832`**（原生未旋转 `NVFP4-G16` 压缩 512K KV `47.1%` 至 `~2.6 GiB`、取消 5.3 GiB 锁页内存镜像、全程启用融合 `STRATA_QSA_V3` Tensor Core 核，488K 满载末端依然 **`76.5–97.6 tok/s`**、空载内存降至 **`9.77–10.27 GiB`** 且跨 488K 严苛智力测试 `15/15` 满分）。
- **Windows 异步 PLE 预取与全 248K 无损草稿粗筛**：默认启用 `STRATA_QWEN4_PLE_AHEAD=1` + `STRATA_PLE_CACHE_ROWS=4194304`（~400 MB 热行缓存，比特级零漂移 `+8.4%`）及 `--draft-screen --draft-cache-boost 4`（支持 `--draft-mode screen|vocab|none`、`--ple-cache-rows`、`--no-ple-ahead`）。
- **新增 2 份跨显卡专属优化指南**：`docs/amd-rx9000-tuning-guide-zh.md`（AMD RDNA 4 `gfx1200/gfx1201` ROCm/HIP 适配、HIP `opt-in` 门铃/融合核清单与 `q4_0/q8_0` KV 路线）与 `docs/nvidia-rtx50-tuning-guide-zh.md`（NVIDIA Blackwell `sm_120` 分档 Roofline、`LM_HEAD_SM120` / `--hc-fp8` / DMTP / 5090 32GB 全图与 1M 满血配置）。
- **增强单元测试与仓库卫生防护**：`scripts/launch_polystrata.py` 抽离可测 `build_launch_env()`，`tests/test_polystrata_and_downloader.py` 新增 512K NVFP4 / `PLE_AHEAD` / `--draft-screen` / `q8_0` 块缓存回退测试，`.gitignore` 与 `tests/test_repo_hygiene.py` 拦截本地 `backups/` 目录。

### Changed

- **项目重命名与定位聚焦**：仓库名称由 `qwen4-local-swarm-gateway` 更名为 **`qwen4-16gb-512k-steady`**，主文档、元数据（`pyproject.toml`、`CITATION.cff`、`.zenodo.json`、`NOTICE.md`、`docs/SCOPE.md`）聚焦“单张 16GB 消费级显卡 512K 全段稳速不掉速本地推理”，同时完整保留备用 `llama.cpp` 缓存网关与 FFmpeg 视频支持。
- **同步全部批处理与文档**：更新 `一键启动服务.bat`、`scripts/start_1~4*.bat`、`scripts/wait_health.py`、`README.md`、`README_EN.md`、`AGENTS.md`、`CLAUDE.md`、`docs/deployment-guide-zh.md`、`docs/model-evolution-archive-zh.md`、`docs/hardware-tuning-report-zh.md`（增补 Gen 3.1/3.2/3.3 及 `200K–1M` 满载实测账本）与 `docs/DOWNLOADS.md`。

## [0.2.0] - 2026-12-17

### Added

- **Gen 3 主力引擎基建 `scripts/launch_polystrata.py`**：支持 `PolyStrata v0.2.20-poly.16-rc.3`（`strata-poly.exe` / `strata-vision.exe` / `terminal/serve/server.py`），以 `cwd=ROOT` + 纯 ASCII 相对路径激活 `--ple-direct` NVMe 直读、无损 200K `--kv q8_0 --kv-block-cache 4096`、全局单专家显存池、Radix 前缀复用、10 GiB NVMe 异步磁盘缓存与 CPU 按需视觉编码。
- **独立外部大型文件下载清单 `docs/DOWNLOADS.md`**：明确列出 `PolyStrata` 引擎、`dealignai Q4_K_M` 全套权重、高质量 Q4 备选仓库及 Gen 2 回溯组件的官方直链、国内镜像直链、精确字节数、SHA256 与校验命令。
- **三代演进与历史归档文档**：新增 `docs/model-evolution-archive-zh.md`（含中文/思考拒答避坑黑名单与一键回溯手册）、`docs/legacy-gen2-migration-ai.md` 与 `docs/legacy-gen2-migration-zh.md`。
- **新增单元测试 `tests/test_polystrata_and_downloader.py`**：覆盖 `launch_polystrata.build_engine_args` 纯 ASCII 相对路径约束、`download_model.squeeze_mtp_header()` 合成 GGUF 无损去尾维回归测试，以及 `wait_health` PolyStrata `/health`/`/props` 检测。

### Changed

- **模型下载器升级 `scripts/download_model.py`**：切换至 `dealignai/Qwen4-35B-A3B-UNCENSORED-GGUF`（`Q4_K_M` + 12-07 `mtp-Q4_K_M` + `mmproj-BF16`），采用 `requests.Session` 兼容 Hugging Face Xet Storage CDN、自动校验 SHA256，并内置 `squeeze_mtp_header()` 无损去除 MTP 尾部冗余维度 `1`。
- **一键启停与快捷脚本切换至 Gen 3**：更新 `一键启动服务.bat`、`一键关闭服务.bat`、`scripts/start_1~4*.bat`、`scripts/wait_health.py` 与 `scripts/check_system.ps1`；移除已淘汰的 Gen 1 `scripts/download_hc_iq3_s.bat`。
- **备用 `llama.cpp` 启动器同步 Gen 2**：`scripts/smart_launch.py` 更新支持 `-lm none -lzm auto`、`--lora-scale`（相对路径规避 Windows 盘符冒号解析问题）、外部 `--no-mtp` 与单通道默认调度。
- **依赖与文档全面同步**：更新 `README.md`、`README_EN.md`、`AGENTS.md`（升级为 12 条实测工程红线）、`CLAUDE.md`、`requirements.txt`、`NOTICE.md`、`docs/SCOPE.md`、`docs/deployment-guide-zh.md`、`docs/dependency-replacement-guide-zh.md`、`docs/hardware-tuning-report-zh.md` 与 `docs/model-selection-notes-zh.md`。

## [0.1.0] - 2026-12-14

### Added

- 初始开源版本：基于 `llama.cpp` 的自适应显存调度启动器 `scripts/smart_launch.py`、纯标准库透明缓存与多槽蜂群网关 `scripts/cache_proxy.py` + `scripts/cache_manager.py`、Windows 一键启停脚本、中英双语文档与零硬件依赖单元测试。
