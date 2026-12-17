# Changelog

所有重要变更记录在此文件。格式参考 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，版本号遵循语义化版本。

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
