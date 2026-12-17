# Scope, Privacy & Licensing Boundaries

本文档明确说明 `qwen4-local-swarm-gateway` 仓库包含什么、不包含什么，以及隐私、安全与基准数据边界。

## 1. 仓库包含的内容（First-Party Assets）

- **Gen 3 主力启动器（`scripts/launch_polystrata.py`）**：以纯 ASCII 相对路径与 `cwd=ROOT` 驱动 `PolyStrata`（`strata-poly.exe` / `strata-vision.exe` / `terminal/serve/server.py`），激活真 `--ple-direct` NVMe 直读、无损 200K `--kv-block-cache 4096`、全局单专家显存池、Radix/10 GiB 异步磁盘缓存与 CPU 视觉卸载。
- **Xet 兼容断点下载与 MTP 头部修复工具（`scripts/download_model.py`）**：支持 16 线程 Range 断点续传、SHA256 核验与无损去除 MTP GGUF 尾部冗余维度 `1`（`squeeze_mtp_header()`）。
- **备用 Gen 2 `llama.cpp` 蜂群缓存网关（`scripts/smart_launch.py`、`scripts/cache_proxy.py`、`scripts/cache_manager.py`）**：纯 Python 标准库实现，提供 OpenAI/Anthropic 兼容转发、10 GiB LRFU 磁盘 KV/响应缓存、多槽亲和调度、64 有界 FIFO 队列、SSE 心跳、HTTP 429 背压、Single-Flight 合流与 4 项零显存命中率增强。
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

## 3. 隐私与脱敏声明

- 公开仓库不含作者真实姓名、邮箱、电话、本机 Windows 用户名、个人绝对路径、私有代理端口或本地磁盘分区信息。
- `tests/test_repo_hygiene.py` 在每次测试与 CI 中自动扫描仓库文本文件与目录，拦截意外引入的个人路径、运行时大文件或批处理换行符错误。

## 4. 基准数据诚实声明

- `README.md`、[model-evolution-archive-zh.md](model-evolution-archive-zh.md) 与 [hardware-tuning-report-zh.md](hardware-tuning-report-zh.md) 中的实测速度（tok/s）、显存占用与拒答率均基于参考消费级桌面平台（Windows 11 Pro 64-bit / RTX 4060 Ti 16GB / Ryzen 7 9700X / 32 GB DDR5-6000 / NVMe SSD）实测记录，并非跨机器通用保证值。
- 本仓库不修改、不重新分发底层 `PolyStrata` 或 `llama.cpp` 编译产物。
