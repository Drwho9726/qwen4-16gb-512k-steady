# 第三方组件与许可说明

本仓库的自研脚本、代理网关与文档采用 [MIT License](LICENSE) 发布。所有第三方推理引擎、显卡运行时、媒体解码器与大模型权重均**不随本仓库打包**，由用户按文档自行获取并遵守各自上游协议。

## 外部运行组件（不随仓库分发）

| 组件 | 放置目录 | 用途 | 上游许可证 | 官方链接 |
|---|---|---|---|---|
| `llama.cpp` (`llama-server` / `llama-completion`) | `bin/llama.cpp/` | 底层 GGUF 推理、MoE 专家缓存、KV 槽位存取 | MIT | https://github.com/ggml-org/llama.cpp |
| NVIDIA CUDA Runtime (`cudart` / `cublas` DLL) | `bin/llama.cpp/` | NVIDIA GPU 推理加速运行时 | NVIDIA 专有许可（严禁再打包） | https://developer.nvidia.com/cuda-downloads |
| `FFmpeg` / `FFprobe` | `bin/ffmpeg/` | 可选：视频输入解码与长视频溢出重采样 | LGPL / GPL（视构建而定） | https://ffmpeg.org/ |
| Qwen4-35B-A3B 基座与社区 GGUF 量化权重（含 `mmproj`） | `models/` | 本地推理模型权重与视觉投影器 | Apache-2.0 / 对应社区发布说明 | https://huggingface.co/heabsy/Qwen4-35B-A3B-Uncensored-GGUF |

## Python 依赖

- **运行时依赖**：无（纯 Python 3.11+ 标准库实现）。
- **开发 / 测试依赖**（仅用于本地测试与 CI，不随运行时必须安装）：
  - `pytest`（MIT）：https://pytest.org/
  - `ruff`（MIT）：https://docs.astral.sh/ruff/

## 数据、缓存与基准声明

- 本仓库不包含任何模型权重、二进制可执行文件、对话缓存（`cache/`）、运行日志（`logs/*.log`）或个人路由轨迹（`logs/expert_profile.json`）。
- 文档中的吞吐量、显存占用与并发延迟数据均为在参考硬件（Windows 11 Pro 64-bit / NVIDIA RTX 4060 Ti 16GB / AMD Ryzen 7 9700X / 32 GB DDR5-6000 / NVMe SSD，搭配 `llama.cpp b13171`）上的实测记录；不同驱动、桌面显存占用或硬件配置下数值会有所差异。

## 商标

文中提及的产品、模型、客户端和硬件名称仅用于技术兼容性说明，其商标归各自权利人所有。本项目与任何硬件厂商、模型发布方或客户端开发商无官方关联。
