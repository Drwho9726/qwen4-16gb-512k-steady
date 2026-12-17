# 模型升级技术迁移指南（AI 编程助手专用 / Historical Gen 2 Spec）

> [!NOTE]
> **Historical Archive Notice (2026-12-17)**: This document records the historical **Gen 1 → Gen 2** (`llama.cpp b13171` + `synthetic0x SMX3_XL + V2-DenseOnly`) migration spec and is preserved for Gen 2 rollback reference only.
> **Active Gen 3 Production Stack**: The repository has moved to **`PolyStrata v0.2.20-poly.16-rc.3`** (`bin\polystrata\strata-poly.exe` + `scripts\launch_polystrata.py`) + **`dealignai/Qwen4-35B-A3B-UNCENSORED-GGUF` (`Q4_K_M` + 12-07 `mtp-Q4_K_M` + `mmproj-BF16`)**.
> AI assistants MUST follow **[AGENTS.md](../AGENTS.md)** (12 red lines), **[DOWNLOADS.md](DOWNLOADS.md)**, **[model-evolution-archive-zh.md](model-evolution-archive-zh.md)**, and **[hardware-tuning-report-zh.md](hardware-tuning-report-zh.md)** (Section 2) for all current Gen 3 work.

> **Target Audience (Historical Gen 2 Rollback)**: AI coding assistants upgrading or rolling back on the legacy `llama.cpp` + `smart_launch.py` stack.
> **Must-Read Constraint**: Always preserve all engineering red lines in `AGENTS.md` (notably: NEVER replace `-lm none` with `-lm mmap`, NEVER truncate reasoning, NEVER bind cores `-C 0x5555 --poll 100`, NEVER drop `--image-min-tokens < 1024`, NEVER set `-ctxcp 32`, NEVER save `.bat` as LF or UTF-8 with BOM, NEVER use `&&` in PowerShell 5.1).

---

## 1. Architecture Delta (`HC-IQ3_S` → `SMX3_XL + V2-DenseOnly + mtp-Q4_K_M`)

| Component | Legacy Baseline (`heabsy`) | Upgraded Target (`synthetic0x`) | Engineering Reason |
| :--- | :--- | :--- | :--- |
| **Main GGUF** | `Qwen4-35B-A3B-Uncensored-HC-IQ3_S.gguf` (`23,378,656,160` B / `21.77 GiB`) | `Qwen4-35B-A3B-Heretic-SMX3_XL.gguf` (`30,902,775,424` B / `28.78 GiB`) | Resolves ~28.4% residual refusal in strict/ZH/thinking tests (`heabsy` missed orthogonal ZH+thinking refusal vectors, `cos ≈ 0.118`). `SMX3_XL` keeps `attn/shexp/token_embd/output/ple_kv` at `Q8_0`, `hc_*/ssm_*/ple_conv1d` at `BF16`, outer experts `0,1,38,39` at `IQ4_XS`, inner experts at `Q3_K`/`IQ3`, and `PLE` at `Q5_0`. |
| **Refusal LoRA** | None | `Qwen4-35B-A3B-Heretic-V2-DenseOnly.gguf` (`1,365,504` B / `1.30 MiB`, scale `1.5`) | Rank-3 dense-trunk adapter (layers `8..33`, 256 routed experts untouched). Reduces held-out refusals across 10 languages & 4 reasoning efforts (`n=288`) from `43.8%` to **`0.0%` (`0/288`)**. Trade-off: `GPQA-Diamond (198)` shifts `74.2% -> 70.2%`, `HumanEval` `84.4% -> 87.5%`, `GSM8K` `93.8% -> 96.9%`, `MMLU-Pro` `64.3% -> 75.0%`. |
| **MTP Draft** | Embedded `blk.40` (`555.0 MiB`) | External `mtp-Qwen4-35B-A3B-Heretic-Q4_K_M.gguf` (`1,271,279,424` B / `1.18 GiB`) via `-md` | `SMX3_XL` has `882` tensors (`blk40MiB = 0.0`). External `mtp-Q4_K_M` costs `1,213.0 MiB` VRAM, but A/B test on RTX 4060 Ti 16GB proved `54.83–58.49 tok/s` with MTP vs `43.46 tok/s` with `--no-mtp` (**+34.6% speedup**). |
| **Vision Projector** | `mmproj-Qwen4-35B-A3B-Uncensored-F16.gguf` (`899,283,648` B) | Retained unchanged (or `mmproj-Qwen4-35B-A3B-Heretic-BF16.gguf`, `902,822,464` B) | Stock Qwen4 vision projector is bit-compatible across releases. |

### Measured `SMX3_XL.gguf` Tensor Breakdown (via GGUF header inspection)
* `total_bytes = 30,902,775,424` (`28.78 GiB`) | `tensors = 882`
* `per_layer_token_embd (PLE, Q5_0)`: **`13.11 GiB`**
* `CORE_TOTAL (excl. PLE)`: **`15.67 GiB`**
* `base (attn + DeltaNet + shared_exps + output)`: **`2,252.8 MiB`** (`BASE_NON_EXPERT_GPU_MIB = 2253.0`)
* `token_embd`: **`397.9 MiB`** (offloaded to CPU via `-ot token_embd\.weight=CPU`)
* `routed_experts` (40 layers): avg **`334.6 MiB/layer`** (`330.0 MiB` layers `0..37,39`; `356.0 MiB` layer `38`)

---

## 2. Critical Engineering Gotchas & Solutions

1. **PLE Lazy Loading (`-lm none -lzm auto`) — Fitting 13.11 GiB PLE in 32 GB RAM without `-lm mmap`**
   * Combine **`-lm none -lzm auto`** (`--lazy-mode auto`, supported by `llama.cpp b13171`). Active core tensors stay locked in host RAM without `mmap` bloat while cold `per_layer_token_embd` rows stream on demand from NVMe SSD (`llama-server` working set `11.7–13.5 GiB`).
2. **Windows Drive-Letter Colon Bug in `--lora-scaled`**
   * Passing an absolute Windows path with a drive letter colon (e.g. `<DRIVE>:\path\models\Qwen4-35B-A3B-Heretic-V2-DenseOnly.gguf:1.5`) causes `llama-server.exe` to split on the drive colon and abort with `lora-scaled format: FNAME:SCALE`.
   * **Solution**: Compute `lora_rel = os.path.relpath(LORA_V2, ROOT)` (no drive colon) and pass `cwd=str(ROOT)` to `subprocess.Popen(...)`.
3. **Hugging Face Xet Storage Download Pitfalls**
   * `synthetic0x/Qwen4-35B-A3B-Heretic-GGUF` uses HF Xet Storage. Use `requests.Session` Range chunks or `curl.exe -C - -L`, and ALWAYS verify SHA256 (exact links & hashes in [DOWNLOADS.md](DOWNLOADS.md)):
     * `Qwen4-35B-A3B-Heretic-SMX3_XL.gguf`: `034db47f320f5afbd2ed29c09d27f0bd7707fd9a5adf9ee2ca13f5fdfb6fdb9d`
     * `Qwen4-35B-A3B-Heretic-V2-DenseOnly.gguf`: `1a01640621256ccdf70ebb61504297cf82ec92dd902909888fb40f0efad7fa09`
     * `mtp-Qwen4-35B-A3B-Heretic-Q4_K_M.gguf`: `86d6f2235f273d3a3ed625bd2c42ba2269ea8e77ed6df2e175d180bf966e4d27`
4. **Do NOT Swap `mtp-Q4_K_M` for `DFlash2`**
   * 11-case controlled A/B testing proved `DFlash2` reads intermediate layers `[19, 23, 27, 31, 35]` modified by `Heretic + V2-DenseOnly` (layers `8..33`), slashing acceptance to `23%–40%` (vs `MTP-2` `61.4%–66.5%`), consuming `~810 MiB` real VRAM, and losing `-10% ~ -28%` throughput across `n=2/3/4/5`.

---

## 3. Gen 2 Rollback Launch & Verification Commands

Run in PowerShell 5.1 (use `;`, never `&&`):

```powershell
# Dry-run schedule check
python .\scripts\smart_launch.py --dry-run

# Launch Gen 2 single-channel 200K baseline
python .\scripts\smart_launch.py --ctx 204800 --parallel 1 --ncmoe 25 --cache-mib 1700

# Smoke test
python .\scripts\smoke_test.py --no-think --max-tokens 128
```
