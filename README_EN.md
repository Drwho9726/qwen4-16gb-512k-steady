# qwen4-local-swarm-gateway

Single-16GB NVIDIA GPU (Windows native CUDA 13 + 32GB RAM + NVMe SSD) deployment infrastructure for running **Qwen4-35B-A3B Q4_K_M** at **200K lossless context** with **PolyStrata** (global per-expert VRAM pool, bit-exact host-KV block cache, direct NVMe PLE streaming, native OpenAI/Anthropic APIs, CPU-offloaded vision), plus a zero-dependency pure-Python **`llama.cpp` Swarm caching gateway** retained for fallback and video workflows.

[中文文档 (README.md)](README.md) | [External Downloads & Checksums](docs/DOWNLOADS.md) | [Agent SOP (AGENTS.md)](AGENTS.md) | [Scope & Privacy](docs/SCOPE.md) | [Third-Party Notices](NOTICE.md)

---

## Key Capabilities (Gen 3 Active Stack)

> **Reference benchmark platform:** Windows 11 Pro 64-bit, NVIDIA RTX 4060 Ti 16GB (Ada `sm_89`, PCIe 4.0 x8), AMD Ryzen 7 9700X (8C/16T), 32 GB DDR5-6000, NVMe SSD, running `PolyStrata v0.2.20-poly.16-rc.3` with `dealignai/Qwen4-35B-A3B-UNCENSORED-GGUF` (`Q4_K_M` + 12-07 `mtp-Q4_K_M` + `mmproj-BF16`). Full evolution logs, avoidance list, and A/B tables are in [docs/model-evolution-archive-zh.md](docs/model-evolution-archive-zh.md) and [docs/hardware-tuning-report-zh.md](docs/hardware-tuning-report-zh.md).

* **Full Q4_K_M Zero-Refusal Reasoning (No LoRA Required):** Deploys `dealignai/Qwen4-35B-A3B-UNCENSORED-GGUF` `Q4_K_M` (`34.88 GiB`, Mean KL `0.0349`, HarmBench-240 `0` hard / `0` soft refusals, MMLU-570 `90.53%`, `0/16` refusals & `0/16` lecturing on 16-turn ZH/thinking/NSFW checks) paired with 12-07 `mtp-Q4_K_M` (`1.21 GiB`, auto-normalized via lossless `squeeze_mtp_header()`) and lossless `mmproj-BF16` (`0.84 GiB`).
* **Global Per-Expert VRAM Pool + Bit-Exact 200K KV + Direct NVMe PLE:** `scripts/launch_polystrata.py` launches `strata-poly.exe` with `--kv q8_0 --kv-block-cache 4096 --vram-pool --vram-reserve-mib 1088 --ple-direct` using `cwd=ROOT` and **pure ASCII relative paths** (preventing Windows `CreateFileA` `error 3` fallback to `mmap` on non-ASCII workspace paths). On 16GB VRAM, `~6,318/10,496` (60.2%) Q4 experts reside in VRAM (`95.2%–97.0%` chat hit rate), reaching **`86.7–99.0 tok/s`** on code, **`74.4–93.2 tok/s`** on Chinese thinking, **`1,753 pp/s` / `74.1 tok/s`** on 5.6K prompts, **`759–877 MiB`** free VRAM, and **`12.40 GiB`** process RSS.
* **Native OpenAI + Anthropic APIs & Multi-Tier Prefix Caching:** Single port `http://127.0.0.1:8090` serves OpenAI (`/v1/chat/completions`, `/v1/responses`), native Anthropic (`/v1/messages` for Claude Code), Web Monitor UI, Radix prefix reuse, `2 GiB` RAM parked sessions, `1 GiB` shared prefix cache, `10 GiB` NVMe async disk cache, and on-demand CPU vision (`strata-vision.exe`).
* **Legacy `llama.cpp` Swarm Gateway Retained:** `scripts/smart_launch.py`, `scripts/cache_proxy.py`, and `scripts/cache_manager.py` remain fully maintained as a zero-dependency pure-Python fallback for `llama.cpp` multi-slot Swarm scheduling (HTTP 429 backpressure, single-flight coalescing, 16-turn backtrack, fuzzy LCP) and native `FFmpeg` video frame compaction.

---

## External Large Downloads (Not Bundled in Git)

This repository contains **zero** model weights, binaries, or local caches. Download external assets from their official sources (full mirrors, byte counts, and SHA256 checksums are in [docs/DOWNLOADS.md](docs/DOWNLOADS.md)):

| Asset | Destination | Size | Direct Link / Source |
| :--- | :--- | :---: | :--- |
| **PolyStrata Engine (`v0.2.20-poly.16-rc.3`)** | `bin/polystrata/` | Prebuilt CUDA 13 + `terminal/` | [GitHub Releases](https://github.com/simplexai-labs/PolyStrata/releases) / [v0.2.20-poly.16-rc.3](https://github.com/simplexai-labs/PolyStrata/releases/tag/v0.2.20-poly.16-rc.3) |
| **Main Model** (`dealignai-Qwen4-35B-A3B-Q4_K_M.gguf`) | `models/` | `34.88 GiB` | [Hugging Face](https://huggingface.co/dealignai/Qwen4-35B-A3B-UNCENSORED-GGUF/resolve/main/Qwen4-35B-A3B-Q4_K_M.gguf) \| [hf-mirror](https://hf-mirror.com/dealignai/Qwen4-35B-A3B-UNCENSORED-GGUF/resolve/main/Qwen4-35B-A3B-Q4_K_M.gguf) |
| **12-07 MTP Drafter** (`dealignai-mtp-Qwen4-35B-A3B-Q4_K_M.gguf`) | `models/` | `1.21 GiB` | [Hugging Face](https://huggingface.co/dealignai/Qwen4-35B-A3B-UNCENSORED-GGUF/resolve/main/mtp-Qwen4-35B-A3B-Q4_K_M.gguf) \| [hf-mirror](https://hf-mirror.com/dealignai/Qwen4-35B-A3B-UNCENSORED-GGUF/resolve/main/mtp-Qwen4-35B-A3B-Q4_K_M.gguf) |
| **Vision Projector** (`mmproj-Qwen4-35B-A3B-BF16.gguf`, optional) | `models/` | `0.84 GiB` | [Hugging Face](https://huggingface.co/dealignai/Qwen4-35B-A3B-UNCENSORED-GGUF/resolve/main/mmproj-Qwen4-35B-A3B-BF16.gguf) \| [hf-mirror](https://hf-mirror.com/dealignai/Qwen4-35B-A3B-UNCENSORED-GGUF/resolve/main/mmproj-Qwen4-35B-A3B-BF16.gguf) |
| **Optional Backup (`llama.cpp` / `FFmpeg`)** | `bin/llama.cpp/`<br>`bin/ffmpeg/` | Optional | [llama.cpp Releases](https://github.com/ggml-org/llama.cpp/releases) \| [FFmpeg Builds](https://www.gyan.dev/ffmpeg/builds/) |

---

## Quick Start

```powershell
# 1. Install Python packages required by PolyStrata server & resumable Xet-safe downloader
python -m pip install -r requirements.txt

# 2. Pre-flight hardware & file check
powershell -ExecutionPolicy Bypass -File .\scripts\check_system.ps1

# 3. Download dealignai Q4_K_M + 12-07 MTP + BF16 mmproj (auto SHA256 + lossless MTP dim squeeze)
python .\scripts\download_model.py --workers 16 --proxy system

# 4. Dry-run launch plan (no side effects)
python .\scripts\launch_polystrata.py --dry-run

# 5. Start & verify
.\一键启动服务.bat --no-pause
python .\scripts\smoke_test.py --no-think --max-tokens 256

# 6. Safe shutdown
.\一键关闭服务.bat --no-pause
```

### Run Unit & Mock E2E Tests (No GPU / No Network Needed)

```bash
python -m pip install -r requirements.txt -r requirements-dev.txt
ruff check .
python -m pytest -q
```

---

## License

First-party scripts, gateway code, tests, and documentation are released under the [MIT License](LICENSE). All external engines, runtimes, and model weights retain their upstream licenses; see [NOTICE.md](NOTICE.md).
