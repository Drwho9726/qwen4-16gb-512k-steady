# Scope, Privacy & Licensing Boundaries

本文档明确说明 `qwen4-local-swarm-gateway` 仓库包含什么、不包含什么，以及隐私、安全与基准数据边界。

## 1. 仓库包含的内容（First-Party Assets）

- **自适应启动与显存规划器**（`scripts/smart_launch.py`）：查询实时显存/内存余量，规划 32K–256K 上下文下的静态 GPU 层、MoE 动态缓存与视觉投影器放置策略，支持用户习惯轨迹分析与预热。
- **多槽蜂群缓存代理网关**（`scripts/cache_proxy.py`、`scripts/cache_manager.py`）：纯 Python 标准库实现，提供 OpenAI/Anthropic 兼容转发、10 GiB LRFU 磁盘 KV/响应缓存、3 槽亲和调度、64 有界 FIFO 队列、SSE 心跳、HTTP 429 背压、Single-Flight 合流与 4 项零显存命中率增强。
- **辅助工具与 Windows 一键入口**：模型断点下载器（`download_model.py`）、远程 GGUF 头部体积分析器（`inspect_gguf_header.py`）、健康等待与冒烟测试（`wait_health.py`、`smoke_test.py`、`tune_benchmark.py`）、环境体检（`check_system.ps1`）及一键启停批处理脚本。
- **零硬件依赖单元测试与文档**：`tests/` 可在无 GPU、无模型、无外网的任意 CI 环境运行；`docs/` 收录部署手册、平替改码指南与参考平台实测记录。

## 2. 仓库不包含的内容（Excluded by Design）

为遵守 Git 体积限制、第三方软件/模型许可证及个人数据隐私红线，以下内容**永远不进入仓库或提交历史**：

| 排除目录 / 文件 | 排除原因 | 获取或生成方式 |
|---|---|---|
| `models/*.gguf` | 体积达 0.9–22 GB，且受上游模型社区许可约束 | 用户通过 `scripts/download_model.py` 或官方仓库自行下载 |
| `bin/llama.cpp/*` | 包含 NVIDIA CUDA 专有运行时 DLL（禁止随仓库二次打包） | 用户从 `ggml-org/llama.cpp` Releases 下载或源码编译 |
| `bin/ffmpeg/*` | 静态构建多采用 GPL/LGPL 许可，避免许可传染 | 用户按需通过 `winget` 或官方渠道获取（仅视频输入需要） |
| `cache/*` | 存储用户真实历史对话 KV 状态快照与问答缓存，**高度敏感** | 本地运行后自动生成，`.gitignore` 强制排除 |
| `logs/*.log`、`*.mct`、`expert_profile.json` | 包含本机路径、运行轨迹与个人提示词统计 | 本地运行后自动生成；仓库仅保留 3 行通用示例 `logs/habit_prompts.txt` |

## 3. 隐私与脱敏声明

- 公开仓库不含作者真实姓名、邮箱、电话、本机 Windows 用户名、个人绝对路径、私有代理端口或本地磁盘分区信息。
- `tests/test_repo_hygiene.py` 在每次测试与 CI 中自动扫描仓库文本文件，拦截意外引入的个人路径或批处理换行符错误。

## 4. 基准数据诚实声明

- `README.md` 与 `docs/hardware-tuning-report-zh.md` 中的实测速度（tok/s）、显存占用与并发延迟均基于一套参考消费级桌面平台（Windows 11 Pro 64-bit / RTX 4060 Ti 16GB / Ryzen 7 9700X / 32 GB DDR5-6000 / NVMe SSD，搭配 `llama.cpp b13171`）测得，并非通用保证值。
- 本仓库不修改、不重新分发底层 `llama.cpp` C++/CUDA 源码；所有优化策略均通过标准 CLI 参数、环境变量及外层 Python HTTP 网关实现。
