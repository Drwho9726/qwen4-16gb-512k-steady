# qwen4-16gb-512k-steady

[![License: MITNC-1.0](https://img.shields.io/badge/License-MITNC--1.0-red.svg)](LICENSE)

Single-16GB consumer GPU deployment & tuning stack for **Qwen4-35B-A3B Swift Heretic `UD-Q4_K_XL`** (with `--model-preset dealignai` fallback) across a full **512K (`524,288`) context window** on Windows native CUDA 13 + 24GB safe / 32GB recommended RAM + NVMe SSD — **solving runaway overthinking** with Swift's concise reasoning efficiency (0 of 40 routed experts modified), **`92.8–96.9 tok/s`** tuned short-chat (`CUM_SCALE=0.70`, **+12.3%** over Gen 3.8), plus RTX 40-series (`sm_89`) compatibility and dedicated **AMD RX 9000 (RDNA 4)** / **NVIDIA RTX 50 (Blackwell)** tuning guides.

[中文文档 (README.md)](README.md) | [External Downloads & Checksums](docs/DOWNLOADS.md) | [Agent SOP (AGENTS.md)](AGENTS.md) | [AMD RX 9000 Guide](docs/amd-rx9000-tuning-guide-zh.md) | [NVIDIA RTX 50 Guide](docs/nvidia-rtx50-tuning-guide-zh.md) | [Scope & Privacy](docs/SCOPE.md) | [Third-Party Notices](NOTICE.md)

---

## Active Release Highlights (`v0.5.0` / Gen 3.10 · `Swift UD-Q4_K_XL` + Leviathan)

> **What's New (2026-12-23):** Default model switched to **`OS-Software/Swift-Qwen4-35B-A3B-Uncensored-Heretic-GGUF` (`UD-Q4_K_XL`, `33.75 GiB` dual shard, built-in `Q5_K` MTP)** — **fixes verbose overthinking loops** while preserving **0 of 40 routed experts**, keeping MMLU within `-0.25 pt` (`p = 0.126`), and reducing WebUI refusals (`207/208 → 3/208`).
> * Tuned defaults in `scripts/launch_polystrata.py`: in-place `q8_planes` repack (250 dense `Q8_0` tensors, `0 MiB` extra VRAM), `--snap-dtype bf16` (`Top-1 = 100.0%`), `--vram-reserve-mib 896` (`976 MiB` effective reserve), `STRATA_PLE_THREADS=8`, **`STRATA_POLY_MTP_CUM_SCALE=0.70`**, and **`--leviathan --stochastic-mtp --draw-temp 1.2`** (exact lossless rejection sampling for `temperature > 0`).
> * Measured on RTX 4060 Ti 16GB: cold load **`21.4–21.7 s`**, `5,642–5,643 / 10,496` experts in VRAM (`11.0 GiB`), Gen 3.9 `256 tok` **`92.8–96.9 tok/s` (`+12.3%`)**, Gen 3.10 Leviathan `512 tok` **`86.6–104.3 tok/s`** (`333/485 = 68.7%` draft accept at `104.3 tok/s`), `6.8K/7.6K` prompt gen **`75.3 / 70.1 tok/s`**.
> * One-flag backup: pass `--model-preset dealignai` to roll back to `dealignai Q4_K_M` + external 12-07 MTP (historical Gen 3.6 `0K–488K` ledger retained below).

## Sustained 512K Benchmark Highlights (Gen 3.6 `dealignai` Reference Baseline)

> **Reference consumer desktop:** Windows 11 Pro 64-bit, NVIDIA RTX 4060 Ti 16GB (Ada `sm_89`, `288 GB/s`, PCIe 4.0 x8), AMD Ryzen 7 9700X (8C/16T), 32 GB DDR5-6000, NVMe SSD, running official **`PolyStrata v0.2.20-poly.16`** with `dealignai/Qwen4-35B-A3B-UNCENSORED-GGUF` (`Q4_K_M` + 12-07 `mtp-Q4_K_M` + `mmproj-BF16`). Full evolution history, avoidance list, and `200K / 256K / 384K / 512K / 1M` A/B logs are in [docs/model-evolution-archive-zh.md](docs/model-evolution-archive-zh.md) and [docs/hardware-tuning-report-zh.md](docs/hardware-tuning-report-zh.md).

| Context Depth | Prefill | Decode / Sustained Follow-up | Host RSS & RAM Pressure | Verification |
| :---: | :---: | :---: | :---: | :---: |
| **0K Code** | — | **`99.4–118.8 tok/s`** (peak `120.3`) | **`9.77–10.27 GiB`** · `0` pressure | `6,373/10,496` (60.7%) experts in VRAM |
| **0K ZH Thinking** | — | **`129.2 tok/s`** | **`782–910 MiB`** free VRAM | `0/16` refusals & `0/16` lecturing |
| **128K** | **`2,017 pp/s`** | **`108.2 tok/s`** | `0` pressure | Fused `STRATA_QSA_V3` Tensor Core active |
| **256K** | **`1,994 pp/s`** | **`94.6 tok/s`** | `0` pressure | Zero block-cache fallback |
| **385K** | **`1,893 pp/s`** | **`94.9 tok/s`** | `0` pressure | `14/14` (100%) long-context checks |
| **488K (512K window)** | **`1,759 pp/s`** | **`97.6`** / follow-up **`85.5`** / 2K thinking bugfix **`75.8–78.8 tok/s`** | **`15.45 GiB`** (`8.98 GiB` RAM free · **`0`** pressure) | **`15 / 15` (100%)** strict needle + multi-hop + bugfix suite |

### Stage 0 (`poly.16-rc.3`) → Stage 3 (`poly.16` GA) Measured Gains

> **Takeaway:** On a bandwidth-bound 288 GB/s RTX 4060 Ti 16GB, **Gen 3.6 (`v0.4.0` / `PolyStrata v0.2.20-poly.16`)** closes all 5 daily UX bottlenecks losslessly: **1080p vision (`8.1×` e2e / `45.6×` encode), 51.7K restart prefix reload (`~29×`), 2 GiB parked-RAM capacity (`1.83×`), engine cold start (`-20% to -27%`), and thinking/memory stability**.

| Metric | Before (Stage 0 / `rc.3`) | After (Gen 3.6 / `poly.16`) | Gain |
| :--- | :---: | :---: | :--- |
| **1080p Vision (encode only)** | `21.7 - 22.3 s` (CPU) | **`0.48 s`** (GPU) | **`45.6×`** faster (`-97.8%`) |
| **1080p Vision (warm e2e, 2nd+ image)** | `23.88 s` | **`2.95 s`** (cached `0.22 s`) | **`8.1×`** faster (`-87.6%`) |
| **1080p Vision (1st cold image)** | `26.00 s` | **`19.31 - 19.79 s`** | **`24% - 26%`** faster |
| **Restart Reload (51.7K shared prefix)** | Corrupted / recompute `22.8 s` | **`0.78 s`** (clean) | **`~29×`** faster TTFT |
| **2 GiB Parked Cache (16K convs)** | `557.7 MiB / conv` | **`305.1 MiB / conv`** | **`-45.3%`** (`1.83×` more convs) |
| **Engine Cold Start Load** | `27.0 s` | **`19.6 - 21.6 s`** | **`20% - 27%`** faster |
| **Idle Engine RSS** | `11.51 GiB` | **`10.37 - 10.48 GiB`** | **`~1.0 - 1.1 GiB`** less RAM |
| **Free VRAM (idle, no image)** | `605 MiB` | **`623 - 836 MiB`** | **`+18 to +231 MiB`** headroom |
| **Short Code Decode (256 tok)** | `122.3 tok/s` | **`124.4 - 133.7 tok/s`** | **`+1.7% to +9.3%`** |
| **ZH Explanation Decode (256 tok)** | `94.0 tok/s` | **`93.8 - 95.8 tok/s`** | Flat (`-0.2% to +1.9%`) |
| **`high` Math Thinking Decode** | `118.9 tok/s` | **`126.0 - 133.2 tok/s`** | **`+6.0% to +12.0%`** |
| **17K / 54K Prefill** | `2,048 tok/s` (17K) | `1,997-2,006` (17K) / **`2,161`** (54K) | Flat (54K decode **`140.8 tok/s`**) |
| **Stability & Loop Guard** | False RAM warnings / `rc.3` | **`#800 + #759 + #811 + wrap`** | Zero false alarms, no runaway loops |
| **Quality / OCR / Refusals** | Baseline 100% | **`5/5` · exact OCR** | 0% degradation, lossless |

*Note: Within the 120s idle window after an image request, elastic GPU vision lowers text-only decode slightly (`-4.3% to -4.8%`), then unloads automatically and returns 100% of borrowed VRAM to the LLM.*

### Full-Cycle Evolution (`llama.cpp` 3-bit → `PolyStrata rc.3` → `poly.16` 512K)

| Metric | Gen 2 (`llama.cpp` + 3-bit) | Gen 3.0 (`PolyStrata rc.3` · 200K) | Gen 3.6 (`poly.16` · 512K) | Total Gain |
| :--- | :---: | :---: | :---: | :--- |
| **Model Quantization** | 3-bit `SMX3_XL` | `Q4_K_M` (full Q4) | **`Q4_K_M`** (full Q4) | Full precision tier up |
| **Context Window** | `200K` | `200K` | **`512K`** (full-VRAM `NVFP4`) | **`2.56×`** capacity |
| **Python Code Generation** | `62.0 - 66.9 tok/s` | `89.6 - 98.9 tok/s` | **`111.5 - 133.7 tok/s`** | **`~2.0×`** faster |
| **1080p Vision (warm GPU)** | `~2.5 s` (layer-split cost) | `~22 - 24 s` (CPU) | **`2.95 s`** (0 VRAM idle) | Both fast & 0 idle cost |
| **488K Loaded Follow-up** | Not supported | Not supported | **`76.5 - 97.6 tok/s`** | Smooth at ~500K |
| **ZH Sensitive Refusals** | `0/14` (some truncated) | `0/16` (all complete) | **`0/16` hard · `0/16` preach** | Consistently 0 refusals |

### Key Engineering Pillars
* **Full-VRAM Dynamic `NVFP4` KV (No Slowdown at 488K):** `scripts/launch_polystrata.py` defaults to `--ctx 524288 --kv nvfp4 --kv-block-cache 0 --vram-pool --vram-reserve-mib 832`. Native unrotated `NVFP4-G16` cuts 512K KV by **47.1%** (~`2.6 GiB` full), eliminating the 5.3 GiB pinned-RAM mirror (dropping idle RSS by **`-5.95 GiB`**), avoiding PCIe cold-KV fetches, keeping fused `STRATA_QSA_V3` Tensor Core kernels active, and doubling 488K tail decode speed.
* **Bit-Exact Windows Async PLE Prefetch + Pure ASCII Relative Paths:** Launches `strata-poly.exe` with `cwd=ROOT` and **pure ASCII relative paths** (preventing Windows `CreateFileA` `error 3` fallback to `mmap` on non-ASCII paths), and enables Windows opt-in **`STRATA_QWEN4_PLE_AHEAD=1`** + **`STRATA_PLE_CACHE_ROWS=4194304`** (~400 MB hot-row cache), bit-exact verified under `STRATA_FREEZE_EXPERTS=1` (+8.4% speedup).
* **Lossless Full-248K MTP Draft Screening:** Normalizes the 12-07 `dealignai-mtp-Q4_K_M` header via lossless `squeeze_mtp_header()` and runs `--draft-screen --draft-cache-boost 4` (2-bit shortlist + exact rescoring over all 248K tokens without touching target `output.weight`), maintaining **`71.4%–82.9%`** MTP acceptance even at 488K context.
* **Native OpenAI + Anthropic APIs, Thinking Loop Guard, Elastic GPU 1080p Vision & Multi-GPU Guides:** Single port `http://127.0.0.1:8090` serves OpenAI (`/v1/chat/completions`, `/v1/responses`), native Anthropic (`/v1/messages`), Web Monitor UI, PolyStrata native thinking loop protection (`reasoning_loop_recovery: "wrap"`, `reasoning_close_retry`, `degenerate_loop_guard`, optional `--reasoning-budget` defaulting to `0` unlimited), Radix + `--park-checkpoints 2` (**`~45.3%`** smaller parked RAM) + persistent `POLYSES1` `--shared-prefix-dir` (fixed in official `poly.16`; opt out via `--no-shared-prefix-disk`) + `10 GiB` NVMe async disk conversation cache, and default **elastic on-demand GPU 1080p vision** (`--vision elastic-gpu`: **0 VRAM on text-only**, borrows `1,472 MiB` on demand, **`2.95s` warm OCR / `8.1×` faster**, auto-reclaims after `120s` idle). Includes dedicated tuning guides for **AMD RX 9000 (RDNA 4)** and **NVIDIA RTX 50 (Blackwell)**, plus a retained pure-Python `llama.cpp` fallback gateway (`scripts/cache_proxy.py`, `scripts/cache_manager.py`, `scripts/smart_launch.py`).

---

## External Large Downloads (Not Bundled in Git)

This repository contains **zero** model weights, binaries, caches, or local backups. Download external assets from their official sources (full mirrors, exact byte counts, and SHA256 checksums are in [docs/DOWNLOADS.md](docs/DOWNLOADS.md)):

| Asset | Destination | Size | Direct Link / Source |
| :--- | :--- | :---: | :--- |
| **PolyStrata Engine (`v0.2.20-poly.16` GA)** | `bin/polystrata/` | Prebuilt CUDA 13 + `terminal/` | [GitHub Releases](https://github.com/simplexai-labs/PolyStrata/releases) / [v0.2.20-poly.16](https://github.com/simplexai-labs/PolyStrata/releases/tag/v0.2.20-poly.16) |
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
