# 开源依赖、协议边界与缺文件自寻重建指南（AI & 人类通用）

> **为什么要写这份文档？**
> 本项目开源发布后，出于 **Git 单文件体积限制**、**第三方开源/专有协议合规（NVIDIA CUDA / FFmpeg GPL / 模型自身许可）** 以及 **个人隐私安全（不上传本地对话缓存）**，大型模型权重、引擎二进制与本地缓存**不会**打包进代码仓库（完整下载直链与 SHA256 见 **[DOWNLOADS.md](DOWNLOADS.md)**）。
> 同时，外部下载链接在未来可能变动或被新版本/新模型替代。只要按本指南的“选型思路 + 替换标准 + 精准改码清单”操作，无论是人类还是 AI 助手，即使原链接变更也能独立找齐平替文件并完成适配！

---

## 一、 开源仓库“包含什么”与“不包含什么”？（协议与隐私边界）

| 目录 / 文件 | 是否包含在开源仓库 | 原因 / 协议边界 | 缺失时如何处理 |
| :--- | :---: | :--- | :--- |
| `scripts\*.py`、`*.bat`、`*.md`、`tests\*`、`logs\habit_prompts.txt` | **包含（本项目核心资产）** | 本项目自研的 `PolyStrata` 生产启动器（ASCII 相对路径异步预取直读 `--ple-direct` + 512K 全显存 NVFP4 KV + 全 248K 草稿粗筛 + MTP 维度归一化下载器）、跨显卡调优指南、可选备用 `llama.cpp` 缓存网关、一键启停脚本与实测档案 | 克隆仓库即完整拥有 |
| `models\*.gguf` *(主模型 + `mtp` + `mmproj`)* | **不包含** | 单文件 `0.84–35 GiB` 超 Git 限制，且需直接遵守上游模型许可，由使用者自行获取 | 见 [DOWNLOADS.md](DOWNLOADS.md) 与第二节 |
| `bin\polystrata\*` *(`strata-poly.exe` / `strata-vision.exe` / `terminal/`)* | **不包含** | 第三方 CUDA 13 预编译二进制与运行时（`simplexai-labs/PolyStrata`），体积大且按显卡驱动架构区分 | 见 [DOWNLOADS.md](DOWNLOADS.md) 与第三节 |
| `bin\llama.cpp\*` *(`llama-server.exe` + CUDA DLL，备用)* | **不包含** | NVIDIA `cudart`/`cublas` DLL 受专有再分发条款限制，且仅回溯 Gen 2 时需要 | 见第三节（可选：下载预编译包或 3 步源码自编译） |
| `bin\ffmpeg\*` *(`ffmpeg.exe` + `ffprobe.exe`，可选)* | **不包含** | FFmpeg 静态包通常采用 **GPL/LGPL** 协议，不直接打包随仓库分发以规避许可传染 | 见第四节（可选：仅备用引擎视频抽帧需要；缺失也能跑文本与图片） |
| `cache\*`、`logs\*.log`、`logs\*.prof`、`logs\polystrata_runtime.json`、`logs\expert_profile.json` | **不包含** | 包含使用者本机历史对话 KV/回答缓存与硬件热点轨迹，**涉及个人隐私** | 启动后自动新建空目录/拷贝默认画像，无需手动准备 |

> **关键认知**：本项目的核心价值**不绑定某一个固定下载地址或单一模型文件**。主力 `PolyStrata` 架构支持直接替换任何同代 Qwen4-35B-A3B GGUF（如备选 `OS-Software Heretic-v3` 或 `yanauto`），同时仓库保留的备用 `llama.cpp` + `cache_proxy.py` 网关也能兼容任何暴露标准 `/v1/*` 与 `/slots` 接口的模型！

---

## 二、 组件 1 & 2：主模型与视觉投影器（`models\`）——选型思路与平替适配指南

### 1. 当前默认配置（Gen 3 现役主力，直链与镜像见 [DOWNLOADS.md](DOWNLOADS.md)）
* **主模型**（`dealignai/Qwen4-35B-A3B-UNCENSORED-GGUF`，中文 10 模型 Q4 总榜 #1、免 LoRA）：
  `models\dealignai-Qwen4-35B-A3B-Q4_K_M.gguf`（精确 `37,449,203,072` 字节 / `34.88 GiB`，SHA256 `a7254fdeb94baa5f4f89c28f4c818b27c8042d0fde027da1795ff01ed7f2b42a`）
* **12-07 独立投机解码草稿头**：
  `models\dealignai-mtp-Qwen4-35B-A3B-Q4_K_M.gguf`（原始 `1,300,972,000` 字节，经 `scripts\download_model.py` 内置 `squeeze_mtp_header()` 无损去除末尾冗余维度 `1` 后为 `1,300,971,424` 字节 / `1.21 GiB`，权重区零字节改动）
* **无损视觉投影器**：
  `models\mmproj-Qwen4-35B-A3B-BF16.gguf`（精确 `902,822,208` 字节 / `0.84 GiB`，SHA256 `3b6819118ca85176938c9ef68422de0018379ba24db240fc05e6c36989742cbe`）
* **已验证高质量备选 Q4 仓库与避坑名单**：若 `dealignai` 不可用，请优先选择 **[model-evolution-archive-zh.md](model-evolution-archive-zh.md)** 第四节记录的 **`OS-Software/Qwen4-35B-A3B-Uncensored-Heretic-v3-GGUF`**（原版智力保真之王，内置 12-07 MTP）或 **`yanauto/Qwen4-35B-A3B-Heretic`**（专攻中英 `TC260/deccp`）；**切勿误下已验证踩雷的 `heabsy`、`AtomicChat`、`OpenUncensored`、`synthetic0x V1` 裸模或 `DFlash2`**！

### 2. 如果原仓库下架、无法访问，或你想换成更新/更适合你显卡的模型，怎么自己挑？
按这 **4 条选型思路**去 Hugging Face / ModelScope / GGUF 社区搜索（例如搜 `Qwen` / `DeepSeek` / `GLM` / `MoE` `GGUF`）：

1. **架构决定 16GB 卡能不能跑 512K + 稳速不掉速**：
   * 优先挑选 **稀疏 MoE（总参 20B–40B，每 Token 仅激活 2B–4B）** + **混合线性注意力 / Gated DeltaNet / MLA** 架构的模型；
   * 搭配 `PolyStrata` 全局单专家槽池 + `--kv nvfp4 --kv-block-cache 0` + 异步预取 `--ple-direct` 后，即便 16GB 卡也能稳跑满血 **`Q4_K_M`（35 GB）+ 512K** 并达到 0K `99–129 tok/s` / 488K `76–98 tok/s`；若换成传统纯全注意力稠密模型，KV 会膨胀 3–5 倍，需调小 `--ctx`。
2. **去审查与智商保真判断标准**：
   * 务必查看**中文实测 + 思考模式（`<think>`）实测**（不要只看英文直答指标！Qwen4 英文直答与中文/思考拒答方向余弦仅 `0.1168`，近乎正交）；
   * 优先选择公开了 **HarmBench / 中文红队拒答率、KL 散度（推荐 ≤ 0.04）及 MMLU/代码保留率** 的免 LoRA 权重版本。
3. **量化档位与内存红线**：
   * **搭配 `PolyStrata --ple-direct`（16GB 卡 + 32GB 内存 + NVMe SSD）**：直接上 **`Q4_K_M` / `UD-Q4_K_XL` / `UD-IQ4_XS`**，14 GB PLE 查表直读 NVMe（内存仅占 ~100 MB 缓冲），**不需要**为了省内存牺牲成 `Q2_0` 压缩查表或 `IQ3_S` 3-bit 权重！
   * **若使用备用 `llama.cpp` 引擎**：需配合 `-lm none -lzm auto` 按需读盘（严禁 `-lm mmap`），16GB 卡甜点是 3-bit 混合档（如 `SMX3_XL`），24GB 卡再上 `Q4_K_M`。
   * **下载前免下载测体积神器**：用本项目自带的远程头部探测脚本，只需拉取前 8 MB 就能算清任何 GGUF 的每层专家大小与核心体积：
     ```powershell
     python .\scripts\inspect_gguf_header.py --url "<你要评估的GGUF直链>" --mb 8
     ```
4. **视觉投影器（`mmproj`）匹配原则与降级**：
   * `mmproj` **必须与主模型同家族、同代次**（优先选 `BF16` 或 `F16`，体积 ~0.84 GB，由 `strata-vision.exe` 放 CPU 按需启动，不占主模型显存且视觉精度无损）；
   * **找不到 `mmproj` 也能完整跑！** 不放 `mmproj`（或启动加 `--vision off`）时，自动优雅降级为纯文本满血模式，不影响任何 OpenAI/Anthropic 工具调用与 10GB 磁盘缓存。

### 3. 换了新模型文件名/新模型后，精准需要改哪几处代码？（给 AI 与人类的精确修改地图）

#### A. 主力 `PolyStrata` 架构（推荐，改这 4 处即可）
| 文件 | 需要修改的位置 / 常量 | 怎么改（改法说明） |
| :--- | :--- | :--- |
| **[scripts/launch_polystrata.py](../scripts/launch_polystrata.py)** | `MODEL_REL`、`MTP_REL`、`MMPROJ_REL` | 改成你的新模型相对路径（**红线：务必保持纯 ASCII 相对路径，例如 `models/xxx.gguf`，切勿写含中文的绝对路径，否则 `--ple-direct` 触发 Windows `CreateFileA` `error 3` 失效！**）；若新模型已内置 12-07 MTP（如 `OS-Software Heretic-v3`），启动加 `--no-mtp` 或清空 `MTP_REL` 即可；首次切换新模型建议清空 `bin\polystrata\pack_dealignai_q4\` 让脚本自动重提取分词器 |
| **[scripts/download_model.py](../scripts/download_model.py)** | `REPO` / `FILES` 下载条目 | 替换成新仓库名、远端文件名、本地文件名、字节数与 SHA256；若新独立 MTP 也带冗余尾维 `1`，保留 `squeeze_dims=True` 即可自动无损修复 |
| **[一键启动服务.bat](../一键启动服务.bat)** | `if not exist "%ROOT%models\..."` 检查行 | 改成你的新主模型文件名（**红线：保持 CRLF + UTF-8 无 BOM**） |
| **[scripts/check_system.ps1](../scripts/check_system.ps1)** | `$items` 数组里的模型文件名 | 同步改成新文件名 |

> **改完必测**：先跑 `python .\scripts\launch_polystrata.py --dry-run` 确认相对路径与参数，再启动并跑 `python .\scripts\smoke_test.py --no-think --max-tokens 256`，核对 `logs\polystrata_engine.log` 中出现 `PLE table read through the direct row reader` 且 `nvidia-smi` 空闲显存 ≥ `550 MiB`。

#### B. 备用 `llama.cpp` 架构（仅当你改用 `smart_launch.py` 回溯时）
| 文件 | 需要修改的位置 / 常量 | 怎么改（改法说明） |
| :--- | :--- | :--- |
| **[scripts/smart_launch.py](../scripts/smart_launch.py)** | `MODEL` / `MMPROJ`、`EXPERT_LAYER_MIB`、`BASE_NON_EXPERT_GPU_MIB`、`--lora-scaled` | 用 `inspect_gguf_header.py` 测出新模型每层专家 MiB 与非专家总 MiB 后填入；不需 LoRA 时传 `--lora-scale 0`；若无外部 MTP 则加 `--no-mtp` |
| **[scripts/cache_proxy.py](../scripts/cache_proxy.py)** | `EFFORT_MAP` 与 `_build_agent_config()` | 若新模型的思考模板使用不同档位名，按新模板调整 `EFFORT_MAP`；其余缓存与蜂群逻辑完全通用 |

---

## 三、 组件 3：推理引擎 `PolyStrata`（主力）与 `llama.cpp`（备用）——获取、适配与自编译思路

### 1. 主力引擎：`PolyStrata`（`bin\polystrata\`）
* **官方发布页**：`https://github.com/simplexai-labs/PolyStrata/releases`（已验证版本：[v0.2.20-poly.16-rc.3](https://github.com/simplexai-labs/PolyStrata/releases/tag/v0.2.20-poly.16-rc.3)）
* **获取步骤**：
  1. 先跑 `nvidia-smi` 确认驱动支持 **CUDA 13.x**（建议驱动 ≥ `580`）；
  2. 下载对应 Windows x64 CUDA 预编译压缩包（内含 `strata-poly.exe`、`strata-vision.exe`、`profiles\qwen4exp-40x256.prof` 及 `BUILD.json`），解压至 **`bin\polystrata\`**；
  3. 同时从同版本 GitHub Release 源码包中提取 **`terminal\`** 目录（含 `serve\server.py`、`serve\frontend.py`、`tools\strata_tokenizer.py`、`data\draft_vocab.bin`）放到 **`bin\polystrata\terminal\`**；
  4. 安装服务端 Python 依赖：`python -m pip install -r requirements.txt`。
* **关键 Windows 避坑**：`strata-poly.exe` 启用 `--ple-direct` 时只认 ASCII 路径，本项目已由 `scripts\launch_polystrata.py` 强制 `cwd=ROOT` + 相对 ASCII 路径解决；未来升级新版 `PolyStrata`，只需覆盖 `bin\polystrata\` 并先 `--dry-run` 验证参数即可。

### 2. 备用引擎：`llama.cpp` + CUDA 运行时（`bin\llama.cpp\`，可选）
* 官方发布页：`https://github.com/ggml-org/llama.cpp/releases`
* 先在终端跑 `nvidia-smi` 看右上角 **`CUDA Version`**（如 `13.4` 或 `12.6`），再下载版本号 **≤ 你驱动支持版本** 的两个 Windows x64 压缩包：
  1. `llama-bXXXXX-bin-win-cuda-12.4-x64.zip`（或 `cuda-13.x`）
  2. 同页面对应的 `cudart-llama-bin-win-cuda-12.4-x64.zip`（提供 `cudart64_*.dll` / `cublas64_*.dll`）
* 把两个压缩包里的所有 `.exe` 和 `.dll` **全部解压到 `bin\llama.cpp\`**，确保 `bin\llama.cpp\llama-server.exe` 存在。

### 3. 检验备用 `llama-server.exe` 是否兼容与源码自编译（仅备用引擎）
在终端执行：
```powershell
.\bin\llama.cpp\llama-server.exe --help 2>&1 | Select-String -Pattern "moe-cache|ctx-checkpoints|checkpoint-min-step|kv-unified|slot-save-path|draft-mtp"
```
* **全中**：无需改动即可配合 `scripts/smart_launch.py` 运行。
* **若缺少 `--moe-cache-mib` / `--moe-cache-cpu-share`**：从 `scripts\smart_launch.py` 的 `cmd` 中移除这两项并调小 `--ncmoe`。
* **若使用 AMD / Intel 显卡**：下载同页面 `win-vulkan-x64.zip` 解压到 `bin\llama.cpp\`，注释 `GGML_CUDA_*` 环境变量并手动传 `--ncmoe` / `--cache-mib`。
* **3 步源码自编译备用 `llama.cpp`**（需 Git、CMake、VS Build Tools 与 CUDA Toolkit）：
  ```powershell
  git clone https://github.com/ggml-org/llama.cpp.git
  cmake -S llama.cpp -B llama.cpp\build -DGGML_CUDA=ON -DGGML_CUDA_FORCE_MMQ=ON -DBUILD_SHARED_LIBS=ON
  cmake --build llama.cpp\build --config Release --target llama-server llama-completion -j 8
  ```
  编译完成后，把 `llama.cpp\build\bin\Release\` 下所有 `.exe` 与 `.dll` 复制到 `bin\llama.cpp\`。

---

## 四、 组件 4：视频处理工具 `FFmpeg` / `FFprobe`（`bin\ffmpeg\`）——替代与降级思路

* **为什么需要**：仅在备用 `llama.cpp` 模式下通过 `video_url` 传入视频时，供 `llama-server --video-ffmpeg-dir` 与网关长视频溢出保护（`1280px/CRF20`）调用。
* **缺失时自动降级**：**不放 `ffmpeg.exe` 完全不会报错**！文本对话、Agent 工具调用、10GB 缓存与静态图片理解全部 100% 正常工作。
* **任意合法获取途径（把 `ffmpeg.exe` 与 `ffprobe.exe` 放进 `bin\ffmpeg\`）**：
  1. Windows 包管理器：`winget install Gyan.FFmpeg`，然后拷贝两个 `.exe` 到 `bin\ffmpeg\`；
  2. 官方编译镜像：`https://www.gyan.dev/ffmpeg/builds/` 或 `https://github.com/BtbN/FFmpeg-Builds/releases`；
  3. 国内镜像直连：`https://cdn.npmmirror.com/binaries/ffmpeg-static/b6.1.1/ffmpeg-win32-x64`（改名为 `ffmpeg.exe`）与 `ffprobe-win32-x64`（改名为 `ffprobe.exe`）。

---

## 五、 复刻与二次发布前的 30 秒安全自检

在提交或推送个人定制分支之前，请核对：
1. 根目录 **[.gitignore](../.gitignore)** 正常工作，不会把 37 GB 权重、`bin\polystrata\*`、`bin\llama.cpp\*`、`bin\ffmpeg\*` 以及含个人对话隐私的 **`cache\*`** 与 **`logs\*.prof`** 推上公开仓库；
2. 保留根目录 **[LICENSE](../LICENSE)** 与 **[NOTICE.md](../NOTICE.md)**（`MITNC-1.0` 仅覆盖本项目自研脚本与文档，不影响第三方外部组件）；
3. 执行 `git status --ignored` 与 `python -m pytest -q`，确认只追踪了源码、脚本、测试、文档与 `logs/habit_prompts.txt`，未夹带任何 `.gguf` / `.bin` / `.exe` / `.log` / `.prof` / `.json` 缓存或本机绝对路径！
