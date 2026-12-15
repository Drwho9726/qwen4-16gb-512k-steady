# 人类零基础部署指南（无需任何 AI，照着双击就能跑）

> **适合人群**：电脑上**没有 AI 编程助手**，或者不想折腾复杂命令行，只想按步骤把这套 **Qwen4-35B-A3B 满血去审查 + 200K 长上下文 + 图片/视频理解 + 多代理蜂群** 本地大模型跑起来的普通用户。
> **操作难度**：只要会下载文件、解压压缩包、双击 `.bat` 文件就能完成！

---

## 第 1 步：花 1 分钟确认你的电脑能不能跑

按下键盘 **`Ctrl + Shift + Esc`** 打开“任务管理器” → 点左侧 **“性能”**，核对下面 3 项：

| 硬件项 | 推荐配置（开箱直接爽跑） | 最低门槛 | 怎么在任务管理器里看 |
| :--- | :--- | :--- | :--- |
| **显卡（GPU）** | **NVIDIA 显卡 16GB 显存及以上**<br>*(如 RTX 4060 Ti 16GB / 4070 Ti Super / 3090 / 4090 / 5070 Ti)* | NVIDIA 12GB 显存<br>*(启动时需降上下文，见第 6 步)* | 点左侧 `GPU` → 看下方 **“专用 GPU 内存”** |
| **系统内存（RAM）** | **32 GB 及以上**（启动前建议关掉几十个闲置网页，留出 ≥14 GB 可用） | 24 GB *(16 GB 会卡顿)* | 点左侧 `内存` → 看右上角总容量和下方 **“可用”** |
| **硬盘剩余空间** | **≥ 40 GB** 固态硬盘（模型 23 GB + 10 GB 缓存 + 引擎） | 35 GB | 打开“此电脑”看本项目所在盘剩余空间 |

> **提示**：如果你手头已经准备好了 `bin\` 和 `models\` 里的外部文件，**直接跳到第 4 步双击根目录 `一键启动服务.bat` 就能用！**

---

## 第 2 步：安装 Python（仅 2 分钟，如果已装可跳过）

1. 打开浏览器访问 Python 官网：`https://www.python.org/downloads/`，下载最新的 **Windows 64-bit 安装包（Python 3.11 ~ 3.14 均可）**。
2. 双击安装包时，**最下面有一个复选框 `Add python.exe to PATH`，务必打勾！** 然后点 `Install Now` 一路完成。
3. 验证是否装好：在项目文件夹空白处 **右键 → 在终端中打开**，输入下面命令回车：
   ```powershell
   powershell -ExecutionPolicy Bypass -File .\scripts\check_system.ps1
   ```
   能看到 `Python : Ready` 和你的 NVIDIA 显卡型号就说明环境过关！

---

## 第 3 步：准备 4 个必备大文件（如果文件夹里已有可跳过）

因为大模型和推理引擎体积超过 23 GB，且受第三方开源/专有协议边界约束，不会随代码仓库一起打包。请按下面清单确认它们都在对应文件夹里（用第 2 步的 `check_system.ps1` 可以一眼看出缺哪个）：

| 编号 | 文件名 | 必须放到哪个文件夹 | 大小核对 | 获取方式 |
| :---: | :--- | :--- | :---: | :--- |
| **1** | `llama-server.exe` 及同包 `.dll` | `bin\llama.cpp\` | 解压后多个文件 | 打开 `https://github.com/ggml-org/llama.cpp/releases`，下载对应 Windows x64 CUDA 的两个 zip 包（`llama-*-bin-win-cuda-*-x64.zip` 与 `cudart-llama-bin-win-cuda-*-x64.zip`），**全部解压到 `bin\llama.cpp\` 目录** |
| **2** | `Qwen4-35B-A3B-Uncensored-HC-IQ3_S.gguf` | `models\` | `21.77 GB` *(23,378,656,160 字节)* | **方法 A（推荐，支持断点续传）**：直接双击 `scripts\download_hc_iq3_s.bat`（自动跟随系统代理连下编号 2 和 3）<br>**方法 B（无代理/国内镜像）**：在终端运行 `python .\scripts\download_model.py --workers 16 --with-mmproj --proxy none --mirror` |
| **3** | `mmproj-Qwen4-35B-A3B-Uncensored-F16.gguf` | `models\` | `857.6 MB` *(899,283,648 字节)* | 同上（`download_hc_iq3_s.bat` 已包含 `--with-mmproj`，会自动一起下载） |
| **4** | `ffmpeg.exe` 与 `ffprobe.exe` *(可选，看视频才需要)* | `bin\ffmpeg\` | 各约 `79 MB` | 国内直连下载：`https://cdn.npmmirror.com/binaries/ffmpeg-static/b6.1.1/ffmpeg-win32-x64`（改名为 `ffmpeg.exe`）和 `ffprobe-win32-x64`（改名为 `ffprobe.exe`）放入 `bin\ffmpeg\` |

> **小贴士**：
> * **如果上面的某个下载链接以后失效了、协议变了，或者你想换成别的模型**：直接打开 [dependency-replacement-guide-zh.md](dependency-replacement-guide-zh.md)，里面把每个文件的选型思路、平替找法和改哪几行代码都写得清清楚楚（哪怕缺了 `mmproj` 或 `ffmpeg`，纯文字对话也依然能直接跑！）。
> * 如果需要手动指定本地代理端口（例如 Clash 默认 `7890` 或 `7897`），可以在终端运行：
>   `python .\scripts\download_model.py --workers 24 --with-mmproj --proxy http://127.0.0.1:7890`
> * 下载中途断网不用怕，**再次运行同一条命令会自动从断点接着下**，不要删 `.part` 文件。

---

## 第 4 步：傻瓜式一键开启 & 一键关闭（以后每天就点这两个按钮！）

打开项目根目录，你会看到两个中文名字的按钮：

### 🟢 开启服务：双击 **`一键启动服务.bat`**
1. 双击后会自动检查环境 → 后台拉起推理引擎和 10GB 缓存网关 → 等待模型加载进显卡（约 **15~30 秒**）。
2. 看到下面这行提示就成功了：
   ```text
   ====================================================================
     [OK] 本地大模型服务已成功启动并就绪！

     网页聊天界面 : http://127.0.0.1:8090
     缓存监控看板 : http://127.0.0.1:8090/cache/stats
     Agent 接口   : http://127.0.0.1:8090/v1
     模型 ID      : Qwen4-35B-A3B-Uncensored
     API Key      : sk-local (任意非空字符串)
   ====================================================================
   ```
3. 此时按任意键关掉这个提示黑框即可——**服务会在任务栏一个最小化窗口里安静运行，不会断**！

### 🔴 关闭服务：双击 **`一键关闭服务.bat`**
* 用完想玩游戏、剪视频或释放显卡显存/内存时，**直接双击 `一键关闭服务.bat`**。
* 它只会精准关掉本项目的推理引擎和网关（绝不误杀你其他软件），确认 `8090/8091` 端口释放并打印释放后的显卡剩余显存。

---

## 第 5 步：怎么使用与接入常见软件？

### 方式 A：直接用浏览器聊天（零配置）
* 打开 Chrome / Edge 浏览器，地址栏输入：**`http://127.0.0.1:8090`** 即可直接对话、发图片、传视频。
* 想看缓存命中率、省了多少 Token、蜂群并发状态：打开 **`http://127.0.0.1:8090/cache/stats`**。

### 方式 B：接入 DeepSeek Harness (`dsh`) / Cherry Studio / Chatbox / Cursor 等

打开客户端的“自定义模型 / OpenAI 兼容 API”设置页面，**逐项照抄下面表格**：

| 客户端里看到的字段名称 | 填什么值 | 备注说明 |
| :--- | :--- | :--- |
| **Provider ID / 提供商标识** | `local-qwen4` | 任意小写英文标识 |
| **显示名称** | `Local Qwen4 35B-A3B` | 随便写，方便自己认 |
| **API 协议** | `OpenAI Chat Completions` | 也原生兼容 OpenAI Responses 和 Anthropic `/v1/messages` |
| **API 地址 / Base URL** | **`http://127.0.0.1:8090/v1`** | 注意末尾带 `/v1`；如果用 Anthropic 协议则填 `http://127.0.0.1:8090` |
| **API 密钥 / API Key** | **`sk-local`** | 本地免鉴权，填任意非空字符即可 |
| **模型 ID** | **`Qwen4-35B-A3B-Uncensored`** | 点客户端里的“获取可用模型”也能自动拉到 |
| **上下文窗口** | **`204800`** *(或 `200K`)* | 3 个并发蜂群槽动态共享 200K 池，单对话可用满完整 200K |
| **最大输出 Token 数** | **`65536`** *(或 `64K`)* | 与输入共享 200K 总窗口，绝不会因为输入长导致爆显存 |
| **输入类型** | 勾选 **文本 + 图片** | 视频也原生支持（按 OpenAI `video_url` 传） |
| **推理等级（思考强度）** | 开启开关；`low`→`low`、`medium`→`high`、`high`→`high`、`xhigh`→`xhigh` | 网关已自动兼容 `medium`/`minimal`/`max`/`none` 映射 |

> **DeepSeek Harness 蜂群并发小建议**：在 `dsh` 的 `Settings → Plugins → Subagent` 中把 `maxActiveSubagents` 设为 **`4 ~ 8`** 体验最顺滑；即使 AI 突发拉起几十上百个子代理，本机网关也会自动排队保活+限流，不会打崩显卡。

---

## 第 6 步：想切换不同速度/显存模式怎么办？

日常直接双击根目录的 **`一键启动服务.bat`** 就够了（它会自动按你此刻剩余显存算出最优配比）。
如果有特殊场景，也可以先双击 `一键关闭服务.bat`，再去 **`scripts\`** 文件夹里双击下面几个预设脚本：

| 脚本文件 | 适合什么场景 | 特点 |
| :--- | :--- | :--- |
| 根目录 **`一键启动服务.bat`** *(推荐默认)* | 日常编码、DeepSeek Harness 蜂群、看图看视频、200K 长文档 | 全机显存自适应（16GB 卡自动 13/40 层 GPU + 3 槽并行 + 200K + 10GB 缓存） |
| `scripts\start_1_recommended_balanced.bat` | 固定 16GB 卡主力参数（不随桌面波动） | 固定 `200K` + `3 槽` + `13 层 GPU` + `1300 MiB` 专家缓存 |
| `scripts\start_2_max_speed_tight_vram.bat` | **追求极限出字速度**（80+ tok/s，单人短中对话） | `32K` 上下文 + 单槽 + `3100 MiB` 超大专家缓存 + `mmproj` 进 GPU |
| `scripts\start_3_long_ctx_128k.bat` | 128K 中长上下文 + 3 槽蜂群（显存余量更宽） | `128K` + `3 槽` + 18 层 GPU |
| **12GB 显卡用户** | 显存只有 12GB 时防爆显存 | 在终端运行：`.\一键启动服务.bat --ctx 65536 --parallel 1` 或 `--ctx 131072 --parallel 2` |

---

## 第 7 步：常见报错排障

1. **双击 `.bat` 提示“未检测到 Python 3”**
   * 说明装 Python 时忘勾 `Add python.exe to PATH`。重新运行 Python 安装包 → 点 `Modify` → 勾选 `Add Python to environment variables` 即可。
2. **提示显存不足（CUDA out of memory）或启动 120 秒超时**
   * 先关掉游戏、视频剪辑、AI 绘图软件或多余的 Chrome/Edge 视频标签页；
   * 先双击 `一键关闭服务.bat`，再在终端试着降低上下文或并发启动：`.\一键启动服务.bat --ctx 131072 --parallel 2`；
   * 详细报错日志在 `logs\llama_server_smart.log` 文件末尾。
3. **浏览器打不开 `http://127.0.0.1:8090`，但启动脚本显示成功**
   * 检查你是否开了代理软件（Clash/v2rayN）的“全局代理/TUN”把 `127.0.0.1` 拐进了代理！在代理软件的“绕过列表/Bypass”里加上 `127.0.0.1;localhost` 即可。
4. **想自测推理速度到底快不快**
   * 服务启动后，在项目文件夹空白处右键打开终端，运行：
     ```powershell
     python .\scripts\smoke_test.py --no-think --max-tokens 128
     ```
     能看到模型回复和实时 `Prefill` / `Decode (tok/s)` 速度！
5. **想彻底清理 10GB 磁盘缓存腾空间**
   * 先双击 **`一键关闭服务.bat`**，然后直接删除 `cache\` 文件夹里的所有缓存文件（保留 `.gitkeep` 即可），下次启动会自动重新建立干净缓存池（不会影响模型）。
