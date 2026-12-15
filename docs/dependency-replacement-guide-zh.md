# 开源依赖、协议边界与缺文件自寻重建指南（AI & 人类通用）

> **为什么要写这份文档？**
> 本项目开源发布时，出于 **Git 单文件体积限制**、**第三方开源/专有协议合规（NVIDIA CUDA / FFmpeg GPL / 模型自身许可）** 以及 **个人隐私安全（不上传本地对话缓存）**，以下 4 类外部文件**不会**打包进代码仓库。
> 同时，外部下载链接在未来可能失效、改名、或被新版本/新模型替代。**只要按本指南的“设计思路 + 替换标准 + 精准改码清单”操作，无论是人类还是 AI 助手，即使原链接全部失效，也能独立找齐平替文件、完成适配，保证整套项目完整跑通！**

---

## 一、 开源仓库“包含什么”与“不包含什么”？（协议与隐私边界）

| 目录 / 文件 | 是否包含在开源仓库 | 原因 / 协议边界 | 缺失时如何处理 |
| :--- | :---: | :--- | :--- |
| `scripts\*.py`、`*.bat`、`*.md`、`tests\*`、`logs\habit_prompts.txt` | **包含（本项目核心资产）** | 本项目自研的自适应显存调度器、10GB 热度衰减缓存、3 槽蜂群防打崩网关、4 项命中率增强与一键启停脚本 | 克隆仓库即完整拥有 |
| `models\*.gguf` *(主模型 + `mmproj`)* | **不包含** | 单文件 0.9–22 GB 超 Git 限制，且需直接遵守上游模型许可，由使用者自行获取 | 见第二节（原版下载或自寻平替模型与改码步骤） |
| `bin\llama.cpp\*` *(`llama-server.exe` + CUDA DLL)* | **不包含** | NVIDIA `cudart`/`cublas` DLL 受专有再分发条款限制，且不同用户显卡驱动对应的 CUDA 版本不同 | 见第三节（下载预编译包或 3 步源码自编译） |
| `bin\ffmpeg\*` *(`ffmpeg.exe` + `ffprobe.exe`)* | **不包含** | FFmpeg 静态包通常采用 **GPL/LGPL** 协议，不直接打包随仓库分发以规避许可传染 | 见第四节（任意官方/包管理器获取；缺失也能跑文本与图片） |
| `cache\*`、`logs\*.log`、`logs\expert_profile.json` | **不包含** | 包含使用者本机历史对话 KV/回答缓存与硬件轨迹，**涉及个人隐私** | 启动后自动新建空目录，无需手动准备 |

> **关键认知**：本项目的核心价值**不绑定某一个固定下载地址或单一模型文件**。只要底层推理引擎暴露标准 `llama-server` 的 `/v1/*` 与 `/slots/{id}?action=save|restore` 接口，整套 10GB 智能缓存、蜂群 429 防打崩、4 项命中率增强与一键启停系统即可**原封不动复用**！

---

## 二、 组件 1 & 2：主模型与视觉投影器（`models\`）——选型思路与平替适配指南

### 1. 原版默认配置（优先寻找）
* **主模型**：`models\Qwen4-35B-A3B-Uncensored-HC-IQ3_S.gguf`（精确 `23,378,656,160` 字节 / `21.77 GiB`）
* **视觉投影器**：`models\mmproj-Qwen4-35B-A3B-Uncensored-F16.gguf`（精确 `899,283,648` 字节 / `857.62 MiB`）

### 2. 如果原仓库下架、无法访问，或你想换成更新/更适合你显卡的模型，怎么自己挑？
按这 **4 条选型思路**去 Hugging Face / ModelScope / GGUF 社区搜索（例如搜 `Qwen` / `DeepSeek` / `GLM` / `MoE` `GGUF`）：

1. **架构决定 16GB 卡能不能跑 200K + 高速**：
   * 优先挑选 **稀疏 MoE（总参 20B–40B，每 Token 仅激活 2B–4B）** + **混合线性注意力 / Gated DeltaNet / MLA** 架构的模型；
   * 如果换成传统纯全注意力稠密模型，同样 200K 上下文的 KV Cache 会膨胀 3–5 倍，需要把启动参数 `--ctx` 降到 `32768` 或 `65536`。
2. **去审查与智商保真判断标准**：
   * 优先选择社区标注采用 **正交拒绝方向剪枝 / 容错消融（Abliterated / Heretic / Uncensored with KL preservation）** 并公开了 **KL 散度（越低越好）或 MMLU/LiveCodeBench 保留率** 的版本，避开无评测数据的暴力微调版。
3. **量化档位与内存红线**：
   * **32GB 内存机器**：若模型带超大 N-gram / PLE 嵌入表，务必优先选 **`HC-`（压缩查表）** 变体，避免查表就吃掉 11+ GB 内存；
   * **量化精度按显存选**：16GB 卡甜点是 **`IQ3_S` / `Q3_K_M`**（兼顾智力与速度）；24GB 卡可选 **`IQ4_XS` / `Q4_K_M`**；12GB 卡可选 **`IQ2_XL` / `IQ3_XXS`** 或改选 14B–24B 模型。
   * **下载前免下载测体积神器**：用本项目自带的远程头部探测脚本，只需拉取前 8 MB 就能算清任何 GGUF 的每层专家大小与核心体积：
     ```powershell
     python .\scripts\inspect_gguf_header.py --url "<你要评估的GGUF直链>" --mb 8
     ```
4. **视觉投影器（`mmproj`）匹配原则与降级**：
   * `mmproj` **必须与主模型同家族、同代次**（优先选 `F16` 或 `BF16`，体积不到 1 GB，放 CPU 不占显存且视觉精度无损）；
   * **找不到 `mmproj` 也能完整跑！** 不放 `mmproj`（或启动加 `--mmproj-mode off`）时，本项目自动优雅降级为纯文本满血模式，并自动启用 `--cache-reuse 256`，不影响任何 Agent 工具调用、蜂群并发与 10GB 缓存功能。

### 3. 换了新模型文件名/新模型后，精准需要改哪几处代码？（给 AI 与人类的精确修改地图）

| 文件 | 需要修改的位置 / 常量 | 怎么改（改法说明） |
| :--- | :--- | :--- |
| **[scripts/smart_launch.py](../scripts/smart_launch.py)** | `MODEL = ROOT / "models" / "..."`<br>`MMPROJ = ROOT / "models" / "..."` | 改成你的新文件名 |
| **[scripts/smart_launch.py](../scripts/smart_launch.py)** | `EXPERT_LAYER_MIB`、`BLK40_MTP_MIB`、`BASE_NON_EXPERT_GPU_MIB` | 运行 `inspect_gguf_header.py` 得到新模型的每层专家 MiB 与非专家总 MiB 后填入；若新模型不是 40 层 MoE，把 `plan_schedule()` 中的层数 `40` 改成实际总层数（或启动时直接传 `--ncmoe <层数> --cache-mib <MiB>` 手动指定） |
| **[scripts/smart_launch.py](../scripts/smart_launch.py)** | `-a` 别名、`-ot`、`--spec-type draft-mtp` | ① `-a` 建议保留 `Qwen4-35B-A3B-Uncensored` 或改成新模型名；<br>② 若新模型没有 `per_layer_token_embd` 则从 `-ot` 删掉该项；<br>③ 若新模型没有内嵌 MTP 层（`blk.40`），删掉 `--spec-type draft-mtp --spec-draft-n-max 2`；<br>④ 若换了纯全注意力模型，适当调小默认 `--ctx`（如 `65536`） |
| **[一键启动服务.bat](../一键启动服务.bat)** | `if not exist "%ROOT%models\..."` 检查行 | 改成你的新主模型文件名（保持 **CRLF + UTF-8 无 BOM**） |
| **[scripts/check_system.ps1](../scripts/check_system.ps1)** | `$items` 数组里的模型文件名 | 同步改成新文件名 |
| **[scripts/cache_proxy.py](../scripts/cache_proxy.py)** | `EFFORT_MAP` 与 `_build_agent_config()` | 若新模型的思考模板使用不同档位名（如 `low/medium/high`），按新模板调整 `EFFORT_MAP`；其余缓存、蜂群、回溯、模糊 LCP、工具排序逻辑**完全通用无需改动** |

> **改完必测**：先跑 `python .\scripts\smart_launch.py --dry-run` 核对显存账本，再启动并跑 `python .\scripts\smoke_test.py --no-think --max-tokens 128` 确认 `nvidia-smi` 空闲显存 ≥ `500 MiB`。

---

## 三、 组件 3：推理引擎 `llama.cpp` + CUDA 运行时（`bin\llama.cpp\`）——获取、降级与自编译思路

### 1. 去哪里找预编译包？
* 官方发布页：`https://github.com/ggml-org/llama.cpp/releases`
* 先在终端跑 `nvidia-smi` 看右上角 **`CUDA Version`**（如 `13.4` 或 `12.6`），再下载版本号 **≤ 你驱动支持版本** 的两个 Windows x64 压缩包：
  1. `llama-bXXXXX-bin-win-cuda-12.4-x64.zip`（或 `cuda-13.x`）
  2. 同页面对应的 `cudart-llama-bin-win-cuda-12.4-x64.zip`（提供 `cudart64_*.dll` / `cublas64_*.dll`）
* 把两个压缩包里的所有 `.exe` 和 `.dll` **全部解压到 `bin\llama.cpp\`**，确保 `bin\llama.cpp\llama-server.exe` 存在。

### 2. 检验你下载的 `llama-server.exe` 是否兼容本项目的全部特性
在终端执行：
```powershell
.\bin\llama.cpp\llama-server.exe --help 2>&1 | Select-String -Pattern "moe-cache|ctx-checkpoints|checkpoint-min-step|kv-unified|slot-save-path|draft-mtp"
```
* **全中**：无需任何代码改动，直接双击 `一键启动服务.bat`！
* **如果某个新/旧版本缺少 `--moe-cache-mib` / `--moe-cache-cpu-share`**：
  * 说明该构建未包含 `llama_moe_cache` 动态热点专家缓存特性；
  * **适配改法**：在 `scripts\smart_launch.py` 的 `cmd` 列表里删掉 `--moe-cache-mib` 和 `--moe-cache-cpu-share` 两行，并将 `--ncmoe` 略微调小到仅保留静态 GPU 层（利用 `--dry-run` 留出 ≥800 MiB 余量），其余 200K / 蜂群 / 10GB 缓存照常运行！
* **如果你用的是 AMD / Intel 显卡（非 NVIDIA CUDA）**：
  * 到同一 Releases 页面下载 **`win-vulkan-x64.zip`**（或 AMD `hip-radeon` / Intel `sycl`）解压到 `bin\llama.cpp\`；
  * 将 `scripts\smart_launch.py` 中的 `GGML_CUDA_*` 环境变量注释掉，把 `get_system_resources()` 中的 `nvidia-smi` 查询改为手动传入 `--ncmoe` / `--cache-mib` 即可运行。

### 3. 如果预编译包全下不到，如何 3 步从源码自己编译？
前提：已安装 Git、CMake、Visual Studio Build Tools（C++ 桌面开发）与 NVIDIA CUDA Toolkit：
```powershell
git clone https://github.com/ggml-org/llama.cpp.git
cmake -S llama.cpp -B llama.cpp\build -DGGML_CUDA=ON -DGGML_CUDA_FORCE_MMQ=ON -DBUILD_SHARED_LIBS=ON
cmake --build llama.cpp\build --config Release --target llama-server llama-completion -j 8
```
编译完成后，把 `llama.cpp\build\bin\Release\` 下所有 `.exe` 与 `.dll` 复制到本项目的 `bin\llama.cpp\` 即可。

---

## 四、 组件 4：视频处理工具 `FFmpeg` / `FFprobe`（`bin\ffmpeg\`）——替代与降级思路

* **为什么需要**：仅在客户端通过 `video_url` 传入视频时，供 `llama-server --video-ffmpeg-dir` 与网关长视频溢出保护（`1280px/CRF20`）调用。
* **缺失时自动降级**：**不放 `ffmpeg.exe` 完全不会报错**！文本对话、Agent 工具调用、3 槽蜂群、10GB 缓存与静态图片理解全部 100% 正常工作。
* **任意合法获取途径（任选其一，把 `ffmpeg.exe` 与 `ffprobe.exe` 放进 `bin\ffmpeg\`）**：
  1. Windows 包管理器一键装：`winget install Gyan.FFmpeg`，然后把安装目录里的 `ffmpeg.exe` / `ffprobe.exe` 复制到 `bin\ffmpeg\`；
  2. 官方编译镜像：`https://www.gyan.dev/ffmpeg/builds/`（下载 `ffmpeg-release-essentials.zip`）或 `https://github.com/BtbN/FFmpeg-Builds/releases`；
  3. 国内镜像直连：`https://cdn.npmmirror.com/binaries/ffmpeg-static/b6.1.1/ffmpeg-win32-x64`（改名为 `ffmpeg.exe`）与 `ffprobe-win32-x64`（改名为 `ffprobe.exe`）。

---

## 五、 复刻与二次发布前的 30 秒安全自检

在提交或推送个人定制分支之前，请核对：
1. 根目录 **[.gitignore](../.gitignore)** 正常工作，确保不会把 23 GB 权重、`bin\llama.cpp\*`、`bin\ffmpeg\*` 以及含个人对话隐私的 **`cache\*`** 推上公开仓库；
2. 保留根目录 **[LICENSE](../LICENSE)** 与 **[NOTICE.md](../NOTICE.md)**（MIT 仅覆盖本项目自研脚本与文档，不影响第三方外部组件）；
3. 执行 `git status --ignored` 与 `python -m pytest -q`，确认只追踪了源码、脚本、测试、文档与 `logs/habit_prompts.txt`，未夹带任何 `.gguf` / `.bin` / `.log` / `.json` 缓存索引或本机绝对路径！
