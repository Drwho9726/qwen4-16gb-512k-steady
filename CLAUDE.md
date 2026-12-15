# CLAUDE.md — Claude Code / AI 助手强制入口说明

> **MANDATORY FIRST STEP（强制第一步）：**
> 在执行任何 Shell 命令、修改任何文件或帮用户部署本项目之前，**请立刻完整阅读根目录的 `AGENTS.md` 与 `README.md`**！

## 5 秒核心速查（防止误操作破坏调优成果）

1. **本项目是什么**：面向单张 16GB NVIDIA 显卡（Windows 原生 CUDA）的 **Qwen4-35B-A3B 满血去审查 + 200K 上下文 + 3 槽蜂群并行 + 无损图像/视频 + 10 GiB NVMe 智能缓存网关**（对外端口 `http://127.0.0.1:8090/v1`，内部后端 `8091`，模型 ID `Qwen4-35B-A3B-Uncensored`）。
2. **标准一键操作**（严禁乱杀全机 `python` 进程）：
   * **环境体检**：`powershell -ExecutionPolicy Bypass -File .\scripts\check_system.ps1`
   * **下载模型**：`python .\scripts\download_model.py --workers 24 --with-mmproj --proxy system`（无代理直连镜像加 `--proxy none --mirror`）
   * **一键启动**：`.\一键启动服务.bat --no-pause`
   * **冒烟验收**：`python .\scripts\smoke_test.py --no-think --max-tokens 128`
   * **一键关闭**：`.\一键关闭服务.bat --no-pause`
3. **绝对禁区（详见 `AGENTS.md` 第二节）**：
   * 禁止把 `-lm none` 改成 `-lm mmap`（实测多吃 `+5.73 GiB` 内存且慢 25–30%）；
   * 禁止加 `--reasoning-budget` 阉割思考或加 `-C 0x5555 --poll 100` 绑核降速；
   * 禁止把 `--image-min-tokens` 降到 `1024` 以下或把 `-ctxcp` 改回 `32`；
   * 禁止在 PowerShell 5.1 用 `&&`，禁止把 `.bat` 保存为 LF 或 UTF-8 BOM，禁止占用端口 `8080`。
4. **若用户没有 AI 助手自己操作**：引导其直接阅读 **`docs/deployment-guide-zh.md`**，双击 **`一键启动服务.bat`** / **`一键关闭服务.bat`** 即可。
5. **若克隆的开源仓库缺少权重/引擎/FFmpeg，或下载链接失效、需换平替模型**：立即阅读 **`docs/dependency-replacement-guide-zh.md`**，按选型思路与精确改码位置表自行找齐平替并适配。
