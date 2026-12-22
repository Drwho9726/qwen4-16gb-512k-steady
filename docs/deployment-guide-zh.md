# 人类零基础部署指南（无需任何 AI，照着双击就能跑）

> **适合人群**：电脑上**没有 AI 编程助手**，或者不想折腾复杂命令行，只想按步骤把这套 **Qwen4-35B-A3B 满血 Q4_K_M 零拒答 + 512K 全段稳速不掉速长上下文 + 图像理解 + 原生 OpenAI/Anthropic** 本地大模型跑起来的普通用户。
> **当前现役方案（Gen 3.6）**：官方正式版 `PolyStrata v0.2.20-poly.16` 引擎 + `dealignai/Qwen4-35B-A3B-UNCENSORED-GGUF`（`Q4_K_M` 满血 4-bit，中文 10 模型 Q4 榜第一、参考平台 16 轮中文/思考/NSFW 提示词 **`0/16` 拒答、`0/16` 说教**，16GB 卡短中对话 **`99–129 tok/s`**、488K 满载依然 **`76–98 tok/s`** 且跨 488K 严苛智力测试 `15/15` 满分，默认弹性 GPU 1080p 视觉热图 **`2.95s`**）。
> **操作难度**：只要会下载文件、解压压缩包、双击 `.bat` 文件就能完成！

---

## 第 1 步：花 1 分钟确认你的电脑能不能跑

按下键盘 **`Ctrl + Shift + Esc`** 打开“任务管理器” → 点左侧 **“性能”**，核对下面 3 项：

| 硬件项 | 推荐配置（开箱直接爽跑） | 最低门槛 | 怎么在任务管理器里看 |
| :--- | :--- | :--- | :--- |
| **显卡（GPU）** | **NVIDIA 显卡 16GB 显存及以上**（驱动 ≥ 580 / CUDA 13.x）<br>*(如 RTX 4060 Ti 16GB / 4070 Ti Super / 3090 / 4090 / 5070 Ti)* | NVIDIA 8GB–12GB 显存<br>*(启动时需降上下文，见第 6 步)* | 点左侧 `GPU` → 看下方 **“专用 GPU 内存”** |
| **系统内存（RAM）** | **32 GB 及以上**（启动前建议关掉闲置大网页，留出 ≥12 GB 可用；空载实际仅占约 `9.8–10.3 GB`） | 24 GB *(16 GB 会卡顿)* | 点左侧 `内存` → 看右上角总容量和下方 **“可用”** |
| **硬盘剩余空间** | **≥ 55 GB** NVMe 固态硬盘（Q4 全套模型约 `37 GB` + `10 GB` 磁盘缓存 + 引擎） | 50 GB *(务必放固态硬盘，以发挥 `--ple-direct` 直读)* | 打开“此电脑”看本项目所在盘剩余空间 |

> **提示**：如果你手头已经准备好了 `bin\polystrata\` 和 `models\` 里的外部文件，**直接跳到第 4 步双击根目录 `一键启动服务.bat` 就能用！**

---

## 第 2 步：安装 Python 与少量依赖（仅 2 分钟，已装可跳过）

1. 打开浏览器访问 Python 官网：`https://www.python.org/downloads/`，下载最新的 **Windows 64-bit 安装包（Python 3.11 ~ 3.14 均可）**。
2. 双击安装包时，**最下面有一个复选框 `Add python.exe to PATH`，务必打勾！** 然后点 `Install Now` 一路完成。
3. 安装 `PolyStrata` 服务端与下载器所需的少量 Python 依赖：
   ```powershell
   python -m pip install -r requirements.txt
   ```
4. 验证是否装好：在项目文件夹空白处 **右键 → 在终端中打开**，输入下面命令回车：
   ```powershell
   powershell -ExecutionPolicy Bypass -File .\scripts\check_system.ps1
   ```
   能看到 `Python : Ready` 和你的 NVIDIA 显卡型号（及 CUDA 13.x）就说明环境过关！

---

## 第 3 步：准备必备大文件（全部直链见 [DOWNLOADS.md](DOWNLOADS.md)）

因为满血 Q4 模型和推理引擎体积约 37 GB，且受第三方开源/专有协议边界约束，不会随代码仓库打包。请按下面清单准备（用第 2 步的 `check_system.ps1` 可以一眼看出缺哪个）：

| 编号 | 文件名 | 必须放到哪个文件夹 | 大小核对 | 获取方式与直链 |
| :---: | :--- | :--- | :---: | :--- |
| **1** | `strata-poly.exe`、`strata-vision.exe`、`profiles\qwen4exp-40x256.prof`、`terminal\` | `bin\polystrata\` | 解压后完整目录 | 打开 [PolyStrata Releases](https://github.com/simplexai-labs/PolyStrata/releases)（已验证正式版：[v0.2.20-poly.16](https://github.com/simplexai-labs/PolyStrata/releases/tag/v0.2.20-poly.16)），下载 Windows x64 CUDA 13 预编译包与同版本源码包中的 `terminal/` 目录，解压到 **`bin\polystrata\`** |
| **2** | `dealignai-Qwen4-35B-A3B-Q4_K_M.gguf`（主模型）<br>`dealignai-mtp-Qwen4-35B-A3B-Q4_K_M.gguf`（12-07 草稿头） | `models\` | `34.88 GiB` + `1.21 GiB` | **方法 A（推荐，自动断点续传 + SHA256 + MTP 头部修正）**：<br>`python .\scripts\download_model.py --workers 16 --proxy system`<br>**方法 B（无代理/国内镜像）**：<br>`python .\scripts\download_model.py --workers 16 --proxy none --mirror`<br>**方法 C（手动浏览器/IDM 下载）**：全部官方与国内直链及手动去尾维命令见 [DOWNLOADS.md](DOWNLOADS.md) |
| **3** | `mmproj-Qwen4-35B-A3B-BF16.gguf` *(无损看图投影器，可选)* | `models\` | `0.84 GiB` *(902,822,208 字节)* | 同上（`download_model.py` 默认自动随主模型一并下载）；直链见 [DOWNLOADS.md](DOWNLOADS.md) |
| **4** | `bin\llama.cpp\` 与 `bin\ffmpeg\` *(均可选，备用回溯用)* | `bin\llama.cpp\`<br>`bin\ffmpeg\` | 可留空 | 日常主力 `PolyStrata` **不需要**这两项；仅当你需回溯历史 Gen 2 引擎或视频抽帧时才需要（直链见 [DOWNLOADS.md](DOWNLOADS.md)） |

> **小贴士**：
> * **如果原下载链接以后变动，或想换成备选 Q4 模型**：直接打开 [dependency-replacement-guide-zh.md](dependency-replacement-guide-zh.md) 与 [model-evolution-archive-zh.md](model-evolution-archive-zh.md)（内含避坑黑名单与备选清单；哪怕缺了 `mmproj`，纯文字对话也依然能直接跑！）。
> * 如果需要手动指定本地代理端口（比如 Clash 默认 `7890` 或 `7897`），只需传 `--proxy` 参数：
>   `python .\scripts\download_model.py --workers 16 --proxy http://127.0.0.1:7890`
> * 下载中途断网不用怕，**再次运行同一条命令会自动从断点接着下**，不要删 `.part` 和 `.state.json` 文件。

---

## 第 4 步：傻瓜式一键开启 & 一键关闭（以后每天就点这两个按钮！）

打开项目根目录，你会看到两个中文名字的按钮：

### 🟢 开启服务：双击 **`一键启动服务.bat`**
1. 双击后会自动检查环境 → 后台拉起 `PolyStrata` 全局专家槽引擎（加载 `6,373/10,496` 最热 Q4 专家进显存、启用 512K 全显存动态 NVFP4 KV 与异步预取 NVMe 直读 PLE + 10GB 磁盘缓存）→ 等待服务就绪（约 **20~35 秒**）。
2. 看到下面这行提示就成功了：
   ```text
   ====================================================================
     [OK] 本地大模型服务已成功启动并就绪！

     网页对话 / 监控 : http://127.0.0.1:8090
     OpenAI 接口     : http://127.0.0.1:8090/v1
     Anthropic 接口  : http://127.0.0.1:8090/v1/messages
     模型 ID         : Qwen4-35B-A3B-Uncensored
     API Key         : sk-local (任意非空字符串)
   ====================================================================
   ```
3. 此时按任意键关掉这个提示黑框即可——**服务会在任务栏一个最小化窗口里安静运行，不会断**！

### 🔴 关闭服务：双击 **`一键关闭服务.bat`**
* 用完想玩游戏、剪视频或释放显卡显存/内存时，**直接双击 `一键关闭服务.bat`**。
* 它只会精准关掉本项目的推理引擎和服务端（绝不误杀你其他软件），确认 `8090/8091` 端口释放并打印释放后的显卡剩余显存。

---

## 第 5 步：怎么使用与接入常见软件？

### 方式 A：直接用浏览器聊天与看监控（零配置）
* 打开 Chrome / Edge 浏览器，地址栏输入：**`http://127.0.0.1:8090`** 即可直接对话、发图片，并实时查看生成速度、专家显存命中率（参考实测多轮对话 `95%–97%`）、显存占用与缓存统计。
* **关于网页里的“思考强度（Effort）”选项**：Qwen4 原生档位为 `off / low / high / xhigh`；网页下拉栏里的 **`Max` 档位会自动映射成 Qwen4 原生最高档 `xhigh`**（`Off` 关闭思考、`Low` 轻量思考、`Medium/High` 标准深度思考、`Max` 最高深度思考 `xhigh`）。

### 方式 B：接入 Claude Code / DeepSeek Harness (`dsh`) / Cherry Studio / Chatbox / Cursor 等

打开客户端的“自定义模型 / OpenAI 或 Anthropic 兼容 API”设置页面，**逐项照抄下面表格**：

| 客户端里看到的字段名称 | 填什么值 | 备注说明 |
| :--- | :--- | :--- |
| **Provider ID / 提供商标识** | `local-qwen4` | 任意小写英文标识 |
| **显示名称** | `Local Qwen4 35B-A3B Q4` | 随便写，方便自己认 |
| **API 协议** | `OpenAI Chat Completions` 或 `Anthropic Messages` | 原生同时支持 OpenAI `/v1/chat/completions`、`/v1/responses` 与 Anthropic `/v1/messages`（可直接接 Claude Code） |
| **API 地址 / Base URL** | OpenAI 填 **`http://127.0.0.1:8090/v1`**<br>Anthropic 填 **`http://127.0.0.1:8090`** | 注意 OpenAI 末尾带 `/v1`，Anthropic 不带 `/v1` |
| **API 密钥 / API Key** | **`sk-local`** | 本地免鉴权，填任意非空字符即可 |
| **模型 ID** | **`Qwen4-35B-A3B-Uncensored`** | 点客户端里的“获取可用模型”也能自动拉到 |
| **上下文窗口** | **`524288`** *(或 `512K`)* | 512K 全显存动态 NVFP4 KV 单通道独占，488K 满载依然 `1,759 pp/s` & `76–98 tok/s` 稳跑零内存压力 |
| **最大输出 Token 数** | **`65536`** *(64K，保最大历史容量)* 或 **`131072`** *(128K，防 `Max/xhigh` 超长思考截断)* | 与输入共享 512K 总窗口，服务端默认 `fit_max_tokens=True` 自动贴合绝不爆显存（**不要填 256K**，否则 Agent 会提前触发 `/compact`） |
| **输入类型** | 勾选 **文本 + 图片** | 默认弹性按需 GPU 1080p 视觉（平时 0 显存，发图按需借用 `1,472 MiB`，闲置 120 秒自动归还） |
| **推理等级（思考强度）** | 开启开关；`low`→`low`、`medium/high`→`high`、`max/xhigh`→`xhigh` | 服务端已自动完成 `Off/Low/Medium/High/Max` 映射 |

---

## 第 6 步：想切换不同速度/显存模式怎么办？

日常直接双击根目录的 **`一键启动服务.bat`** 就够了（512K 满血 Q4 单通道，16GB 卡参考实测空载内存仅 `9.8–10.3 GiB`，短中代码 `99–119 tok/s`，488K 满载仍稳跑 `76–98 tok/s`）。
如果有特殊场景，也可以先双击 `一键关闭服务.bat`，再去 **`scripts\`** 文件夹里双击下面几个预设脚本：

| 脚本文件 | 适合什么场景 | 特点 |
| :--- | :--- | :--- |
| 根目录 **`一键启动服务.bat`** *(推荐默认)* | 日常编码、中文深度思考、Claude Code / Agent、看图、512K 超长文档 | `512K` + 全显存动态 `nvfp4` KV（融合 QSA v3 核）+ 异步预取 PLE (`PLE_AHEAD` + `4M` 热行缓存) + 全 248K 无损草稿粗筛 (`--draft-screen`) + `10 GB` 磁盘缓存（488K 满载 **`76–98 tok/s`**、空载仅 `9.8 GiB` 内存） |
| `scripts\start_1_recommended_balanced.bat` | 与一键启动等价的 512K 单通道主力（前台终端可见实时日志） | `512K` + `--kv nvfp4 --kv-block-cache 0` + `--vram-reserve-mib 832` |
| `scripts\start_2_max_speed_tight_vram.bat` | **32K 短中对话无损极速版** | `32K` 上下文 + 全显存 `q8_0` KV + `--vram-reserve-mib 832` |
| `scripts\start_3_long_ctx_128k.bat` | 128K 严格 `q8_0` 无损长文模式 | `128K` + `--kv q8_0 --kv-block-cache 4096` + `--vram-reserve-mib 832` |
| `scripts\start_4_smart_habit_adaptive.bat` | 命令行自定义传参入口 | 直接透传参数给 `launch_polystrata.py`（如切回无损 256K `--ctx 262144 --kv q8_0 --kv-block-cache 4096`、`--vision gpu`） |
| **8GB / 12GB 显卡用户** | 显存小于 16GB 时稳跑满血 Q4 | 在终端运行：`.\一键启动服务.bat --ctx 131072 --vram-reserve-mib 896`（8GB 卡可再加 `--vision off --vram-reserve-mib 640`） |

---

## 第 7 步：常见报错排障

1. **双击 `.bat` 提示“未检测到 Python 3”**
   * 说明装 Python 时忘勾 `Add python.exe to PATH`。重新运行 Python 安装包 → 点 `Modify` → 勾选 `Add Python to environment variables` 即可。
2. **提示显存不足、速度突然变慢或启动 180 秒超时**
   * 先关掉游戏、视频剪辑、AI 绘图软件或多余的 Chrome/Edge 视频标签页；
   * 先双击 `一键关闭服务.bat`，再在终端试着降低上下文启动：`.\一键启动服务.bat --ctx 131072`；
   * 详细报错日志在 **`logs\polystrata_engine.log`** 文件末尾（正常启动应能看到 `PLE table read through the direct row reader`）。
3. **浏览器打不开 `http://127.0.0.1:8090`，但启动脚本显示成功**
   * 检查你是否开了代理软件（Clash/v2rayN）的“全局代理/TUN”把 `127.0.0.1` 拐进了代理！在代理软件的“绕过列表/Bypass”里加上 `127.0.0.1;localhost` 即可。
4. **想自测推理速度到底快不快**
   * 服务启动后，在项目文件夹空白处右键打开终端，运行：
     ```powershell
     python .\scripts\smoke_test.py --no-think --max-tokens 256
     ```
     能看到模型回复和实时 `Prefill` / `Decode (tok/s)` 速度（16GB 卡参考实测约 **`99–120 tok/s`**）！
5. **想彻底清理 10GB 磁盘缓存腾空间**
   * 先双击 **`一键关闭服务.bat`**，然后直接删除 `cache\polystrata_disk\` 与 `cache\polystrata_shared\` 里的文件（保留 `cache\.gitkeep`），下次启动会自动重新建立干净缓存池（不会影响模型）。
