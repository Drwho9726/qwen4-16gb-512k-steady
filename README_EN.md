# qwen4-local-swarm-gateway

A zero-dependency Python adaptive launcher, 10 GiB heat + time-decay disk KV/response cache, and multi-slot Swarm agent gateway for running **Qwen4-35B-A3B** (200K unified context, full reasoning, multimodal vision/video) via `llama.cpp` on a single consumer **16GB NVIDIA GPU + 32GB RAM** Windows host.

[中文文档 (README.md)](README.md) | [Agent SOP (AGENTS.md)](AGENTS.md) | [Scope & Privacy](docs/SCOPE.md) | [Third-Party Notices](NOTICE.md)

---

## Key Capabilities

> **Benchmark attribution:** Throughput, VRAM, and concurrency figures below were measured on a reference desktop (Windows 11 Pro 64-bit, NVIDIA RTX 4060 Ti 16GB Ada `sm_89` PCIe 4.0 x8, AMD Ryzen 7 9700X 8C16T, 32 GB DDR5-6000, NVMe SSD) using `llama.cpp b13171` CUDA and `Qwen4-35B-A3B-Uncensored-HC-IQ3_S.gguf` + `mmproj-F16.gguf`. Full tables and falsified configurations are archived in [docs/hardware-tuning-report-zh.md](docs/hardware-tuning-report-zh.md).

* **Full-reasoning 35B MoE on 16GB VRAM:** Targets `HC-IQ3_S` (`21.77 GiB`, `KL 0.0434`) with embedded `blk.40` MTP-2 speculative decoding and unrestricted reasoning (`preserve_reasoning` intact, no `--reasoning-budget` truncation).
* **200K Unified Context + 3-Slot Swarm Concurrency:** Uses `-c 204800 -np 3 -kvu -cb` so a single agent can access the full `204,800`-token context while concurrent subagents share the pool via continuous batching (`63–70 tok/s` single-stream, up to `113.0 tok/s` 3-slot aggregate, `78–83 tok/s` in 32K speed preset on the reference host).
* **Swarm Burst Protection (`scripts/cache_proxy.py`):**
  * `SwarmHTTPServer` with TCP listen backlog `256` and `TCP_NODELAY`;
  * Hard GPU concurrency cap (`SlotPool`) + bounded fair FIFO queue (`max_queue=64`) + throttled 4s SSE keep-alive heartbeats + standard OpenAI `HTTP 429` (`Retry-After: 5`) backpressure;
  * Single-flight coalescing (`HIT-RESPONSE-COALESCED`) for simultaneous deterministic requests (`temperature <= 0.05`).
* **Two-Tier Local Context Caching (`scripts/cache_manager.py` + `cache_proxy.py`):**
  * On-demand RAM prompt cache (`-cram 2048` with slim DeltaNet checkpoints `-ctxcp 6 -cms 2048`, shrinking 6-turn snapshots `2.65×` from `1,420 MiB` to `535 MiB`);
  * `10 GiB` NVMe LRFU disk cache (168h idle TTL, 30d max age, 24h exponential heat half-life);
  * Four zero-VRAM hit-rate enhancers: 16-turn `assistant`-boundary backtracking, persisted leanest shared-root `prefix_aliases`, `4K/1.5K` fuzzy prefix bucketing for engine-native LCP, and deterministic MCP/OpenAI `tools` sorting, plus linear grandparent snapshot reclamation (`99.3%–99.6%` shared-prefix prefill skip).
* **Lossless Vision & Adaptive Video Pipeline:** Dynamic `mmproj-F16` placement (`--mmproj-mode auto`: CPU at 200K to avoid displacing 3 LLM layers, GPU at 32K), `--image-min-tokens 1024 --image-max-tokens 4096`, and optional `FFmpeg` overflow compaction (`2.0 fps`, ≤96 frames pass-through, `1280px/CRF20` guard for long videos).
* **Multi-Protocol Agent API (`http://127.0.0.1:8090`):** OpenAI `/v1/chat/completions`, `/v1/responses`, Anthropic `/v1/messages` + `/v1/messages/count_tokens`, enriched `/v1/models`, `/agent/config`, and `/cache/stats` HTML/JSON dashboard.

---

## Quick Start

### 1. External Dependencies (Not Bundled)

This repository contains **only** first-party scripts, launchers, docs, and tests—no model weights, CUDA DLLs, FFmpeg binaries, or local caches.

1. Run pre-flight check (Windows PowerShell):
   ```powershell
   powershell -ExecutionPolicy Bypass -File .\scripts\check_system.ps1
   ```
2. Extract Windows x64 CUDA `llama.cpp` + matching `cudart` releases into `bin\llama.cpp\` (so `bin\llama.cpp\llama-server.exe` exists).
3. Download the GGUF model and vision projector (uses system proxy by default; add `--proxy none --mirror` for direct mirror):
   ```powershell
   python .\scripts\download_model.py --workers 24 --with-mmproj
   ```
4. *(Optional)* Place `ffmpeg.exe` and `ffprobe.exe` into `bin\ffmpeg\` for video input.

See [docs/dependency-replacement-guide-zh.md](docs/dependency-replacement-guide-zh.md) for license boundaries, building `llama.cpp` from source, and adapting other GGUF models.

### 2. Launch, Verify, and Stop

```powershell
# Dry-run VRAM schedule check (no side effects)
python .\scripts\smart_launch.py --dry-run

# Start gateway (:8090) + backend (:8091)
.\一键启动服务.bat --no-pause

# Smoke test
python .\scripts\smoke_test.py --no-think --max-tokens 128

# Minimal stdlib client example
python .\examples\quickstart_client.py

# Safe shutdown (stops only this project's processes)
.\一键关闭服务.bat --no-pause
```

* Web UI: `http://127.0.0.1:8090`
* Cache & Swarm Dashboard: `http://127.0.0.1:8090/cache/stats`
* OpenAI Base URL: `http://127.0.0.1:8090/v1` (Model: `Qwen4-35B-A3B-Uncensored`, API Key: `sk-local`)
* Anthropic Base URL: `http://127.0.0.1:8090`

### 3. Run Unit & Mock Gateway Tests (No GPU / No Network Needed)

```bash
python -m pip install -r requirements-dev.txt
ruff check .
python -m pytest -q
```

---

## Limitations

* The adaptive hardware launcher (`smart_launch.py`) and one-click `.bat` wrappers target **Windows + NVIDIA CUDA** (`nvidia-smi` + `GlobalMemoryStatusEx`). The core cache manager (`cache_manager.py`) and HTTP Swarm gateway (`cache_proxy.py`) are pure cross-platform Python and can sit in front of any `llama-server` instance on Linux/macOS.
* Default parameters (`200K` context, `3` parallel slots, `HC-IQ3_S`) assume ≥16GB VRAM and ≥32GB system RAM. For 12GB GPUs, pass `--ctx 131072 --parallel 2` or `--ctx 65536 --parallel 1`; for non-8-core CPUs, pass `--threads <physical_cores>`.
* All external binaries and model weights are excluded from this repository and remain subject to their upstream licenses.

---

## Author & License

Copyright (c) 2026 [Drwho9726](https://github.com/Drwho9726). First-party source code and documentation are released under the [MIT License](LICENSE). Third-party external components retain their respective licenses; see [NOTICE.md](NOTICE.md).
