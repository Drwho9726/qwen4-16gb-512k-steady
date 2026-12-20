# qwen4-16gb-512k-steady

[![License: MITNC-1.0](https://img.shields.io/badge/License-MITNC--1.0-red.svg)](LICENSE)

Single-16GB consumer GPU deployment & tuning stack for **Qwen4-35B-A3B Q4_K_M** that sustains **steady, non-throttling throughput across a full 512K (`524,288`) context window** on Windows native CUDA 13 + 32 GB RAM + NVMe SSD — achieving **`99–129 tok/s`** at short/mid contexts, **`76.5–97.6 tok/s`** at **488K filled context** (`1,759 pp/s` prefill, **`15/15`** strict long-context reasoning score), **`9.8 GiB`** idle RSS with **zero host RAM pressure**, plus dedicated extension guides for **AMD RX 9000 (RDNA 4)** and **NVIDIA RTX 50 (Blackwell)** GPUs.

[中文文档 (README.md)](README.md) | [External Downloads & Checksums](docs/DOWNLOADS.md) | [Agent SOP (AGENTS.md)](AGENTS.md) | [AMD RX 9000 Guide](docs/amd-rx9000-tuning-guide-zh.md) | [NVIDIA RTX 50 Guide](docs/nvidia-rtx50-tuning-guide-zh.md) | [Scope & Privacy](docs/SCOPE.md) | [Third-Party Notices](NOTICE.md)

---

## Sustained 512K Benchmark Highlights (Gen 3.3 Active Stack)

> **Reference consumer desktop:** Windows 11 Pro 64-bit, NVIDIA RTX 4060 Ti 16GB (Ada `sm_89`, `288 GB/s`, PCIe 4.0 x8), AMD Ryzen 7 9700X (8C/16T), 32 GB DDR5-6000, NVMe SSD, running `PolyStrata v0.2.20-poly.16-rc.3` with `dealignai/Qwen4-35B-A3B-UNCENSORED-GGUF` (`Q4_K_M` + 12-07 `mtp-Q4_K_M` + `mmproj-BF16`). Full evolution history, avoidance list, and `200K / 256K / 384K / 512K / 1M` A/B logs are in [docs/model-evolution-archive-zh.md](docs/model-evolution-archive-zh.md) and [docs/hardware-tuning-report-zh.md](docs/hardware-tuning-report-zh.md).

| Context Depth | Prefill | Decode / Sustained Follow-up | Host RSS & RAM Pressure | Verification |
| :---: | :---: | :---: | :---: | :---: |
| **0K Code** | — | **`99.4–118.8 tok/s`** (peak `120.3`) | **`9.77–10.27 GiB`** · `0` pressure | `6,373/10,496` (60.7%) experts in VRAM |
| **0K ZH Thinking** | — | **`129.2 tok/s`** | **`782–910 MiB`** free VRAM | `0/16` refusals & `0/16` lecturing |
| **128K** | **`2,017 pp/s`** | **`108.2 tok/s`** | `0` pressure | Fused `STRATA_QSA_V3` Tensor Core active |
| **256K** | **`1,994 pp/s`** | **`94.6 tok/s`** | `0` pressure | Zero block-cache fallback |
| **385K** | **`1,893 pp/s`** | **`94.9 tok/s`** | `0` pressure | `14/14` (100%) long-context checks |
| **488K (512K window)** | **`1,759 pp/s`** | **`97.6`** / follow-up **`85.5`** / 2K thinking bugfix **`75.8–78.8 tok/s`** | **`15.45 GiB`** (`8.98 GiB` RAM free · **`0`** pressure) | **`15 / 15` (100%)** strict needle + multi-hop + bugfix suite |

### Key Engineering Pillars
* **Full-VRAM Dynamic `NVFP4` KV (No Slowdown at 488K):** `scripts/launch_polystrata.py` defaults to `--ctx 524288 --kv nvfp4 --kv-block-cache 0 --vram-pool --vram-reserve-mib 832`. Native unrotated `NVFP4-G16` cuts 512K KV by **47.1%** (~`2.6 GiB` full), eliminating the 5.3 GiB pinned-RAM mirror (dropping idle RSS by **`-5.95 GiB`**), avoiding PCIe cold-KV fetches, keeping fused `STRATA_QSA_V3` Tensor Core kernels active, and doubling 488K tail decode speed.
* **Bit-Exact Windows Async PLE Prefetch + Pure ASCII Relative Paths:** Launches `strata-poly.exe` with `cwd=ROOT` and **pure ASCII relative paths** (preventing Windows `CreateFileA` `error 3` fallback to `mmap` on non-ASCII paths), and enables Windows opt-in **`STRATA_QWEN4_PLE_AHEAD=1`** + **`STRATA_PLE_CACHE_ROWS=4194304`** (~400 MB hot-row cache), bit-exact verified under `STRATA_FREEZE_EXPERTS=1` (+8.4% speedup).
* **Lossless Full-248K MTP Draft Screening:** Normalizes the 12-07 `dealignai-mtp-Q4_K_M` header via lossless `squeeze_mtp_header()` and runs `--draft-screen --draft-cache-boost 4` (2-bit shortlist + exact rescoring over all 248K tokens without touching target `output.weight`), maintaining **`71.4%–82.9%`** MTP acceptance even at 488K context.
* **Native OpenAI + Anthropic APIs, Thinking Loop Guard, CPU Vision & Multi-GPU Guides:** Single port `http://127.0.0.1:8090` serves OpenAI (`/v1/chat/completions`, `/v1/responses`), native Anthropic (`/v1/messages` for Claude Code), Web Monitor UI, PolyStrata native thinking loop protection (`reasoning_loop_recovery: "wrap"`, `reasoning_close_retry`, `degenerate_loop_guard`, optional `--reasoning-budget` defaulting to `0` unlimited), Radix + RAM-only shared prefix cache under `--kv nvfp4` (skipping `--shared-prefix-dir` disk persistence by default to avoid PolyStrata's `POLYSES1` disk-reload corruption bug; opt-in via `--shared-prefix-disk`) + `10 GiB` NVMe async disk conversation cache, and on-demand CPU vision (`strata-vision.exe`). Includes dedicated tuning guides for **AMD RX 9000 (RDNA 4)** and **NVIDIA RTX 50 (Blackwell)**, plus a retained pure-Python `llama.cpp` fallback gateway (`scripts/cache_proxy.py`, `scripts/cache_manager.py`, `scripts/smart_launch.py`).

---

## External Large Downloads (Not Bundled in Git)

This repository contains **zero** model weights, binaries, caches, or local backups. Download external assets from their official sources (full mirrors, exact byte counts, and SHA256 checksums are in [docs/DOWNLOADS.md](docs/DOWNLOADS.md)):

| Asset | Destination | Size | Direct Link / Source |
| :--- | :--- | :---: | :--- |
| **PolyStrata Engine (`v0.2.20-poly.16-rc.3`)** | `bin/polystrata/` | Prebuilt CUDA 13 + `terminal/` | [GitHub Releases](https://github.com/simplexai-labs/PolyStrata/releases) / [v0.2.20-poly.16-rc.3](https://github.com/simplexai-labs/PolyStrata/releases/tag/v0.2.20-poly.16-rc.3) |
| **Main Model** (`dealignai-Qwen4-35B-A3B-Q4_K_M.gguf`) | `models/` | `34.88 GiB` | [Hugging Face](https://huggingface.co/dealignai/Qwen4-35B-A3B-UNCENSORED-GGUF/resolve/main/Qwen4-35B-A3B-Q4_K_M.gguf) \| [hf-mirror](https://hf-mirror.com/dealignai/Qwen4-35B-A3B-UNCENSORED-GGUF/resolve/main/Qwen4-35B-A3B-Q4_K_M.gguf) |
| **12-07 MTP Drafter** (`dealignai-mtp-Qwen4-35B-A3B-Q4_K_M.gguf`) | `models/` | `1.21 GiB` | [Hugging Face](https://huggingface.co/dealignai/Qwen4-35B-A3B-UNCENSORED-GGUF/resolve/main/mtp-Qwen4-35B-A3B-Q4_K_M.gguf) \| [hf-mirror](https://hf-mirror.com/dealignai/Qwen4-35B-A3B-UNCENSORED-GGUF/resolve/main/mtp-Qwen4-35B-A3B-Q4_K_M.gguf) |
| **Vision Projector** (`mmproj-Qwen4-35B-A3B-BF16.gguf`, optional) | `models/` | `0.84 GiB` | [Hugging Face](https://huggingface.co/dealignai/Qwen4-35B-A3B-UNCENSORED-GGUF/resolve/main/mmproj-Qwen4-35B-A3B-BF16.gguf) \| [hf-mirror](https://hf-mirror.com/dealignai/Qwen4-35B-A3B-UNCENSORED-GGUF/resolve/main/mmproj-Qwen4-35B-A3B-BF16.gguf) |
| **Optional Backup (`llama.cpp` / `FFmpeg`)** | `bin/llama.cpp/`<br>`bin/ffmpeg/` | Optional | [llama.cpp Releases](https://github.com/ggml-org/llama.cpp/releases) \| [FFmpeg Builds](https://www.gyan.dev/ffmpeg/builds/) |

---

## Required Packages & Quick Start

* **Base runtime & drivers**: Windows 10/11 x64, NVIDIA driver `>= 580` (CUDA `13.x`), **Python `3.11+`**
* **Python packages (`requirements.txt`)**: `requests`, `numpy`, `jinja2`, `regex`, `pyyaml`, `tqdm`, `pillow`, `psutil`
* **External binaries & weights**: `PolyStrata` prebuilt release + `dealignai Q4_K_M` + `12-07 MTP` (+ optional `mmproj-BF16`) from the table above

```powershell
# 1. Install Python packages required by PolyStrata server & resumable Xet-safe downloader
python -m pip install -r requirements.txt

# 2. Pre-flight hardware & file check
powershell -ExecutionPolicy Bypass -File .\scripts\check_system.ps1

# 3. Download dealignai Q4_K_M + 12-07 MTP + BF16 mmproj (auto SHA256 + lossless MTP dim squeeze)
python .\scripts\download_model.py --workers 16 --proxy system

# 4. Dry-run launch plan (no side effects)
python .\scripts\launch_polystrata.py --dry-run

# 5. Start (default 512K full-VRAM NVFP4 KV) & verify
.\一键启动服务.bat --no-pause
python .\scripts\smoke_test.py --no-think --max-tokens 256

# Optional: switch back to strict bit-exact 256K q8_0 KV at any time
# .\一键启动服务.bat --no-pause --ctx 262144 --kv q8_0 --kv-block-cache 4096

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

## Companion Open-Source Ecosystem

This repository provides the core 512K local inference stack. Pair it with the following companion projects for a turnkey, cloud-like local desktop workstation:

| Companion Project | Extra Packages Required | Combined Effect |
| :--- | :--- | :--- |
| **[Drwho9726/opencode-local-addons](https://github.com/Drwho9726/opencode-local-addons)** | OpenCode Desktop `v2.6+` (auto-wake proxy uses Python stdlib only; web search MCP requires Node.js `>= 18`) | • **Zero-window on-demand auto-wake**: keeps GPU VRAM free while idle; on your first OpenCode message, `127.0.0.1:18096` silently spawns `scripts/launch_polystrata.py` (`CREATE_NO_WINDOW`, auto-falling back `8090 -> 18090` if Windows Hyper-V reserves `8090`) and streams the reply seamlessly<br>• **Automatic VRAM reclamation**: 30-min idle auto-sleep + automatic shutdown when OpenCode closes<br>• **512K dual 64K/128K presets & telemetry**: always-on context ring + live `tok/s` speed bar + single-model isolated `qwen35b` skills<br>See [INTEGRATION_LOCAL_LLM.md](https://github.com/Drwho9726/opencode-local-addons/blob/main/docs/INTEGRATION_LOCAL_LLM.md). |
| **[Drwho9726/sensevoice-fast-asr](https://github.com/Drwho9726/sensevoice-fast-asr)** *(optional)* | `sherpa-onnx`, `numpy`, `sounddevice` + ~239 MB INT8 weights | Adds **0-VRAM CPU live gray-text voice dictation** inside OpenCode Desktop without taking any VRAM from Qwen4-35B. |

---

## License

First-party scripts, gateway code, tests, and documentation are released under the [MIT + NO CLAUDE License (MITNC-1.0)](LICENSE) (`LicenseRef-MITNC-1.0`). All external engines, runtimes, and model weights retain their upstream licenses; see [NOTICE.md](NOTICE.md).
