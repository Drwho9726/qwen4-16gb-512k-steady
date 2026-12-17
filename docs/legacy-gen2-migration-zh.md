# 模型升级指南（人类阅读版 · Gen 2 历史归档）

> [!NOTE]
> **历史归档提示（2026-12-17）**：本文件记录的是本项目 **Gen 1 → Gen 2**（`llama.cpp` + `SMX3_XL + V2-DenseOnly`）的历史升级过程，已归档保留供回溯参考。
> **当前最新现役方案（Gen 3）** 已进一步跨代升级至 **`PolyStrata v0.2.20-poly.16-rc.3` + `dealignai Q4_K_M`（满血 4-bit、免 LoRA、200K 参考实测 `74–99 tok/s`、16 轮中文/NSFW `0/16` 拒答与零说教）**！
> 新部署或直接升级到 Gen 3，请阅读 **[DOWNLOADS.md](DOWNLOADS.md)**、**[deployment-guide-zh.md](deployment-guide-zh.md)** 与 **[model-evolution-archive-zh.md](model-evolution-archive-zh.md)**。

> **适用对象（历史 Gen 2 回溯）**：明确希望停留在 `llama.cpp` 引擎上运行 `SMX3_XL + V2-DenseOnly`（或需要原生 FFmpeg 视频输入）的用户。

---

## 一、 Gen 2 方案特点摘要

1. **解决 Gen 1 在中文下残留拒答的问题**：`synthetic0x/Qwen4-35B-A3B-Heretic-GGUF` 的 `SMX3_XL` + `V2-DenseOnly` 零拒答 LoRA 补丁在官方 288 题跨 10 语言与 4 档思考强度测试中软/硬拒答合计 `0/288`（`0.0%`）。
2. **智力与权衡**：注意力层、共享专家与输出头保留 `Q8_0`，PLE 查表升至 `Q5_0`（`13.11 GiB`）；代价是在 `GPQA-Diamond` 上微降 `-4.0%`，且高思考档偶发偏长（可用 `--lora-scale 0` 或 `1.25` 调节）。
3. **参考实测（RTX 4060 Ti 16GB + 32GB 内存，200K 单通道 `-np 1`）**：通过 `-lm none -lzm auto` 按需读盘，`llama-server` 内存约 `11.7–12.7 GiB`，代码 `62.0–64.4 tok/s`、中文思考 `58.9 tok/s`、7.2K 长文 `62.4 tok/s`。

---

## 二、 回溯到 Gen 2 的步骤

1. 先双击根目录 **`一键关闭服务.bat`** 释放端口与显存；
2. 按 **[DOWNLOADS.md](DOWNLOADS.md)** 第三节的直链下载 `bin/llama.cpp/` 与以下 3 个模型文件到 `models/` 并校验 SHA256：
   * `Qwen4-35B-A3B-Heretic-SMX3_XL.gguf`（`28.78 GiB`）
   * `Qwen4-35B-A3B-Heretic-V2-DenseOnly.gguf`（`1.30 MiB`）
   * `mtp-Qwen4-35B-A3B-Heretic-Q4_K_M.gguf`（`1.18 GiB`）
3. 在终端启动 Gen 2 引擎：
   ```powershell
   python .\scripts\smart_launch.py --ctx 204800 --parallel 1 --ncmoe 25 --cache-mib 1700
   ```
4. 运行 `python .\scripts\smoke_test.py --no-think --max-tokens 128` 验收；客户端地址仍为 `http://127.0.0.1:8090/v1`，模型 ID 可填 `Qwen4-35B-A3B-Uncensored` 或 `Qwen4-35B-A3B-Heretic`。
