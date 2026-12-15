# qwen4-local-swarm-gateway

面向单张消费级 16GB NVIDIA 显卡（Windows 原生 CUDA + 32GB 系统内存）的 **Qwen4-35B-A3B 满血本地推理自适应启动器、10 GiB 热度×时间衰减磁盘缓存与多槽蜂群 Agent 网关**，纯 Python 3.11+ 标准库实现（零外部运行时依赖）。

[English README](README_EN.md) | [AI 助手必读 SOP (AGENTS.md)](AGENTS.md) | [人类零基础部署指南](docs/deployment-guide-zh.md) | [依赖替换与自寻重建指南](docs/dependency-replacement-guide-zh.md) | [范围与隐私说明](docs/SCOPE.md)

> [!IMPORTANT]
> **按角色选择入口：**
> * 🤖 **AI 编程助手（Claude Code / Codex / Cursor / Antigravity / DeepSeek Harness 等）**：**先完整阅读 [AGENTS.md](AGENTS.md)**（或 [CLAUDE.md](CLAUDE.md)），严格按 6 步 SOP 执行并遵守 **10 条实测工程红线**。
> * 🧑 **无 AI 辅助的人类用户**：直接按 [docs/deployment-guide-zh.md](docs/deployment-guide-zh.md) 准备外部文件，之后双击根目录 **`一键启动服务.bat`** 开启、双击 **`一键关闭服务.bat`** 安全关闭。
> * 📦 **克隆仓库后缺少权重 / `llama.cpp` / `FFmpeg`，或想换模型**：阅读 [docs/dependency-replacement-guide-zh.md](docs/dependency-replacement-guide-zh.md)（本仓库不包含第三方模型权重、二进制引擎与个人运行缓存，详见 [NOTICE.md](NOTICE.md)）。

---

## 一、 核心能力（参考硬件实测）

> **实测口径说明**：下列吞吐、显存与并发数据均采集于参考测试平台（Windows 11 Pro 64-bit / NVIDIA RTX 4060 Ti 16GB Ada `sm_89` PCIe 4.0 x8 / AMD Ryzen 7 9700X 8C16T / 32 GB DDR5-6000 / NVMe SSD，搭配 `llama.cpp b13171` CUDA 版 + `Qwen4-35B-A3B-Uncensored-HC-IQ3_S.gguf` + `mmproj-F16.gguf`）。详细数据与被证伪方案见 [docs/hardware-tuning-report-zh.md](docs/hardware-tuning-report-zh.md)。

* **满血无审查 + 完整思考链**：针对 `heabsy/Qwen4-35B-A3B-Uncensored-GGUF` 的 `HC-IQ3_S`（`KL 0.0434`，21.77 GiB）与内嵌 `blk.40` MTP-2 投机解码优化，**零思考预算截断**，保留原生 `preserve_reasoning`。
* **200K 统一共享上下文 + 3 槽蜂群真并行**：`-c 204800 -np 3 -kvu -cb`，单 Agent 可用满 `204,800` tokens，多子代理并发动态共享池并连续批处理（参考平台实测单流 `63–70 tok/s`，3 槽聚合最高 `113.0 tok/s`，32K 冲速版 `78–83 tok/s`）。
* **百级蜂群突发防打崩保护**：`SwarmHTTPServer`（TCP backlog `256` + `TCP_NODELAY`）+ 3 槽 GPU 硬上限 + `64` 有界公平 FIFO 队列 + 每 4 秒节流 SSE 心跳防断连 + 超限标准 OpenAI `HTTP 429 Retry-After: 5` 背压 + 确定性同参请求 Single-Flight 合流（8 路并发 7 路 `HIT-RESPONSE-COALESCED`）。
* **双级本地上下文缓存（RAM + 10 GiB NVMe）**：`2 GiB` 按需内存缓存（`-cram 2048` 配 `-ctxcp 6 -cms 2048` 瘦身检查点）+ **`10 GiB` NVMe 热度 × 时间衰减磁盘缓存** + 4 项零显存命中率增强（**全历史 16 层 `assistant` 边界回溯**、**持久化最瘦共享根别名**、**模糊前缀分桶 + 引擎原生 LCP**、**MCP 工具列表全链路规范排序**）+ **同会话链式祖父快照前置回收**（实测跨槽共享前缀跳过 `99.3%–99.6%` 预填充，提速 `3.6× ~ 10×`）。
* **无损动态图像 + 视频多模态**：挂载无损 F16 视觉投影器（`--image-min-tokens 1024 --image-max-tokens 4096`）与可选本地 `FFmpeg`（`2.0 fps`，≤96 帧 / 48 秒无损直通，超长视频 `1280px/CRF20` 保护性抽帧）；缺失 `mmproj` 或 `FFmpeg` 时自动优雅降级。
* **全协议 Agent 规范兼容**：单端口 `http://127.0.0.1:8090` 同时提供 OpenAI `/v1/chat/completions`、OpenAI `/v1/responses`、Anthropic `/v1/messages` + `/v1/messages/count_tokens`、`/v1/models` 增强元数据、`/agent/config` 配置端点与 `/cache/stats` 监控看板。

---

## 二、 系统架构

```mermaid
flowchart TD
    Client["客户端 / Agent 蜂群<br/>(DeepSeek Harness / WebUI / OpenAI / Anthropic SDK)"]
    Proxy["透明缓存与蜂群网关 (scripts/cache_proxy.py :8090)<br/>SwarmHTTPServer (TCP backlog=256, TCP_NODELAY)"]
    Norm["1. 协议规范化 & 动态媒体管线<br/>reasoning_effort 映射 | tools 规范排序 | 图像/视频别名归一 & FFmpeg 溢出保护"]
    FastPath["2. Tier-2 确定性 0ms 快照 & Single-Flight 合流<br/>(temperature<=0.05 -> HIT-RESPONSE / HIT-RESPONSE-COALESCED)"]
    Sched["3. SlotPool 蜂群防打崩调度器<br/>3 槽 GPU 亲和 (Exact->Root->Fuzzy) | 64 有界 FIFO | SSE 心跳 | 满队 HTTP 429"]
    Engine["llama-server CUDA 引擎 (:8091)<br/>200K Unified KV (-kvu -cb -np 3) | -lm none | -ctxcp 6 -cms 2048 | MTP-2"]
    GPU["16GB NVIDIA GPU<br/>13/40 主层常驻 + 1200~1400 MiB 动态热点专家缓存 (ClassLRU) + q8_0 KV"]
    CPU["多核 CPU + 32GB DDR5<br/>27 层冷专家 CPU-Share 0.85 就地并发 + PLE 5.36G + mmproj F16 + RAM -cram 2048"]
    SSD["10 GiB NVMe 持久化缓存池 (scripts/cache_manager.py)<br/>热度x时间衰减 (TTL 168h, 半衰期 24h) | 持久化 prefix_aliases | 链式祖父前置回收"]

    Client --> Proxy --> Norm --> FastPath
    FastPath -- "未命中" --> Sched
    Sched <--> SSD
    Sched --> Engine
    Engine <--> GPU
    Engine <--> CPU
```

### 5 项关键反直觉调优结论

1. **坚持 `HC-IQ3_S` + 混合热点专家缓存，不降级到 `IQ2_M`**：`HC-IQ3_S` 去掉 5.36 GiB PLE 查表后核心重 `16.40 GiB`，但 Qwen4 存在强二八激活偏态（Top 25% 专家承接 `83.7%–93.6%` 激活）。静态 GPU 层 + 动态热点缓存 + `cpu-share 0.85` 让冷专家在 CPU 就地算完，既避免 `IQ2_M` 的 KL 散度翻倍（`0.0434 → 0.0910`），又绕开 PCIe 4.0 x8 上传瓶颈。
2. **坚持 `-lm none`、禁用 `-lm mmap`，并把 `-ctxcp` 从 `32` 降到 `6`**：Windows + `llama_moe_cache` 实测 `-lm mmap` 会拖入 `21.77 GiB` 文件页，反而多吃 `+5.73 GiB` 物理内存且降速 `19%–30%`；`-ctxcp 6 -cms 2048` 可让 6 轮 DeltaNet 快照从 `1,420 MiB` 瘦身 `2.65×` 至 `535 MiB`。
3. **200K 下 `mmproj` 放 CPU、32K 自动放 GPU**：`mmproj-F16` 占 `1,120 MiB` 显存，200K 下硬塞 GPU 会挤出 3 层主模型并拖慢所有文本 `-6 tok/s`；`smart_launch.py --mmproj-mode auto` 自动按剩余显存放置。
4. **网关 4 项零显存命中率增强 + 链式祖父前置回收**：解决工具截图回传断链（16 层 `assistant` 回溯）、重启丢根映射（持久化 `prefix_aliases`）、动态系统提示词尾部抖动（`4K/1.5K` 模糊分桶 + 引擎 LCP）、MCP 重连工具乱序（规范排序）与长会话旧档占盘问题。
5. **默认 3 槽并发 + 64 队列 + HTTP 429 背压**：相比 4 槽省下 `1.5–2.2 GiB` 内存并多留 1 层常驻 GPU，实测 6 并发与 24 并发压测总耗时反而更短且稳留 `626–770 MiB` 安全显存余量。

---

## 三、 仓库目录结构

```text
qwen4-local-swarm-gateway/
├── 一键启动服务.bat / 一键关闭服务.bat     # Windows 傻瓜式一键启停入口（CRLF + UTF-8 无 BOM）
├── AGENTS.md / CLAUDE.md                 # AI 编程助手强制 SOP 与 10 条红线
├── README.md / README_EN.md              # 中英双语总览
├── docs/
│   ├── deployment-guide-zh.md            # 人类零基础部署指南
│   ├── dependency-replacement-guide-zh.md# 开源依赖边界、平替寻源与换模型改码清单
│   ├── hardware-tuning-report-zh.md      # 参考硬件实测数据、显存账本与证伪档案
│   ├── model-selection-notes-zh.md       # Qwen4-35B-A3B 去审查版选型与量化对比
│   └── SCOPE.md                          # 项目范围、隐私与许可边界声明
├── scripts/
│   ├── smart_launch.py                   # 实时显存/内存感知自适应调度与预热启动器
│   ├── cache_proxy.py                    # 多槽蜂群网关 + 4 项命中增强 + Web 监控看板
│   ├── cache_manager.py                  # 10 GiB 热度×时间衰减缓存索引与链式回收器
│   ├── download_model.py                 # 24 线程断点续传模型/mmproj 下载器
│   ├── inspect_gguf_header.py            # 远程 8 MB 头部探测 GGUF 张量体积分布工具
│   ├── smoke_test.py                     # API 与生成速度冒烟验收脚本
│   ├── tune_benchmark.py                 # 本地 A/B 测速矩阵脚本
│   ├── wait_health.py                    # 一键启动健康等待与实时规格摘要助手
│   ├── check_system.ps1                  # 启动前 Python / 显存 / 内存 / 文件 / 端口体检
│   └── start_1~4*.bat / download_hc_iq3_s.bat
├── examples/
│   └── quickstart_client.py              # 纯标准库 OpenAI / 看板 / 配置调用示例
├── tests/                                # 零 GPU / 零外网依赖单元测试（含端到端 mock 网关）
├── bin/llama.cpp/ & bin/ffmpeg/          # 空目录占位（用户自行放置二进制，.gitignore 排除）
├── models/ & cache/                      # 空目录占位（用户自行下载模型，运行缓存自动生成）
└── logs/habit_prompts.txt                # 通用习惯提示词模板（其余日志与轨迹均被忽略）
```

---

## 四、 快速开始

### 1. 准备外部依赖（首次）

1. **环境体检**：
   ```powershell
   powershell -ExecutionPolicy Bypass -File .\scripts\check_system.ps1
   ```
2. **放置 `llama.cpp` Windows CUDA 预编译包**到 `bin\llama.cpp\`（确保存在 `bin\llama.cpp\llama-server.exe`）。
3. **下载主模型与视觉投影器**（自动跟随系统代理；如需镜像直连加 `--proxy none --mirror`）：
   ```powershell
   python .\scripts\download_model.py --workers 24 --with-mmproj
   ```
4. **（可选）放置 `ffmpeg.exe` / `ffprobe.exe`** 到 `bin\ffmpeg\`（仅视频输入需要；缺失时文本与图片照常运行）。

### 2. 一键启停与验收

```powershell
# 启动（也可直接双击根目录 一键启动服务.bat）
.\一键启动服务.bat --no-pause

# 冒烟验收
python .\scripts\smoke_test.py --no-think --max-tokens 128

# 运行纯标准库客户端示例
python .\examples\quickstart_client.py

# 安全关闭（也可直接双击根目录 一键关闭服务.bat）
.\一键关闭服务.bat --no-pause
```

* 网页聊天界面：`http://127.0.0.1:8090`
* 缓存与蜂群看板：`http://127.0.0.1:8090/cache/stats`
* OpenAI Base URL：`http://127.0.0.1:8090/v1`（Model：`Qwen4-35B-A3B-Uncensored`，Key：`sk-local`）
* Anthropic Base URL：`http://127.0.0.1:8090`

### 3. 运行单元测试（无需 GPU 或模型）

```bash
python -m pip install -r requirements-dev.txt
ruff check .
python -m pytest -q
```

---

## 五、 局限性与边界

* **平台倾向**：启动器显存/内存探测与一键 `.bat` 脚本面向 **Windows 10/11 + NVIDIA CUDA** 设计；`cache_manager.py` 与 `cache_proxy.py` 为跨平台纯 Python，可在 Linux/macOS 直接配合外部 `llama-server` 使用。
* **硬件基线**：默认 `HC-IQ3_S`（21.77 GiB）+ 200K / 3 槽参数面向 **≥16GB 显存 + ≥32GB 内存**调校；12GB 显卡或 16GB 内存主机需按 [AGENTS.md](AGENTS.md) 降档参数或换更小模型。
* **不打包外部资产**：模型权重、CUDA DLL、FFmpeg 二进制及本地运行缓存均由用户自行获取或本地生成，详见 [docs/SCOPE.md](docs/SCOPE.md) 与 [NOTICE.md](NOTICE.md)。

---

## 六、 作者与许可证

Copyright (c) 2026 [Drwho9726](https://github.com/Drwho9726)。本仓库自研脚本、网关代码与文档采用 [MIT License](LICENSE) 开源；第三方外部组件请遵守各自上游许可证（见 [NOTICE.md](NOTICE.md)）。
