# 外部大型文件下载清单（模型、引擎与可选工具）

本仓库仅托管自研启动脚本、代理网关、单元测试与文档；**模型权重（~37 GB）、第三方推理引擎与媒体解码器均不打包进 Git 仓库**。请按下方明确给出的官方直链与镜像直链自行下载并放入对应目录，并核对字节数与 SHA256。

> **一键自动下载（推荐）**：安装 `requirements.txt` 中的 `requests` 后，运行下面任意一条命令即可 16 线程断点续传下载 **Gen 3 全部 3 个模型文件**、自动校验 SHA256，并自动无损修正 MTP 头部尾部冗余维度 `1`：
> ```powershell
> # 跟随系统代理（默认）
> python .\scripts\download_model.py --workers 16 --proxy system
>
> # 手动指定本地代理端口（例如 7890）
> python .\scripts\download_model.py --workers 16 --proxy http://127.0.0.1:7890
>
> # 无代理，走国内 hf-mirror.com 镜像直连
> python .\scripts\download_model.py --workers 16 --proxy none --mirror
> ```

---

## 零、 Gen 3.9 现役默认主模型：`OS-Software/Swift-Qwen4-35B-A3B-Uncensored-Heretic-GGUF`（放 `models/swift/`，`33.75 GiB` 双分片）

> **为什么切换为默认主力（`v0.5.0`）**：基于 `ukisai/Swift-Qwen4-35B-A3B`（仅修改 44 个 2D 投影张量、**0 改动全部 40 层路由专家**、内置 30 个 `Q5_K` MTP 张量逐位保留），**解决「雷霆大思考」冗长兜圈问题**，WebUI 拒答率 `207/208 → 3/208`，MMLU 仅 `-0.25 pt`（无统计显著损失）。`llama.cpp` / `PolyStrata` 启动时只需指向 `-00001-of-00002.gguf`，引擎自动加载第二分片。

仓库主页：[Hugging Face](https://huggingface.co/OS-Software/Swift-Qwen4-35B-A3B-Uncensored-Heretic-GGUF) | [国内镜像 hf-mirror](https://hf-mirror.com/OS-Software/Swift-Qwen4-35B-A3B-Uncensored-Heretic-GGUF)

| 作用 | 必须保存的本地文件名（`models/swift/` 下） | 大小 | 精确 SHA256 | 直接下载链接（官方 / 镜像） |
| :--- | :--- | :---: | :--- | :--- |
| **主分片 1/2（必需）** | `Swift-Qwen4-35B-A3B-Uncensored-Heretic-UD-Q4_K_XL-00001-of-00002.gguf` | `23.02 GiB`<br>(`24,719,106,144` B) | `0b027aaa6adf3c015488d9199819711db9c1d7cc72dd400d848fcf10c11ac6d6` | [HF 直链](https://huggingface.co/OS-Software/Swift-Qwen4-35B-A3B-Uncensored-Heretic-GGUF/resolve/main/Swift-Qwen4-35B-A3B-Uncensored-Heretic-UD-Q4_K_XL-00001-of-00002.gguf) \| [hf-mirror](https://hf-mirror.com/OS-Software/Swift-Qwen4-35B-A3B-Uncensored-Heretic-GGUF/resolve/main/Swift-Qwen4-35B-A3B-Uncensored-Heretic-UD-Q4_K_XL-00001-of-00002.gguf) |
| **分片 2/2（共享 n-gram 表，必需）** | `Swift-Qwen4-35B-A3B-Uncensored-Heretic-UD-Q4_K_XL-00002-of-00002.gguf` | `10.73 GiB`<br>(`11,520,258,240` B) | `419b93856e79a6f2338160d98d3b6b75042c57786af92c3010405b7b808dc4b4` | [HF 直链](https://huggingface.co/OS-Software/Swift-Qwen4-35B-A3B-Uncensored-Heretic-GGUF/resolve/main/Swift-Qwen4-35B-A3B-Uncensored-Heretic-UD-Q4_K_XL-00002-of-00002.gguf) \| [hf-mirror](https://hf-mirror.com/OS-Software/Swift-Qwen4-35B-A3B-Uncensored-Heretic-GGUF/resolve/main/Swift-Qwen4-35B-A3B-Uncensored-Heretic-UD-Q4_K_XL-00002-of-00002.gguf) |
| **无损视觉投影器（放 `models/`，可选）** | `mmproj-Qwen4-35B-A3B-BF16.gguf` | `0.84 GiB`<br>(`902,822,144` B) | `db3ccef727493272bd338ca87a3e186caaf5fe442118de1c561f7e07ac15a70e` | [HF 直链](https://huggingface.co/OS-Software/Swift-Qwen4-35B-A3B-Uncensored-Heretic-GGUF/resolve/main/mmproj-Qwen4-35B-A3B-BF16.gguf) \| [hf-mirror](https://hf-mirror.com/OS-Software/Swift-Qwen4-35B-A3B-Uncensored-Heretic-GGUF/resolve/main/mmproj-Qwen4-35B-A3B-BF16.gguf) |

---

## 一、 备份模型与引擎：`PolyStrata` + `dealignai Q4_K_M`（`--model-preset dealignai`）

### 1. 主力推理引擎：`PolyStrata`（放 `bin/polystrata/`）

| 组件 | 放置目录 | 官方下载入口 | 说明 |
| :--- | :--- | :--- | :--- |
| **PolyStrata Releases** | `bin/polystrata/` | [GitHub Releases](https://github.com/simplexai-labs/PolyStrata/releases)<br>已验证正式版：[v0.2.20-poly.16](https://github.com/simplexai-labs/PolyStrata/releases/tag/v0.2.20-poly.16) | NVIDIA 需驱动支持 **CUDA 13.x**（建议 Driver ≥ `580`；AMD RX 9000 请按 [amd-rx9000-tuning-guide-zh.md](amd-rx9000-tuning-guide-zh.md) 下载对应 ROCm/HIP 构建包）。<br>1. 下载 Windows x64 CUDA 13 预编译包，解压出 `strata-poly.exe`、`strata-vision.exe`、`profiles\qwen4exp-40x256.prof`、`BUILD.json` 到 `bin/polystrata/`（注意确认 `strata-vision.exe` 存在以启用弹性 GPU 1080p 视觉）；<br>2. 从同版本 Release 源码包提取 `terminal/` 目录（含 `serve/server.py`、`serve/frontend.py`、`tools/strata_tokenizer.py`、`data/draft_vocab.bin`）放到 `bin/polystrata/terminal/`。 |

### 2. 主力模型全套：`dealignai/Qwen4-35B-A3B-UNCENSORED-GGUF`（放 `models/`，约 37 GB）

仓库主页：[Hugging Face](https://huggingface.co/dealignai/Qwen4-35B-A3B-UNCENSORED-GGUF) | [国内镜像 hf-mirror](https://hf-mirror.com/dealignai/Qwen4-35B-A3B-UNCENSORED-GGUF)

| 作用 | 必须保存的本地文件名（`models/` 下） | 大小 | 精确 SHA256（下载后核对） | 直接下载链接（官方 / 国内镜像） |
| :--- | :--- | :---: | :--- | :--- |
| **主模型（必需）** | `dealignai-Qwen4-35B-A3B-Q4_K_M.gguf` | `34.88 GiB`<br>(`37,449,203,072` B) | `a7254fdeb94baa5f4f89c28f4c818b27c8042d0fde027da1795ff01ed7f2b42a` | 官方：[HF 直链](https://huggingface.co/dealignai/Qwen4-35B-A3B-UNCENSORED-GGUF/resolve/main/Qwen4-35B-A3B-Q4_K_M.gguf)<br>镜像：[hf-mirror 直链](https://hf-mirror.com/dealignai/Qwen4-35B-A3B-UNCENSORED-GGUF/resolve/main/Qwen4-35B-A3B-Q4_K_M.gguf) |
| **12-07 投机解码头（强烈推荐）** | `dealignai-mtp-Qwen4-35B-A3B-Q4_K_M.gguf` | 原始 `1,300,972,000` B<br>去尾维后 `1.21 GiB` (`1,300,971,424` B) | 原始文件：<br>`29bf7d9371629b611db953225fba8f4f03c103fe6326771c6506fa02766a1d3c` | 官方：[HF 直链](https://huggingface.co/dealignai/Qwen4-35B-A3B-UNCENSORED-GGUF/resolve/main/mtp-Qwen4-35B-A3B-Q4_K_M.gguf)<br>镜像：[hf-mirror 直链](https://hf-mirror.com/dealignai/Qwen4-35B-A3B-UNCENSORED-GGUF/resolve/main/mtp-Qwen4-35B-A3B-Q4_K_M.gguf) |
| **无损视觉投影器（可选，看图用）** | `mmproj-Qwen4-35B-A3B-BF16.gguf` | `0.84 GiB`<br>(`902,822,208` B) | `3b6819118ca85176938c9ef68422de0018379ba24db240fc05e6c36989742cbe` | 官方：[HF 直链](https://huggingface.co/dealignai/Qwen4-35B-A3B-UNCENSORED-GGUF/resolve/main/mmproj-Qwen4-35B-A3B-BF16.gguf)<br>镜像：[hf-mirror 直链](https://hf-mirror.com/dealignai/Qwen4-35B-A3B-UNCENSORED-GGUF/resolve/main/mmproj-Qwen4-35B-A3B-BF16.gguf) |

> **手动下载重要提示**：
> 1. 注意上游文件名 `Qwen4-35B-A3B-Q4_K_M.gguf` 与 `mtp-Qwen4-35B-A3B-Q4_K_M.gguf` 保存到 `models/` 时需分别重命名为 **`dealignai-Qwen4-35B-A3B-Q4_K_M.gguf`** 与 **`dealignai-mtp-Qwen4-35B-A3B-Q4_K_M.gguf`**（用 `download_model.py` 会自动重命名）。
> 2. 若你是用浏览器/IDM/Motrix 手动下载的 `dealignai-mtp-Qwen4-35B-A3B-Q4_K_M.gguf`，**启动前必须执行一次无损维度归一化**（去除尾部冗余维 `1`，权重数据零字节改动），否则 `strata-poly.exe` 会拒载：
>    ```powershell
>    python -c "from pathlib import Path; import sys; sys.path.insert(0, 'scripts'); from download_model import squeeze_mtp_header; squeeze_mtp_header(Path('models/dealignai-mtp-Qwen4-35B-A3B-Q4_K_M.gguf'))"
>    ```
> 3. PowerShell 校验 SHA256：
>    ```powershell
>    Get-FileHash .\models\dealignai-Qwen4-35B-A3B-Q4_K_M.gguf -Algorithm SHA256
>    ```

---

## 二、 已验证高质量备选 Q4 模型仓库（可选平替）

若 `dealignai` 暂时不可访问，或你需要其他侧重点的 Q4 权重，可从以下两个已核验仓库自行下载（改码清单见 [dependency-replacement-guide-zh.md](dependency-replacement-guide-zh.md)，避坑黑名单见 [model-evolution-archive-zh.md](model-evolution-archive-zh.md)）：

| 备选仓库 | 仓库直链 | 推荐档位与说明 |
| :--- | :--- | :--- |
| **`OS-Software/Qwen4-35B-A3B-Uncensored-Heretic-v3-GGUF`** | [Hugging Face](https://huggingface.co/OS-Software/Qwen4-35B-A3B-Uncensored-Heretic-v3-GGUF) / [hf-mirror](https://hf-mirror.com/OS-Software/Qwen4-35B-A3B-Uncensored-Heretic-v3-GGUF) | 原版智力保真向（0 改动 40 层路由专家，内置 12-07 MTP 免外置草稿头）：推荐 `UD-IQ4_XS`（29.84 GiB）或 `UD-Q4_K_XL`（33.75 GiB） |
| **`yanauto/Qwen4-35B-A3B-Heretic`** | [Hugging Face](https://huggingface.co/yanauto/Qwen4-35B-A3B-Heretic) / [hf-mirror](https://hf-mirror.com/yanauto/Qwen4-35B-A3B-Heretic) | 中英 `TC260/deccp` 专攻版：推荐 `Qwen4-35B-A3B-Heretic-IQ4_XS.gguf`（29.36 GiB）或 `Q4_K_M.gguf`（34.07 GiB）+ `mtp-Qwen4-35B-A3B-Q4_0.gguf`（1.0 GiB） |

---

## 三、 备用 Gen 2 引擎、视频工具与归档模型（可选）

仅当你希望使用可选备用 `llama.cpp` + `cache_proxy.py` 缓存网关、需要原生 FFmpeg 视频抽帧，或需要回溯 Gen 2 时才需下载以下组件：

### 1. 备用引擎与视频工具

| 组件 | 放置目录 | 官方 / 镜像下载链接 | 说明 |
| :--- | :--- | :--- | :--- |
| **`llama.cpp` CUDA 预编译包 + `cudart` DLL** | `bin/llama.cpp/` | [ggml-org/llama.cpp Releases](https://github.com/ggml-org/llama.cpp/releases) | 下载与你 `nvidia-smi` CUDA 版本匹配的 `llama-*-bin-win-cuda-*-x64.zip` 与 `cudart-llama-bin-win-cuda-*-x64.zip`，解压使 `bin/llama.cpp/llama-server.exe` 存在 |
| **`FFmpeg` + `FFprobe`（仅视频输入用）** | `bin/ffmpeg/` | 官方：[gyan.dev](https://www.gyan.dev/ffmpeg/builds/) / [BtbN Releases](https://github.com/BtbN/FFmpeg-Builds/releases)<br>国内直连：[ffmpeg-win32-x64](https://cdn.npmmirror.com/binaries/ffmpeg-static/b6.1.1/ffmpeg-win32-x64)（改名 `ffmpeg.exe`）与 [ffprobe-win32-x64](https://cdn.npmmirror.com/binaries/ffmpeg-static/b6.1.1/ffprobe-win32-x64)（改名 `ffprobe.exe`） | 也可用 `winget install Gyan.FFmpeg` 后拷贝两个 `.exe` 到 `bin/ffmpeg/`；不装不影响纯文本与静态图片 |

### 2. Gen 2 归档模型：`synthetic0x/Qwen4-35B-A3B-Heretic-GGUF`（仅回溯用）

仓库主页：[Hugging Face](https://huggingface.co/synthetic0x/Qwen4-35B-A3B-Heretic-GGUF) | [国内镜像 hf-mirror](https://hf-mirror.com/synthetic0x/Qwen4-35B-A3B-Heretic-GGUF)

| 本地文件名（`models/` 下） | 大小 | SHA256 | 直接下载链接 |
| :--- | :---: | :--- | :--- |
| `Qwen4-35B-A3B-Heretic-SMX3_XL.gguf` | `28.78 GiB` (`30,902,775,424` B) | `034db47f320f5afbd2ed29c09d27f0bd7707fd9a5adf9ee2ca13f5fdfb6fdb9d` | [HF 直链](https://huggingface.co/synthetic0x/Qwen4-35B-A3B-Heretic-GGUF/resolve/main/Qwen4-35B-A3B-Heretic-SMX3_XL.gguf) |
| `Qwen4-35B-A3B-Heretic-V2-DenseOnly.gguf` | `1.30 MiB` (`1,365,504` B) | `1a01640621256ccdf70ebb61504297cf82ec92dd902909888fb40f0efad7fa09` | [HF 直链](https://huggingface.co/synthetic0x/Qwen4-35B-A3B-Heretic-GGUF/resolve/main/Qwen4-35B-A3B-Heretic-V2-DenseOnly.gguf) |
| `mtp-Qwen4-35B-A3B-Heretic-Q4_K_M.gguf` | `1.18 GiB` (`1,271,279,424` B) | `86d6f2235f273d3a3ed625bd2c42ba2269ea8e77ed6df2e175d180bf966e4d27` | [HF 直链](https://huggingface.co/synthetic0x/Qwen4-35B-A3B-Heretic-GGUF/resolve/main/mtp-Qwen4-35B-A3B-Heretic-Q4_K_M.gguf) |

> **下载完后统一验收**：执行 `powershell -ExecutionPolicy Bypass -File .\scripts\check_system.ps1` 核对全部必需文件显示 `Ready`。
