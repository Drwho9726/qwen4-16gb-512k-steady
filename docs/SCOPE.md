# Scope, Privacy & Licensing Boundaries

本文档明确说明 `qwen4-16gb-512k-steady` 仓库包含什么、不包含什么，以及隐私、安全与基准数据边界。

## 1. 仓库包含的内容（First-Party Assets）

- **Gen 3.6 主力启动器（`scripts/launch_polystrata.py`）**：以纯 ASCII 相对路径与 `cwd=ROOT` 驱动官方正式版 `PolyStrata v0.2.20-poly.16`（`strata-poly.exe` / `strata-vision.exe` / `terminal/serve/server.py`），激活 512K 全显存动态 `--kv nvfp4 --kv-block-cache 0`（融合 `STRATA_QSA_V3` Tensor Core 核）、Windows 异步预取 `--ple-direct`（`STRATA_QWEN4_PLE_AHEAD=1` + `4M` 热行缓存）、全 248K 无损草稿粗筛（`--draft-screen --draft-cache-boost 4`）、`--park-checkpoints 2`（停放内存立省 `45.3%`）、`poly.16` 已修复的 `POLYSES1` `--shared-prefix-dir` 持久化（可用 `--no-shared-prefix-disk` 关闭）、原生思考防循环/闭合重试保护、全局单专家显存池、Radix/10 GiB 异步磁盘会话缓存与弹性按需 GPU 1080p 视觉（`--vision elastic-gpu`，平时 0 显存，闲置 `120s` 自动归还）。
- **跨显卡优化指南**：面向 **AMD RX 9000（RDNA 4）** 的 [amd-rx9000-tuning-guide-zh.md](amd-rx9000-tuning-guide-zh.md) 与面向 **NVIDIA RTX 50（Blackwell）** 的 [nvidia-rtx50-tuning-guide-zh.md](nvidia-rtx50-tuning-guide-zh.md)。
- **Xet 兼容断点下载与 MTP 头部修复工具（`scripts/download_model.py`）**：支持 16 线程 Range 断点续传、SHA256 核验与无损去除 MTP GGUF 尾部冗余维度 `1`（`squeeze_mtp_header()`）。
- **备用 Gen 2 `llama.cpp` 缓存网关（`scripts/smart_launch.py`、`scripts/cache_proxy.py`、`scripts/cache_manager.py`）**：纯 Python 标准库实现，保留用于可选回溯或原生 FFmpeg 视频输入，提供 OpenAI/Anthropic 兼容转发、10 GiB LRFU 磁盘 KV/响应缓存、多槽亲和调度、64 有界 FIFO 队列、SSE 心跳、HTTP 429 背压与 Single-Flight 合流。
- **辅助工具、Windows 一键启停与零硬件依赖测试**：`wait_health.py`、`smoke_test.py`、`inspect_gguf_header.py`、`tune_benchmark.py`、`check_system.ps1`、`一键启动服务.bat`、`一键关闭服务.bat`、`tests/` 及完整中文/英文文档（含 [DOWNLOADS.md](DOWNLOADS.md) 明确下载清单）。

## 2. 仓库不包含的内容（Excluded by Design）

为遵守 Git 体积限制、第三方软件/模型许可证及个人数据隐私红线，以下内容**永远不进入仓库或提交历史**：

| 排除目录 / 文件 | 排除原因 | 获取或生成方式 |
|---|---|---|
| `models/*.gguf` | 体积达 0.84–35 GB，且受上游模型许可约束 | 通过 `scripts/download_model.py` 或 [DOWNLOADS.md](DOWNLOADS.md) 直链自行下载 |
| `bin/polystrata/*` | 第三方 CUDA 13 预编译引擎与 `terminal/` 运行时，体积大且区分驱动版本 | 按 [DOWNLOADS.md](DOWNLOADS.md) 从 `simplexai-labs/PolyStrata` Releases 下载解压 |
| `bin/llama.cpp/*` | 包含 NVIDIA CUDA 专有运行时 DLL（禁止随仓库二次打包） | 可选备用：从 `ggml-org/llama.cpp` Releases 下载或源码编译 |
| `bin/ffmpeg/*` | 静态构建多采用 GPL/LGPL 许可，避免许可传染 | 可选备用：按需从官方或 `winget` 获取（仅备用视频输入需要） |
| `cache/*` | 存储用户真实历史对话 KV 状态快照、Radix/磁盘会话缓存与问答内容，**高度敏感** | 本地运行后自动生成，`.gitignore` 强制排除 |
| `logs/*.log`、`*.mct`、`*.prof`、`polystrata_runtime.json`、`expert_profile.json` | 包含本机路径、运行轨迹与个人热点专家统计 | 本地运行后自动生成；仓库仅保留 3 行通用示例 `logs/habit_prompts.txt` |
| `backups/` | 本机阶段性配置备份快照，可能含本机脚本副本 | `.gitignore` 强制排除，绝不入库 |

## 3. 隐私与脱敏声明

- 公开仓库不含作者真实姓名、邮箱、电话、本机 Windows 用户名、个人绝对路径、私有代理端口或本地磁盘分区信息。
- `tests/test_repo_hygiene.py` 在每次测试与 CI 中自动扫描仓库文本文件与目录，拦截意外引入的个人路径、运行时大文件或批处理换行符错误。

## 4. 基准数据诚实声明

- `README.md`、[model-evolution-archive-zh.md](model-evolution-archive-zh.md) 与 [hardware-tuning-report-zh.md](hardware-tuning-report-zh.md) 中的实测速度（tok/s）、显存占用与拒答率均基于参考消费级桌面平台（Windows 11 Pro 64-bit / RTX 4060 Ti 16GB / Ryzen 7 9700X / 32 GB DDR5-6000 / NVMe SSD）实测记录，并非跨机器通用保证值。
- 本仓库不修改、不重新分发底层 `PolyStrata` 或 `llama.cpp` 编译产物。
