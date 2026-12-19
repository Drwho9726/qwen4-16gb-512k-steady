# Changelog

所有重要变更记录在此文件。格式参考 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，版本号遵循语义化版本。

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
