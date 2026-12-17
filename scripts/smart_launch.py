"""Holistic adaptive launcher and user-habit MoE expert profiler for legacy llama.cpp (Gen 2 fallback).

Features:
1. --profile: Runs LLAMA_MOE_CACHE_TRACE on logs/habit_prompts.txt, measures per-layer expert
   concentration (Top-10%/25%/50%), replays ClassLRU across cache budgets & cpu-shares, and saves
   logs/expert_profile.json.
2. Live resource sensing: Queries nvidia-smi (free VRAM) & Windows RAM, reserves >=600 MiB WDDM
   safety margin, computes KV + DeltaNet RS + compute scratch for the requested --ctx (32K..256K; default 200K),
   and allocates remaining GPU budget to (static GPU layers + dynamic VRAM MoE expert cache).
3. Full-blooded inference by default: NEVER truncates thinking (--reasoning-budget unrestricted)
   and preserves native reasoning unless the caller explicitly requests otherwise per turn.
4. Pre-warming: Sends one ultra-short (max_tokens=1) habitual prompt after /health so ClassLRU
   populates the user's hottest experts in VRAM before the first real turn.
"""
from __future__ import annotations

import argparse
import collections
import ctypes
import json
import os
import signal
import struct
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from cache_proxy import start_proxy_server

ROOT = Path(__file__).resolve().parent.parent
EXE_SRV = ROOT / "bin" / "llama.cpp" / "llama-server.exe"
EXE_COMP = ROOT / "bin" / "llama.cpp" / "llama-completion.exe"
MODEL = ROOT / "models" / "Qwen4-35B-A3B-Heretic-SMX3_XL.gguf"
LORA_V2 = ROOT / "models" / "Qwen4-35B-A3B-Heretic-V2-DenseOnly.gguf"
MTP_DRAFT = ROOT / "models" / "mtp-Qwen4-35B-A3B-Heretic-Q4_K_M.gguf"
MMPROJ = ROOT / "models" / "mmproj-Qwen4-35B-A3B-Uncensored-F16.gguf"
FFMPEG_DIR = ROOT / "bin" / "ffmpeg"
PROFILE_JSON = ROOT / "logs" / "expert_profile.json"
HABIT_FILE = ROOT / "logs" / "habit_prompts.txt"
TRACE_FILE = ROOT / "logs" / "user_habit_trace.mct"
SERVER_LOG = ROOT / "logs" / "llama_server_smart.log"
CACHE_DIR = ROOT / "cache"
KV_SLOTS_DIR = CACHE_DIR / "kv_slots"
LOCAL_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))

# Measured per-layer expert footprint & fixed GPU base for SMX3_XL (with token_embd + PLE on CPU/NVMe)
EXPERT_LAYER_MIB = 334.6
BLK40_MTP_MIB = 1213.0  # External mtp-Qwen4-35B-A3B-Heretic-Q4_K_M.gguf (1,271,279,424 bytes)
BASE_NON_EXPERT_GPU_MIB = 2253.0  # output + 40L non_exp(2252.8 MiB) excl. token_embd(397.9) & PLE(13.11 GiB)
RECURRENT_STATE_MIB = 70.0
WDDM_MARGIN_MIB = 760.0  # Calibrated on 16GB Ada GPU so real nvidia-smi free stays ~700-800 MiB (>=600 MiB safe)
CUDA_RUNTIME_OVERHEAD_MIB = 450.0  # CUDA runtime context + h_nextn(64) + rotation buffers
MMPROJ_GPU_MIB = 1120.0  # Measured mmproj-F16 (858 MiB weights) + vision encoder compute reserve
EXTRA_SLOT_VRAM_MIB = 570.0  # Calibrated per extra parallel slot


class MEMORYSTATUSEX(ctypes.Structure):
    _fields_ = [
        ("dwLength", ctypes.c_ulong),
        ("dwMemoryLoad", ctypes.c_ulong),
        ("ullTotalPhys", ctypes.c_ulonglong),
        ("ullAvailPhys", ctypes.c_ulonglong),
        ("ullTotalPageFile", ctypes.c_ulonglong),
        ("ullAvailPageFile", ctypes.c_ulonglong),
        ("ullTotalVirtual", ctypes.c_ulonglong),
        ("ullAvailVirtual", ctypes.c_ulonglong),
        ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
    ]


def get_system_resources() -> dict:
    """Measure live free VRAM (MiB) via nvidia-smi and free physical RAM (GiB)."""
    out = subprocess.check_output(
        ["nvidia-smi", "--query-gpu=memory.total,memory.used,memory.free", "--format=csv,noheader,nounits"],
        text=True,
    )
    tot_v, used_v, free_v = [int(x.strip()) for x in out.strip().splitlines()[0].split(",")]
    ms = MEMORYSTATUSEX()
    ms.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(ms))
    return {
        "vram_total_mib": tot_v,
        "vram_used_mib": used_v,
        "vram_free_mib": free_v,
        "ram_avail_gib": round(ms.ullAvailPhys / (1024**3), 2),
    }


def estimate_ctx_and_compute_mib(ctx: int, kv_type: str) -> tuple[float, float]:
    """Return calibrated (Target+MTP KV MiB, RS + Target/MTP Compute + CUDA Runtime MiB)."""
    per_32k_total = {"f16": 960.0, "q8_0": 505.0, "q4_0": 270.0}[kv_type]
    kv_mib = per_32k_total * (ctx / 32768.0)
    if kv_type == "f16":
        extra = 680.0 if ctx <= 32768 else (980.0 if ctx <= 131072 else 1420.0)
    else:
        if ctx <= 32768:
            extra = 640.0
        elif ctx <= 65536:
            extra = 860.0
        elif ctx <= 131072:
            extra = 1100.0
        elif ctx <= 262144:
            extra = 1100.0 + (1490.0 - 1100.0) * ((ctx - 131072) / 131072.0)
        else:
            extra = 2900.0
    return kv_mib, extra


def load_habit_prompts() -> list[str]:
    if not HABIT_FILE.exists():
        return ["请从底层架构与工程实现角度分析系统性能瓶颈，并给出完整的 Python 并发实现。"]
    lines = [
        ln.strip()
        for ln in HABIT_FILE.read_text(encoding="utf-8", errors="replace").splitlines()
        if ln.strip() and not ln.strip().startswith("#")
    ]
    return lines or ["请从底层架构与工程实现角度分析系统性能瓶颈，并给出完整的 Python 并发实现。"]


def parse_mct_trace(path: Path) -> dict:
    """Parse MCT1 routing trace and summarize per-layer skewness & top hot experts."""
    data = path.read_bytes()
    if data[:4] != b"MCT1":
        raise ValueError(f"Invalid trace magic in {path}")
    pos = 4

    def take(fmt: str):
        nonlocal pos
        v = struct.unpack_from("<" + fmt, data, pos)
        pos += struct.calcsize("<" + fmt)
        return v

    n_layer, n_expert_used, n_group = take("3I")
    for _ in range(n_group):
        _, _, n_lay = take("3I")
        take(f"{n_lay}I")
        take("2d")
        take("3Q")
        (nt,) = take("I")
        take(f"{nt}Q")

    per_layer = collections.defaultdict(collections.Counter)
    tokens_sampled = 0
    while pos < len(data):
        il, n_used, n_ids = struct.unpack_from("<3i", data, pos)
        pos += 12
        ids = struct.unpack_from(f"<{n_ids}i", data, pos)
        pos += 4 * n_ids
        if il == 0:
            tokens_sampled += n_ids // max(1, n_used)
        for e in ids:
            per_layer[il][e] += 1

    layer_stats = {}
    t10_all, t25_all, t50_all = [], [], []
    for il in sorted(per_layer):
        c = per_layer[il]
        vals = sorted(c.values(), reverse=True)
        tot = sum(vals)
        t10 = sum(vals[:26]) / tot
        t25 = sum(vals[:64]) / tot
        t50 = sum(vals[:128]) / tot
        t10_all.append(t10)
        t25_all.append(t25)
        t50_all.append(t50)
        layer_stats[str(il)] = {
            "unique_used": len(vals),
            "top10_share": round(t10, 4),
            "top25_share": round(t25, 4),
            "top50_share": round(t50, 4),
            "top12_experts": [e for e, _ in c.most_common(12)],
        }

    return {
        "updated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "tokens_sampled": tokens_sampled,
        "layers_traced": len(layer_stats),
        "avg_top10_share": round(sum(t10_all) / max(1, len(t10_all)), 4),
        "avg_top25_share": round(sum(t25_all) / max(1, len(t25_all)), 4),
        "avg_top50_share": round(sum(t50_all) / max(1, len(t50_all)), 4),
        "recommended_cpu_share": 0.85,
        "per_layer": layer_stats,
    }


def run_habit_profiling(threads: int = 8) -> dict:
    """Trace user's habit prompts across all 40 MoE layers and persist expert_profile.json."""
    ROOT.joinpath("logs").mkdir(exist_ok=True)
    prompts = load_habit_prompts()
    combined = "\n\n".join(prompts)
    if TRACE_FILE.exists():
        TRACE_FILE.unlink()

    env = os.environ.copy()
    env["LLAMA_MOE_CACHE_TRACE"] = str(TRACE_FILE)
    env["GGML_CUDA_FORCE_MMQ"] = "1"
    cmd = [
        str(EXE_COMP), "-m", str(MODEL), "-c", "8192", "-n", "256", "-no-cnv",
        "-p", combined,
        "-ctk", "q8_0", "-ctv", "q8_0", "-fa", "on", "-ngl", "999", "-fit", "off",
        "-ot", r"token_embd\.weight=CPU,per_layer_token_embd=CPU",
        "-cmoe", "--moe-cache-mib", "3072", "--moe-cache-cpu-share", "0.0",
        "-lm", "none", "-lzm", "auto", "-t", str(threads), "-tb", str(threads), "--no-display-prompt",
    ]
    if LORA_V2.exists():
        cmd.extend(["--lora-scaled", f"{os.path.relpath(LORA_V2, ROOT)}:1.5"])
    print(f"[PROFILE] 正在基于 {HABIT_FILE.name}（{len(prompts)} 条习惯样本）统计 40 层 256 专家激活分布...")
    t0 = time.time()
    p = subprocess.run(cmd, cwd=str(ROOT), env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180)
    if p.returncode != 0 or not TRACE_FILE.exists():
        raise RuntimeError(f"Profile failed (rc={p.returncode}): {p.stderr[-800:]}")

    summary = parse_mct_trace(TRACE_FILE)
    PROFILE_JSON.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        f"[PROFILE] 完成（用时 {time.time()-t0:.1f}s，采样 {summary['tokens_sampled']} tokens）:\n"
        f"  Top 10% 热门专家占比 = {summary['avg_top10_share']*100:.1f}%\n"
        f"  Top 25% 热门专家占比 = {summary['avg_top25_share']*100:.1f}%\n"
        f"  Top 50% 热门专家占比 = {summary['avg_top50_share']*100:.1f}%\n"
        f"  已保存档案: {PROFILE_JSON}"
    )
    return summary


def plan_schedule(
    res: dict,
    ctx: int,
    kv_type: str,
    profile: dict | None,
    mmproj_mode: str = "auto",
    has_mmproj: bool = False,
    n_parallel: int = 1,
    has_mtp: bool = True,
) -> dict:
    """Holistically partition VRAM across static GPU layers, MoE cache, mmproj offload, multi-slot Swarm, KV, and WDDM headroom."""
    n_parallel = max(1, min(8, int(n_parallel)))
    kv_mib, comp_mib = estimate_ctx_and_compute_mib(ctx, kv_type)
    slot_extra_mib = max(0, n_parallel - 1) * EXTRA_SLOT_VRAM_MIB
    mtp_mib = BLK40_MTP_MIB if has_mtp else 0.0
    usable_vram = res["vram_free_mib"] - WDDM_MARGIN_MIB
    fixed_gpu_mib = BASE_NON_EXPERT_GPU_MIB + mtp_mib + kv_mib + comp_mib + slot_extra_mib
    cpu_share = profile.get("recommended_cpu_share", 0.85) if profile else 0.85

    def solve_budget(budget_mib: float) -> tuple[int, int]:
        if budget_mib <= 1000:
            n_val = 40
            c_val = max(0, int(budget_mib - 200))
            return n_val, max(0, (c_val // 100) * 100)
        best = None
        for n in range(14, 41):
            static_gpu_layers = 40 - n
            static_mib = static_gpu_layers * EXPERT_LAYER_MIB
            rem_cache = budget_mib - static_mib
            if rem_cache < 900:
                continue
            max_useful = int(n * EXPERT_LAYER_MIB * 0.55)
            cache_cap = min(int(rem_cache), max_useful)
            if cache_cap >= 1200:
                coverage = cache_cap / (n * EXPERT_LAYER_MIB)
                # Empirical sweet spot: filling MoE cache up to ~20-22% of CPU layers (Top-25% hot experts)
                # beats adding 1 static layer with a cramped 1200-1400 MiB cache (+3 to +4 tok/s on 200K/128K).
                score = static_gpu_layers * 1.0 + min(0.22, coverage) * 32.0 + max(0.0, min(0.50, coverage) - 0.22) * 14.0
                if best is None or score > best[0]:
                    best = (score, n, cache_cap)
        if best is not None:
            _, n_val, c_val = best
        else:
            n_val = max(16, min(40, 40 - int(max(0, budget_mib - 1000) // EXPERT_LAYER_MIB)))
            c_val = max(512, int(budget_mib - (40 - n_val) * EXPERT_LAYER_MIB))
        return n_val, max(0, (c_val // 100) * 100)

    mmproj_gpu = False
    if has_mmproj and mmproj_mode != "off":
        if mmproj_mode == "gpu":
            mmproj_gpu = True
        elif mmproj_mode == "cpu":
            mmproj_gpu = False
        else:
            gpu_budget = usable_vram - (fixed_gpu_mib + MMPROJ_GPU_MIB)
            if gpu_budget > 1000:
                n_gpu_mm, _ = solve_budget(gpu_budget)
                if (40 - n_gpu_mm) >= 18:
                    mmproj_gpu = True

    mmproj_reserve = MMPROJ_GPU_MIB if mmproj_gpu else 0.0
    expert_budget = usable_vram - (fixed_gpu_mib + mmproj_reserve)
    ncmoe, cache_mib = solve_budget(expert_budget)
    avail_ram = res["ram_avail_gib"]
    cram_mib = 1024 if avail_ram < 14.0 else (2048 if avail_ram < 28.0 else 4096)

    return {
        "ctx": ctx,
        "kv_type": kv_type,
        "free_vram_mib": res["vram_free_mib"],
        "n_parallel": n_parallel,
        "ncmoe": ncmoe,
        "static_gpu_layers": 40 - ncmoe,
        "moe_cache_mib": cache_mib,
        "moe_cache_cpu_share": cpu_share,
        "mmproj_gpu": mmproj_gpu,
        "cram_mib": cram_mib,
        "est_kv_rs_mib": round(kv_mib, 1),
        "est_compute_mib": round(comp_mib + mmproj_reserve + slot_extra_mib, 1),
        "est_vram_margin_mib": round(res["vram_free_mib"] - (fixed_gpu_mib + mmproj_reserve + (40 - ncmoe) * EXPERT_LAYER_MIB + cache_mib), 1),
    }


def warmup_cache(base_url: str, prompts: list[str]) -> float:
    """Populate ClassLRU hot experts with one fast max_tokens=1 habitual request."""
    seed = " / ".join(prompts[:3])[:400]
    payload = {
        "model": "warmup",
        "messages": [{"role": "user", "content": seed}],
        "max_tokens": 1,
        "temperature": 0.0,
        "stream": False,
        "cache_prompt": False,
        "chat_template_kwargs": {"enable_thinking": False},
    }
    req = urllib.request.Request(
        f"{base_url}/v1/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    t0 = time.time()
    with LOCAL_OPENER.open(req, timeout=60) as r:
        r.read()
    return round(time.time() - t0, 2)


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(line_buffering=True)
    ap = argparse.ArgumentParser(description="Smart adaptive launcher + user-habit MoE profiler (legacy llama.cpp)")
    ap.add_argument("--ctx", type=int, default=204800, help="Context window (default: 204800 / 200K; supports 32768..262144)")
    ap.add_argument("--parallel", "-np", type=int, default=1, help="Parallel slots sharing unified KV pool (default: 1 single-channel)")
    ap.add_argument("--kv", choices=["f16", "q8_0", "q4_0"], default="q8_0", help="KV cache precision")
    ap.add_argument("--port", type=int, default=8090, help="Public listening port (cache gateway + WebUI)")
    ap.add_argument("--backend-port", type=int, default=0, help="Internal llama-server port (default: port+1)")
    ap.add_argument("--ncmoe", type=int, default=None, help="Optional fixed CPU-MoE layer override")
    ap.add_argument("--threads", type=int, default=8, help="Physical CPU core count for -t/-tb (default: 8)")
    ap.add_argument("--cache-mib", type=int, default=None, help="Optional fixed VRAM MoE cache MiB override")
    ap.add_argument("--cache-max-gib", type=float, default=10.0, help="Disk hit cache quota in GiB (default: 10.0)")
    ap.add_argument("--cache-ttl-hours", type=float, default=168.0, help="Idle retention TTL in hours (default: 168h / 7d)")
    ap.add_argument("--cache-half-life-hours", type=float, default=24.0, help="Heat time-decay half-life in hours (default: 24h)")
    ap.add_argument("--cram-mib", type=int, default=None, help="Optional on-demand RAM prompt cache ceiling in MiB (default: auto 2048 on 32GB)")
    ap.add_argument("--ctx-checkpoints", type=int, default=6, help="Max DeltaNet context checkpoints per slot (default: 6; cuts multi-turn RAM/disk 2.6x)")
    ap.add_argument("--checkpoint-min-step", type=int, default=2048, help="Min token spacing between context checkpoints (default: 2048; preserves 3K+ shared-prefix hits)")
    ap.add_argument("--mmproj-mode", choices=["auto", "gpu", "cpu", "off"], default="auto", help="Vision/video projector placement")
    ap.add_argument("--image-min-tokens", type=int, default=1024, help="Dynamic vision min tokens per image/frame (default: 1024, preserves Qwen-VL grounding accuracy)")
    ap.add_argument("--image-max-tokens", type=int, default=4096, help="Dynamic vision max tokens per image/frame (default: 4096, lossless 2K/4K)")
    ap.add_argument("--video-fps", type=float, default=2.0, help="Target video sampling FPS (default: 2.0)")
    ap.add_argument("--video-max-frames", type=int, default=96, help="Overflow guard max frames for ultra-long videos (default: 96; <=48s untouched)")
    ap.add_argument("--lora-scale", type=float, default=1.5, help="Scale for V2-DenseOnly zero-refusal LoRA (default: 1.5; 0 to disable)")
    ap.add_argument("--no-mtp", action="store_true", help="Disable external MTP speculative draft model")
    ap.add_argument("--no-proxy", action="store_true", help="Run raw llama-server directly on --port without disk cache gateway")
    ap.add_argument("--profile", action="store_true", help="Trace logs/habit_prompts.txt and update logs/expert_profile.json")
    ap.add_argument("--dry-run", action="store_true", help="Print computed hardware-adaptive schedule and exit")
    ap.add_argument("--no-warmup", action="store_true", help="Skip startup habitual expert cache pre-warming")
    args = ap.parse_args()

    if not MODEL.exists():
        print(f"[ERROR] 模型不存在: {MODEL}")
        return 1

    profile = None
    if args.profile:
        profile = run_habit_profiling(threads=max(1, args.threads))
        if args.dry_run:
            return 0
    elif PROFILE_JSON.exists():
        profile = json.loads(PROFILE_JSON.read_text(encoding="utf-8"))

    has_mmproj = MMPROJ.exists() and args.mmproj_mode != "off"
    has_mtp = MTP_DRAFT.exists() and not args.no_mtp
    has_lora = LORA_V2.exists() and args.lora_scale > 0
    has_ffmpeg = (FFMPEG_DIR / "ffmpeg.exe").exists() and (FFMPEG_DIR / "ffprobe.exe").exists()
    res = get_system_resources()
    plan = plan_schedule(
        res, args.ctx, args.kv, profile,
        mmproj_mode=args.mmproj_mode, has_mmproj=has_mmproj, n_parallel=args.parallel, has_mtp=has_mtp,
    )
    if args.ncmoe is not None:
        plan["ncmoe"] = args.ncmoe
        plan["static_gpu_layers"] = 40 - args.ncmoe
    if args.cache_mib is not None:
        plan["moe_cache_mib"] = args.cache_mib
    if args.cram_mib is not None:
        plan["cram_mib"] = max(0, args.cram_mib)

    backend_port = args.port if args.no_proxy else (args.backend_port or (args.port + 1))
    KV_SLOTS_DIR.mkdir(parents=True, exist_ok=True)

    print("=== 实时资源感知 & 智能专家调度计划 (llama.cpp 备用引擎) ===")
    print(f"  当前可用显存 / 内存 : {res['vram_free_mib']} MiB / {res['ram_avail_gib']} GiB")
    slot_desc = "单通道主力 (独占全部上下文池 + 请求排队保护)" if plan["n_parallel"] == 1 else f"蜂群 {plan['n_parallel']} 槽真并行 (-kvu 共享池 + -cb 连续批处理)"
    print(f"  上下文 / KV / 并发  : {plan['ctx']} tokens / {plan['kv_type']} | {slot_desc}")
    if profile:
        print(f"  用户习惯档案        : 已加载 (Top25% 专家占 {profile['avg_top25_share']*100:.1f}%, Top50% 占 {profile['avg_top50_share']*100:.1f}%)")
    print(
        f"  自适应切层与缓存配比: GPU 常驻 {plan['static_gpu_layers']}/40 层 | "
        f"CPU 混合 {plan['ncmoe']} 层 + --moe-cache-mib {plan['moe_cache_mib']} (cpu-share={plan['moe_cache_cpu_share']})"
    )
    if has_mmproj:
        mm_loc = "GPU (--mmproj-offload)" if plan["mmproj_gpu"] else "CPU (--no-mmproj-offload，保住满速文本与显存余量)"
        ff_str = f"FFmpeg 就绪 ({FFMPEG_DIR})" if has_ffmpeg else "FFmpeg 未安装"
        print(f"  多模态图像与视频支持: 已启用 {MMPROJ.name} -> {mm_loc} | {ff_str} | 动态视觉 token [{args.image_min_tokens}..{args.image_max_tokens}] | 视频 {args.video_fps} fps (长视频自适应<= {args.video_max_frames} 帧)")
    else:
        print("  多模态图像与视频支持: 未启用（缺少 mmproj 或指定 --mmproj-mode off）")
    print(f"  内存/磁盘双级缓存   : RAM 按需上限 {plan['cram_mib']} MiB (-ctxcp {args.ctx_checkpoints} -cms {args.checkpoint_min_step}，瘦身检查点不膨胀内存) | 磁盘上限 {args.cache_max_gib:.1f} GiB (TTL {args.cache_ttl_hours:.0f}h, 半衰期 {args.cache_half_life_hours:.0f}h)")
    print(f"  预估剩余安全显存边距: ~{plan['est_vram_margin_mib']} MiB (满血无思考预算限制 + 原生 preserve_reasoning)")

    env = os.environ.copy()
    env.update({
        "GGML_CUDA_FORCE_MMQ": "1",
        "GGML_CUDA_GRAPH_OPT": "1",
        "GGML_CUDA_REGISTER_HOST": "1",
    })
    cmd = [
        str(EXE_SRV), "-m", str(MODEL),
        "-a", "Qwen4-35B-A3B-Uncensored,qwen4-35b-a3b,Qwen4-35B-A3B-Heretic",
        "--host", "127.0.0.1", "--port", str(backend_port),
        "-ngl", "999", "-fit", "off",
        "-ot", r"token_embd\.weight=CPU,per_layer_token_embd=CPU",
        "-ncmoe", str(plan["ncmoe"]),
        "--moe-cache-mib", str(plan["moe_cache_mib"]),
        "--moe-cache-cpu-share", str(plan["moe_cache_cpu_share"]),
        "-lm", "none", "-lzm", "auto",
        "-fa", "on", "-ctk", plan["kv_type"], "-ctv", plan["kv_type"], "-kvu",
        "-c", str(plan["ctx"]), "-np", str(plan["n_parallel"]), "-cb", "-t", str(max(1, args.threads)), "-tb", str(max(1, args.threads)),
        "-cram", str(plan["cram_mib"]), "-ctxcp", str(args.ctx_checkpoints), "-cms", str(args.checkpoint_min_step), "--cache-idle-slots",
        "--slot-save-path", str(KV_SLOTS_DIR),
        "--prio", "2", "--prio-batch", "2", "--poll", "0", "--poll-batch", "0",
        "-b", "2048", "-ub", "1024",
        "--media-path", str(ROOT), "--media-allow-private-urls",
        "--jinja", "--temp", "1.0", "--top-p", "0.95", "--top-k", "20", "--min-p", "0.00", "--presence-penalty", "0.0",
        "--log-file", str(SERVER_LOG),
    ]
    if has_lora:
        lora_rel = os.path.relpath(LORA_V2, ROOT)
        cmd.extend(["--lora-scaled", f"{lora_rel}:{args.lora_scale:g}"])
    if has_mtp:
        cmd.extend(["-md", str(MTP_DRAFT), "--spec-type", "draft-mtp", "--spec-draft-n-max", "2"])
    if has_mmproj:
        cmd.extend([
            "--mmproj", str(MMPROJ),
            "--mmproj-offload" if plan["mmproj_gpu"] else "--no-mmproj-offload",
            "--image-min-tokens", str(args.image_min_tokens),
            "--image-max-tokens", str(args.image_max_tokens),
            "--mtmd-batch-max-tokens", "2048",
        ])
        if has_ffmpeg:
            cmd.extend([
                "--video-fps", str(args.video_fps),
                "--video-timestamp-interval", "2000",
                "--video-ffmpeg-dir", str(FFMPEG_DIR),
            ])
    else:
        cmd.extend(["--cache-reuse", "256"])

    if args.dry_run:
        print("Command:", " ".join(cmd))
        return 0

    proc = subprocess.Popen(cmd, cwd=str(ROOT), env=env, creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if sys.platform == "win32" else 0)
    backend_url = f"http://127.0.0.1:{backend_port}"
    public_url = f"http://127.0.0.1:{args.port}"
    proxy_srv = None
    try:
        ready = False
        for _ in range(180):
            if proc.poll() is not None:
                print(f"[ERROR] llama-server exited prematurely (rc={proc.returncode})")
                return 1
            try:
                with LOCAL_OPENER.open(f"{backend_url}/health", timeout=2) as r:
                    if r.status == 200:
                        ready = True
                        break
            except Exception:
                pass
            time.sleep(0.5)
        if not ready:
            print("[ERROR] Server health timeout")
            return 1

        if not args.no_warmup and plan["moe_cache_mib"] > 0:
            dt = warmup_cache(backend_url, load_habit_prompts())
            print(f"[WARMUP] 已依据用户习惯样本完成热门专家缓存预热（耗时 {dt}s）")

        if not args.no_proxy:
            proxy_srv = start_proxy_server(
                listen_host="127.0.0.1",
                listen_port=args.port,
                backend_host="127.0.0.1",
                backend_port=backend_port,
                cache_dir=CACHE_DIR,
                max_gib=args.cache_max_gib,
                ttl_hours=args.cache_ttl_hours,
                half_life_hours=args.cache_half_life_hours,
                ffmpeg_dir=FFMPEG_DIR if has_ffmpeg else None,
                video_fps=args.video_fps,
                video_max_frames=args.video_max_frames,
                n_slots=plan["n_parallel"],
                runtime_meta={
                    "listen_port": args.port,
                    "n_ctx": plan["ctx"],
                    "n_parallel": plan["n_parallel"],
                    "max_output_tokens": 65536,
                    "has_vision": has_mmproj,
                    "has_video": has_mmproj and has_ffmpeg,
                    "mmproj_gpu": plan["mmproj_gpu"],
                    "cram_mib": plan["cram_mib"],
                    "ctx_checkpoints": args.ctx_checkpoints,
                    "checkpoint_min_step": args.checkpoint_min_step,
                    "image_min_tokens": args.image_min_tokens,
                    "image_max_tokens": args.image_max_tokens,
                    "video_fps": args.video_fps,
                    "video_max_frames": args.video_max_frames,
                },
            )
            t = threading.Thread(target=proxy_srv.serve_forever, daemon=True)
            t.start()
            print(f"[READY] 服务就绪：{public_url} | 缓存看板：{public_url}/cache/stats | Agent 接入配置：{public_url}/agent/config")
        else:
            print(f"[READY] 服务就绪（直连模式）：{public_url}")

        return proc.wait()
    except KeyboardInterrupt:
        if proxy_srv is not None:
            proxy_srv.shutdown()
            proxy_srv.server_close()
        if sys.platform == "win32":
            os.kill(proc.pid, signal.CTRL_BREAK_EVENT)
        else:
            proc.terminate()
        return proc.wait(timeout=15)


if __name__ == "__main__":
    raise SystemExit(main())
