# 第三方组件与许可说明

本仓库的自研脚本、启动器、代理网关、测试与文档采用 [MIT + NO CLAUDE License (MITNC-1.0)](LICENSE)（`LicenseRef-MITNC-1.0`）发布。所有第三方推理引擎、显卡运行时、媒体解码器与大模型权重均**不随本仓库打包**，由用户按 [docs/DOWNLOADS.md](docs/DOWNLOADS.md) 自行获取并遵守各自上游协议。

## 外部运行组件（不随仓库分发）

| 组件 | 放置目录 | 用途 | 上游许可证 | 官方链接 |
|---|---|---|---|---|
| `PolyStrata`（`strata-poly` / `strata-vision` / `terminal/`） | `bin/polystrata/` | Gen 3.6 主力推理引擎、全局单专家显存池、512K 全显存动态 NVFP4 KV（融合 QSA v3）、异步 NVMe 直读 PLE、弹性 GPU 视觉与服务端 | 参见上游仓库发布协议 | https://github.com/simplexai-labs/PolyStrata |
| `dealignai/Qwen4-35B-A3B-UNCENSORED-GGUF`（含 `Q4_K_M`、`mtp-Q4_K_M`、`mmproj-BF16`） | `models/` | Gen 3 主力 4-bit 权重、12-07 投机解码草稿头与无损视觉投影器 | Apache-2.0（Qwen4 基座）/ 对应社区发布说明 | https://huggingface.co/dealignai/Qwen4-35B-A3B-UNCENSORED-GGUF |
| `llama.cpp`（`llama-server` / `llama-completion`，可选备用） | `bin/llama.cpp/` | Gen 2 备用 GGUF 推理引擎、MoE 缓存与 KV 槽位存取 | MIT | https://github.com/ggml-org/llama.cpp |
| NVIDIA CUDA Runtime（`cudart` / `cublas` DLL） | `bin/polystrata/` 或 `bin/llama.cpp/` | NVIDIA GPU 推理加速运行时 | NVIDIA 专有许可（严禁随仓库再打包） | https://developer.nvidia.com/cuda-downloads |
| `FFmpeg` / `FFprobe`（可选备用） | `bin/ffmpeg/` | 备用引擎视频输入解码与长视频溢出重采样 | LGPL / GPL（视构建而定） | https://ffmpeg.org/ |
| 备选 / 归档社区 GGUF（`OS-Software` / `yanauto` / `synthetic0x`） | `models/` | 可选平替或 Gen 2 回溯权重 | 对应上游社区发布说明 | 见 [docs/DOWNLOADS.md](docs/DOWNLOADS.md) |

## Python 依赖

- **Gen 3 服务端与断点下载器依赖**（由用户通过 `pip install -r requirements.txt` 安装）：`requests`（Apache-2.0）、`numpy`（BSD-3-Clause）、`jinja2`（BSD-3-Clause）、`regex`（Apache-2.0）、`pyyaml`（MIT）、`tqdm`（MPL-2.0/MIT）、`pillow`（MIT-CMU）、`psutil`（BSD-3-Clause）。
- **可选备用 `llama.cpp` 缓存网关**（`scripts/cache_proxy.py` + `scripts/cache_manager.py`）：零外部依赖（纯 Python 3.11+ 标准库）。
- **开发 / 测试依赖**：`pytest`（MIT）、`ruff`（MIT）。

## 数据、缓存与基准声明

- 本仓库不包含任何模型权重、二进制可执行文件、对话缓存（`cache/`）、运行日志（`logs/*.log`）或个人路由轨迹（`logs/*.prof`、`logs/expert_profile.json`）。
- 文档中的吞吐量、显存占用与拒答率数据均为参考消费级桌面平台（Windows 11 Pro 64-bit / NVIDIA RTX 4060 Ti 16GB / AMD Ryzen 7 9700X / 32 GB DDR5-6000 / NVMe SSD）上的实测记录；不同驱动、桌面显存占用或硬件配置下数值会有所差异。

## 商标

文中提及的产品、模型、客户端和硬件名称仅用于技术兼容性说明，其商标归各自权利人所有。本项目与任何硬件厂商、引擎作者、模型发布方或客户端开发商无官方关联。
