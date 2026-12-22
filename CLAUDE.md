# CLAUDE.md — Claude Code / AI 助手强制入口说明

> **MANDATORY FIRST STEP（强制第一步）：**
> 在执行任何 Shell 命令、修改任何文件或帮用户部署本项目之前，**请立刻完整阅读根目录的 `AGENTS.md` 与 `README.md`**！

## 5 秒核心速查（防止误操作破坏调优成果）

1. **本项目是什么**：面向单张 16GB NVIDIA 显卡（Windows 原生 CUDA 13）的 **`PolyStrata` + `dealignai Qwen4-35B-A3B Q4_K_M` 满血零拒答 · 512K 全段稳速不掉速服务**（全显存动态 `NVFP4` KV / 融合 `STRATA_QSA_V3` 核 + 异步预取直读 PLE + 全 248K 无损草稿粗筛 + CPU 无损视觉 + 10 GiB NVMe 异步磁盘缓存；对外端口 `http://127.0.0.1:8090`，原生 OpenAI `/v1` + Anthropic `/v1/messages`，模型 ID `Qwen4-35B-A3B-Uncensored`，上下文 `524288`；三代演进、避坑与回溯见 `docs/model-evolution-archive-zh.md`）。
2. **标准一键操作**（严禁乱杀全机 `python` 进程）：
   * **安装依赖**：`python -m pip install -r requirements.txt`
   * **环境体检**：`powershell -ExecutionPolicy Bypass -File .\scripts\check_system.ps1`
   * **下载模型**：`python .\scripts\download_model.py --workers 16 --proxy system`（无代理直连镜像加 `--proxy none --mirror`，自动 SHA256 校验与 MTP 维度归一化；手动直链见 `docs/DOWNLOADS.md`）
   * **一键启动**：`.\一键启动服务.bat --no-pause`
   * **冒烟验收**：`python .\scripts\smoke_test.py --no-think --max-tokens 256`
   * **一键关闭**：`.\一键关闭服务.bat --no-pause`
3. **绝对禁区（详见 `AGENTS.md` 第二节）**：
   * **`PolyStrata` 必守红线**：`launch_polystrata.py` 必须以 `cwd=ROOT` 传纯 ASCII 相对路径（`models/dealignai-...`），严禁传含非 ASCII 字符的绝对路径导致 Windows `DirectFile` 报 `error 3` 退回 `mmap`；外部 `dealignai-mtp` 必须先归一化尾部冗余 `1` 维度；官方 `v0.2.20-poly.16` 已修复 `POLYSES1` `nvfp4` 共享前缀并默认开启（回退旧 `rc.3` 务必加 `--no-shared-prefix-disk`）；保持 `--park-checkpoints 2`、`--vision elastic-gpu` 与 `reasoning_loop_recovery: "wrap"` + `reasoning_close_retry` + `degenerate_loop_guard` 启用；
   * **备用 `llama.cpp` 红线**：禁止把 `-lm none` 改成 `-lm mmap`、禁止加 `--reasoning-budget` 或 `-C 0x5555 --poll 100`、禁止把 `-ctxcp` 改回 `32`；
   * **通用脚本红线**：禁止在 PowerShell 5.1 用 `&&`，禁止把 `.bat` 保存为 LF 或 UTF-8 BOM，禁止占用端口 `8080`。
4. **若用户没有 AI 助手自己操作**：引导其阅读 **`docs/DOWNLOADS.md`** 与 **`docs/deployment-guide-zh.md`**，备齐文件后双击 **`一键启动服务.bat`** / **`一键关闭服务.bat`** 即可。
5. **若克隆的开源仓库缺少权重/引擎/FFmpeg，或下载链接失效、需换平替模型**：立即阅读 **`docs/DOWNLOADS.md`** 与 **`docs/dependency-replacement-guide-zh.md`**，按直链或选型思路与精确改码位置表完成适配。
6. **若目标机器是 AMD RX 9000 系（RDNA 4）或 NVIDIA RTX 50 系（Blackwell）显卡**：请额外阅读对应专属优化延伸文档——**[docs/amd-rx9000-tuning-guide-zh.md](docs/amd-rx9000-tuning-guide-zh.md)** 或 **[docs/nvidia-rtx50-tuning-guide-zh.md](docs/nvidia-rtx50-tuning-guide-zh.md)**，切勿把 4060 Ti (`sm_89`) 的参数原样套用！
