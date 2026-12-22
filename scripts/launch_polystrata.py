"""Production launcher for PolyStrata (strata-poly) + dealignai Qwen4-35B-A3B Q4_K_M.

Key design guarantees (verified on reference 16GB NVIDIA GPU + 8-core CPU + 32GB RAM, Windows 11 CUDA 13.x):
1. Uses relative ASCII paths with cwd=ROOT so Windows DirectFile (--ple-direct) never hits ANSI path errors
   on non-ASCII workspace paths (e.g. paths containing CJK characters), reading the 14.31 GiB Q5_1 PLE table
   straight from NVMe SSD with opt-in async PLE prefetch (STRATA_QWEN4_PLE_AHEAD=1) + 4M hot-row cache.
2. Uses native unrotated --kv nvfp4 in full-VRAM dynamic --vram-pool (--kv-block-cache 0) at 512K (524288) context
   so ~6,373/10,496 Q4_K_M experts stay resident at short ctx, zero pinned-RAM KV mirror (idle RSS ~9.77 GiB, 0 RAM
   pressure at 490K), fused STRATA_QSA_V3 Tensor Core kernels stay enabled, and 488K tail decode runs 76-98 tok/s.
3. Exposes native OpenAI (/v1/chat/completions, /v1/responses), Anthropic (/v1/messages), Web Monitor UI
   (http://127.0.0.1:8090), Radix prefix reuse, 10 GiB NVMe async disk conversation cache, --park-checkpoints 2
   (~45.3% smaller parked RAM), PolyStrata v0.2.20-poly.16 POLYSES1 persistent shared prefix, native thinking
   loop recovery / close-retry / degenerate loop guard, lossless full-248K MTP draft screening (--draft-screen +
   --draft-cache-boost 4), and elastic on-demand GPU 1080p vision (0 VRAM idle, ~2.95s warm OCR, 120s auto-reclaim).
"""
from __future__ import annotations

import argparse
import ctypes
import json
import os
import shutil
import signal
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
POLY_DIR = ROOT / "bin" / "polystrata"
TERM_DIR = POLY_DIR / "terminal"
EXE_POLY = POLY_DIR / "strata-poly.exe"
EXE_VISION = POLY_DIR / "strata-vision.exe"
PACK_DIR = POLY_DIR / "pack_dealignai_q4"
TOK_DIR = PACK_DIR / "tokenizer"

MODEL_REL = "models/dealignai-Qwen4-35B-A3B-Q4_K_M.gguf"
MTP_REL = "models/dealignai-mtp-Qwen4-35B-A3B-Q4_K_M.gguf"
MMPROJ_REL = "models/mmproj-Qwen4-35B-A3B-BF16.gguf"
DRAFT_VOCAB_REL = "bin/polystrata/terminal/data/draft_vocab.bin"
DEFAULT_PROFILE_SRC = POLY_DIR / "profiles" / "qwen4exp-40x256.prof"
LIVE_PROFILE_REL = "logs/polystrata_expert_profile.prof"
CFG_PATH = ROOT / "logs" / "polystrata_runtime.json"
ENGINE_LOG = ROOT / "logs" / "polystrata_engine.log"
CONV_DISK_REL = "cache/polystrata_disk"
SHARED_PREFIX_REL = "cache/polystrata_shared"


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
    try:
        out = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=memory.total,memory.used,memory.free", "--format=csv,noheader,nounits"],
            text=True,
        )
        tot_v, used_v, free_v = [int(x.strip()) for x in out.strip().splitlines()[0].split(",")]
    except Exception:
        tot_v, used_v, free_v = 16380, 1200, 15180
    ms = MEMORYSTATUSEX()
    ms.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(ms))
    return {
        "vram_total_mib": tot_v,
        "vram_used_mib": used_v,
        "vram_free_mib": free_v,
        "ram_total_gib": round(ms.ullTotalPhys / (1024**3), 2),
        "ram_avail_gib": round(ms.ullAvailPhys / (1024**3), 2),
    }


def ensure_tokenizer(model_path: Path) -> None:
    if (TOK_DIR / "vocab.json").exists() and (TOK_DIR / "chat_template.jinja").exists():
        return
    print("[INIT] 首次运行：正在从 Q4_K_M 模型头提取 Qwen4 分词器与聊天模板...", flush=True)
    PACK_DIR.mkdir(parents=True, exist_ok=True)
    subprocess.check_call(
        [sys.executable, str(TERM_DIR / "tools" / "strata_tokenizer.py"), "--gguf", str(model_path), "--out", str(PACK_DIR)],
        cwd=str(ROOT),
    )


def ensure_profile() -> Path:
    dst = ROOT / LIVE_PROFILE_REL
    dst.parent.mkdir(parents=True, exist_ok=True)
    if not dst.exists() and DEFAULT_PROFILE_SRC.exists():
        shutil.copy2(DEFAULT_PROFILE_SRC, dst)
    return dst


def should_use_shared_prefix_disk(*, shared_prefix_mib: int, no_shared_prefix_disk: bool = False) -> bool:
    """Persist shared-prefix cache on disk (fixed for --kv nvfp4 in PolyStrata v0.2.20-poly.16)."""
    return shared_prefix_mib > 0 and not no_shared_prefix_disk


def build_reasoning_guard_cfg(*, loop_recovery: str = "wrap", reasoning_budget: int = 0) -> dict:
    """Build PolyStrata native thinking loop recovery, close-retry, and optional budget fields."""
    guard: dict = {
        "reasoning_loop_recovery": False if loop_recovery == "off" else loop_recovery,
        "reasoning_close_retry": True,
        "degenerate_loop_guard": True,
    }
    if reasoning_budget > 0:
        guard["reasoning_budget_tokens"] = reasoning_budget
    return guard


def build_vision_cfg(
    *,
    vision_mode: str = "elastic-gpu",
    threads: int = 8,
    vision_max_tokens: int = 2048,
    vision_elastic_mib: int = 1472,
    vision_idle_s: int = 120,
    exe_vision: Path | str = EXE_VISION,
) -> dict:
    """Build PolyStrata vision configuration using pure ASCII relative model paths."""
    vcfg: dict = {
        "exe": str(exe_vision),
        "mmproj": MMPROJ_REL,
        "model": MODEL_REL,
        "gpu": vision_mode in ("elastic-gpu", "gpu"),
        "threads": threads,
        "max_tokens": vision_max_tokens,
    }
    if vision_mode == "elastic-gpu":
        vcfg["elastic"] = True
        vcfg["elastic_mib"] = vision_elastic_mib
        vcfg["elastic_idle_s"] = vision_idle_s
    return vcfg


def build_engine_args(
    *,
    ctx: int = 524288,
    kv: str = "nvfp4",
    kv_block_cache: int = 0,
    vram_reserve_mib: int = 832,
    threads: int = 8,
    conv_cache_mib: int = 2048,
    park_checkpoints: int = 2,
    disk_cache_gib: float = 10.0,
    shared_prefix_mib: int = 1024,
    no_shared_prefix_disk: bool = False,
    parallel: int = 1,
    ple_direct: bool = True,
    has_mtp: bool = True,
    draft_mode: str = "screen",
    draft_cache_boost: float = 4.0,
    has_draft_vocab: bool = True,
) -> list[str]:
    """Build strata-poly CLI arguments using pure ASCII relative paths."""
    engine_args = [
        "--model", MODEL_REL,
        "--max-context", str(ctx),
        "--kv", kv,
        "--vram-pool",
        "--vram-reserve-mib", str(vram_reserve_mib),
        "--threads", str(threads),
        "--expert-profile", LIVE_PROFILE_REL,
    ]
    if kv_block_cache > 0 and ctx > 32768:
        engine_args.extend(["--kv-block-cache", str(kv_block_cache)])
    if ple_direct:
        engine_args.append("--ple-direct")
    if has_mtp:
        engine_args.extend(["--draft-model", MTP_REL])
        if draft_mode == "screen":
            engine_args.append("--draft-screen")
        elif draft_mode == "vocab" and has_draft_vocab:
            engine_args.extend(["--draft-vocab-file", DRAFT_VOCAB_REL])
        if draft_cache_boost and draft_cache_boost > 1.0:
            engine_args.extend(["--draft-cache-boost", f"{draft_cache_boost:g}"])
    else:
        engine_args.append("--no-draft")
    if conv_cache_mib > 0:
        engine_args.extend([
            "--conversation-cache-mib", str(conv_cache_mib),
            "--conversation-cache-disk-dir", CONV_DISK_REL,
            "--conversation-cache-disk-mib", str(int(disk_cache_gib * 1024)),
        ])
        if park_checkpoints >= 2:
            engine_args.extend(["--park-checkpoints", str(park_checkpoints)])
    use_shared_disk = should_use_shared_prefix_disk(
        shared_prefix_mib=shared_prefix_mib,
        no_shared_prefix_disk=no_shared_prefix_disk,
    )
    if shared_prefix_mib > 0:
        engine_args.extend(["--shared-prefix-mib", str(shared_prefix_mib)])
        if use_shared_disk:
            engine_args.extend(["--shared-prefix-dir", SHARED_PREFIX_REL])
    engine_args.append("--radix-prefix")
    if parallel >= 2:
        engine_args.extend(["--batch", str(parallel), "--batch-mtp", "auto"])
    return engine_args


def build_server_config(
    *,
    engine_args: list[str],
    host: str = "127.0.0.1",
    port: int = 8090,
    threads: int = 8,
    parallel: int = 1,
    has_vision: bool = False,
    vision_mode: str = "elastic-gpu",
    vision_max_tokens: int = 2048,
    vision_elastic_mib: int = 1472,
    vision_idle_s: int = 120,
    reasoning_loop_recovery: str = "wrap",
    reasoning_budget: int = 0,
    exe_poly: Path | str = EXE_POLY,
    exe_vision: Path | str = EXE_VISION,
    root: Path | str = ROOT,
    tok_dir: Path | str = TOK_DIR,
    engine_log: Path | str = ENGINE_LOG,
) -> dict:
    """Build PolyStrata serve.server runtime config dictionary."""
    cfg: dict = {
        "exe": str(exe_poly),
        "args": list(engine_args),
        "cwd": str(root),
        "tokenizer": str(tok_dir),
        "model_name": "Qwen4-35B-A3B-Uncensored",
        "aliases": [
            "qwen4-35b-a3b-uncensored",
            "qwen4-35b-a3b",
            "Qwen4-35B-A3B-Heretic",
            "dealignai-q4_k_m",
        ],
        "display_name": "Qwen4-35B-A3B DealignAI Q4_K_M (PolyStrata)",
        "arch": "qwen4exp",
        "log": str(engine_log),
        "port": port,
        "host": host,
        "anthropic_thinking": "on_request",
        "effort_position": "end",
        "api_monitor": True,
        **build_reasoning_guard_cfg(loop_recovery=reasoning_loop_recovery, reasoning_budget=reasoning_budget),
        "sampling": {
            "temperature": 1.0,
            "top_p": 0.95,
            "top_k": 20,
            "min_p": 0.0,
        },
    }
    if has_vision and vision_mode != "off":
        cfg["vision"] = build_vision_cfg(
            vision_mode=vision_mode,
            threads=threads,
            vision_max_tokens=vision_max_tokens,
            vision_elastic_mib=vision_elastic_mib,
            vision_idle_s=vision_idle_s,
            exe_vision=exe_vision,
        )
    if parallel >= 2:
        cfg["parallel"] = parallel
    return cfg


def build_launch_env(
    base_env: dict[str, str],
    *,
    term_dir: Path | str = TERM_DIR,
    ram_keep_gib: int = 4,
    ple_direct: bool = True,
    ple_ahead: bool = True,
    ple_cache_rows: int = 4194304,
) -> dict[str, str]:
    """Build subprocess environment variables for PolyStrata server & strata-poly."""
    env = dict(base_env)
    env["PYTHONPATH"] = str(term_dir)
    env["PYTHONIOENCODING"] = "utf-8"
    env["STRATA_RAM_KEEP_GIB"] = str(ram_keep_gib)
    if ple_direct:
        if ple_ahead:
            env["STRATA_QWEN4_PLE_AHEAD"] = "1"
        else:
            env.pop("STRATA_QWEN4_PLE_AHEAD", None)
        if ple_cache_rows > 0:
            env["STRATA_PLE_CACHE_ROWS"] = str(ple_cache_rows)
        else:
            env.pop("STRATA_PLE_CACHE_ROWS", None)
    else:
        env.pop("STRATA_QWEN4_PLE_AHEAD", None)
        env.pop("STRATA_PLE_CACHE_ROWS", None)
    return env


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)

    ap = argparse.ArgumentParser(description="PolyStrata + dealignai Qwen4-35B-A3B Q4_K_M production launcher")
    ap.add_argument("--port", type=int, default=8090)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument(
        "--ctx",
        type=int,
        default=524288,
        help="Context window (default 524288 / 512K; e.g. 32768, 131072, 262144, 393216, 524288, 1048576)",
    )
    ap.add_argument(
        "--kv",
        default="nvfp4",
        choices=["fp16", "q8_0", "q4_0", "nvfp4"],
        help="KV cache format (default nvfp4: native Qwen4 4-bit KV, 47%% smaller, full-VRAM fused QSA v3)",
    )
    ap.add_argument(
        "--kv-block-cache",
        type=int,
        default=0,
        help="Host-KV VRAM block cache (default 0: full-VRAM dynamic KV pool with fused QSA v3; set 4096/8192 for q8_0)",
    )
    ap.add_argument("--vram-reserve-mib", type=int, default=832, help="VRAM reserved outside pool (leaves ~780-910 MiB real nvidia-smi free)")
    ap.add_argument("--threads", type=int, default=8, help="Physical CPU cores for non-VRAM experts (default: 8)")
    ap.add_argument("--conv-cache-mib", type=int, default=2048, help="RAM budget for parked conversations (MiB)")
    ap.add_argument(
        "--park-checkpoints",
        type=int,
        default=2,
        help="Non-shared checkpoints kept per parked conversation (default 2: lossless, ~45%% smaller parked RAM; 0 keeps all)",
    )
    ap.add_argument("--disk-cache-gib", type=float, default=10.0, help="Async NVMe disk conversation cache limit (GiB)")
    ap.add_argument("--shared-prefix-mib", type=int, default=1024, help="RAM budget for shared prefix cache (MiB)")
    ap.add_argument(
        "--no-shared-prefix-disk",
        action="store_true",
        help="Disable persistent --shared-prefix-dir on disk (enabled by default on PolyStrata v0.2.20-poly.16 where POLYSES1 nvfp4 reload is fixed)",
    )
    ap.add_argument("--ram-keep-gib", type=int, default=4, help="Host RAM safety floor kept free for Windows (GiB)")
    ap.add_argument("--parallel", type=int, default=1, help="Concurrent slots (default 1 single-channel max speed)")
    ap.add_argument(
        "--vision",
        choices=["elastic-gpu", "cpu", "gpu", "off"],
        default="elastic-gpu",
        help="Vision encoder placement (default elastic-gpu: 0 VRAM on text-only, on-demand 1080p GPU encode, auto-reclaims after idle)",
    )
    ap.add_argument("--vision-max-tokens", type=int, default=2048, help="Max vision tokens per image (default 2048: crisp 1080p)")
    ap.add_argument("--vision-elastic-mib", type=int, default=1472, help="Temporary VRAM borrowed by elastic GPU vision (default 1472 MiB)")
    ap.add_argument("--vision-idle-s", type=int, default=120, help="Idle seconds before elastic vision unloads and returns VRAM (default 120)")
    ap.add_argument(
        "--draft-mode",
        choices=["screen", "vocab", "none"],
        default="screen",
        help="Lossless MTP draft head mode (default screen: full 248K 2-bit shortlist + exact rescoring)",
    )
    ap.add_argument("--draft-cache-boost", type=float, default=4.0, help="VRAM expert cache priority multiplier for MTP draft layer (default 4.0)")
    ap.add_argument("--ple-cache-rows", type=int, default=4194304, help="Direct PLE hot N-gram row cache capacity in RAM (default 4194304, ~400 MB)")
    ap.add_argument("--no-ple-ahead", action="store_true", help="Disable Windows opt-in async PLE prefetch (STRATA_QWEN4_PLE_AHEAD)")
    ap.add_argument("--no-mtp", action="store_true", help="Disable external MTP speculative drafter")
    ap.add_argument("--no-ple-direct", action="store_true", help="Disable direct SSD PLE reader and fallback to mmap")
    ap.add_argument(
        "--reasoning-loop-recovery",
        choices=["wrap", "recover", "stop", "off"],
        default="wrap",
        help="PolyStrata native thinking loop recovery mode (default wrap; off disables)",
    )
    ap.add_argument(
        "--reasoning-budget",
        type=int,
        default=0,
        help="Optional global thinking token cap (default 0: unlimited; clients can still override per request)",
    )
    ap.add_argument("--dry-run", action="store_true", help="Print launch plan and exit without starting")
    args = ap.parse_args()
    if args.reasoning_budget < 0:
        ap.error("--reasoning-budget must be 0 or more")

    model_abs = ROOT / MODEL_REL
    mtp_abs = ROOT / MTP_REL
    mmproj_abs = ROOT / MMPROJ_REL
    draft_vocab_abs = ROOT / DRAFT_VOCAB_REL

    if not EXE_POLY.exists():
        print(f"[错误] 缺少 PolyStrata 推理引擎: {EXE_POLY}", flush=True)
        print("       请先阅读 docs/DOWNLOADS.md 获取 PolyStrata Windows x64 CUDA 13 预编译包与 terminal/ 目录。", flush=True)
        return 1
    if not model_abs.exists():
        print(f"[错误] 缺少主模型文件: {model_abs}", flush=True)
        print("       请先运行 python scripts\\download_model.py 下载 dealignai Q4_K_M 模型（详见 docs/DOWNLOADS.md）。", flush=True)
        return 1

    res = get_system_resources()
    ensure_tokenizer(model_abs)
    ensure_profile()

    conv_disk_abs = ROOT / CONV_DISK_REL
    shared_dir_abs = ROOT / SHARED_PREFIX_REL
    conv_disk_abs.mkdir(parents=True, exist_ok=True)
    shared_dir_abs.mkdir(parents=True, exist_ok=True)
    (ROOT / "logs").mkdir(parents=True, exist_ok=True)

    has_mtp = mtp_abs.exists() and not args.no_mtp
    has_vision = EXE_VISION.exists() and mmproj_abs.exists() and args.vision != "off"
    threads = max(1, args.threads)
    use_shared_prefix_disk = should_use_shared_prefix_disk(
        shared_prefix_mib=args.shared_prefix_mib,
        no_shared_prefix_disk=args.no_shared_prefix_disk,
    )

    engine_args = build_engine_args(
        ctx=args.ctx,
        kv=args.kv,
        kv_block_cache=args.kv_block_cache,
        vram_reserve_mib=args.vram_reserve_mib,
        threads=threads,
        conv_cache_mib=args.conv_cache_mib,
        park_checkpoints=args.park_checkpoints,
        disk_cache_gib=args.disk_cache_gib,
        shared_prefix_mib=args.shared_prefix_mib,
        no_shared_prefix_disk=args.no_shared_prefix_disk,
        parallel=args.parallel,
        ple_direct=not args.no_ple_direct,
        has_mtp=has_mtp,
        draft_mode=args.draft_mode,
        draft_cache_boost=args.draft_cache_boost,
        has_draft_vocab=draft_vocab_abs.exists(),
    )

    cfg = build_server_config(
        engine_args=engine_args,
        host=args.host,
        port=args.port,
        threads=threads,
        parallel=args.parallel,
        has_vision=has_vision,
        vision_mode=args.vision,
        vision_max_tokens=args.vision_max_tokens,
        vision_elastic_mib=args.vision_elastic_mib,
        vision_idle_s=args.vision_idle_s,
        reasoning_loop_recovery=args.reasoning_loop_recovery,
        reasoning_budget=args.reasoning_budget,
    )

    print("=== PolyStrata + dealignai Qwen4-35B-A3B Q4_K_M 调度计划 ===")
    print(f"  当前可用显存 / 内存 : {res['vram_free_mib']} MiB / {res['ram_avail_gib']} GiB (总内存 {res['ram_total_gib']} GiB)")
    print(f"  推理引擎 / 底座模型 : PolyStrata v0.2.20-poly.16 | {MODEL_REL} (34.88 GiB Q4_K_M)")
    kv_desc = (
        f"{args.kv} + 块缓存 {args.kv_block_cache}"
        if (args.kv_block_cache > 0 and args.ctx > 32768)
        else f"{args.kv} (全显存动态池 · 融合 QSA v3 核)"
    )
    slot_desc = "单通道主力 (最高速)" if args.parallel <= 1 else f"{args.parallel} 槽并行 (--batch-mtp auto)"
    print(f"  上下文 / KV / 并发  : {args.ctx} tokens / {kv_desc} | {slot_desc}")
    ple_desc = (
        f"SSD 异步预取直读 (--ple-direct + PLE_AHEAD + {args.ple_cache_rows // 1048576}M 热行缓存)"
        if (not args.no_ple_direct and not args.no_ple_ahead)
        else ("SSD 直读 (--ple-direct)" if not args.no_ple_direct else "mmap")
    )
    if not has_mtp:
        mtp_desc = "关闭"
    elif args.draft_mode == "screen":
        mtp_desc = f"12-07 Q4_K_M + 全248K无损粗筛(--draft-screen) + Boost {args.draft_cache_boost:g}x"
    elif args.draft_mode == "vocab":
        mtp_desc = f"12-07 Q4_K_M + 106K 词表 + Boost {args.draft_cache_boost:g}x"
    else:
        mtp_desc = f"12-07 Q4_K_M + 全词表精确打分 + Boost {args.draft_cache_boost:g}x"
    print(f"  显存池与 PLE 策略   : --vram-pool --vram-reserve-mib {args.vram_reserve_mib} | PLE={ple_desc} | CPU 线程 {threads}")
    if not has_vision:
        vis_desc = "关闭"
    elif args.vision == "elastic-gpu":
        vis_desc = f"弹性 GPU ({args.vision_max_tokens} tok/1080p, 平时0显存, 按需借{args.vision_elastic_mib} MiB, 闲置{args.vision_idle_s}s归还)"
    elif args.vision == "gpu":
        vis_desc = f"常驻 GPU ({args.vision_max_tokens} tok)"
    else:
        vis_desc = f"CPU ({args.vision_max_tokens} tok, 零显存占用)"
    print(f"  投机解码 / 视觉能力 : MTP={mtp_desc} | 图像={vis_desc}")
    loop_desc = (
        f"开启 ({args.reasoning_loop_recovery} + close_retry + degenerate_guard)"
        if args.reasoning_loop_recovery != "off"
        else "关闭循环检测 (保留 close_retry + degenerate_guard)"
    )
    budget_desc = f"{args.reasoning_budget} tokens" if args.reasoning_budget > 0 else "无全局上限 (客户端可按需覆盖)"
    print(f"  思考防循环与预算    : {loop_desc} | 思考预算={budget_desc}")
    park_desc = f"停放保留 {args.park_checkpoints} 检查点" if args.park_checkpoints >= 2 else "停放保留全部检查点"
    sp_desc = (
        f"共享前缀 {args.shared_prefix_mib} MiB ({'RAM+磁盘·poly.16已修复' if use_shared_prefix_disk else '纯内存'})"
        if args.shared_prefix_mib > 0
        else "共享前缀关闭"
    )
    print(f"  前缀与磁盘多级缓存  : Radix 前缀复用 + RAM 停放 {args.conv_cache_mib} MiB ({park_desc}) + {sp_desc} + NVMe 会话缓存 {args.disk_cache_gib:.1f} GiB")
    print(f"  对外接口 (无代理直连): http://{args.host}:{args.port} (OpenAI /v1 + Anthropic /v1/messages + 监控看板)")

    if args.dry_run:
        print("\n[DRY-RUN] Engine args:", " ".join(engine_args))
        return 0

    CFG_PATH.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")

    env = build_launch_env(
        dict(os.environ),
        term_dir=TERM_DIR,
        ram_keep_gib=args.ram_keep_gib,
        ple_direct=not args.no_ple_direct,
        ple_ahead=not args.no_ple_ahead,
        ple_cache_rows=args.ple_cache_rows,
    )

    cmd = [
        sys.executable, "-m", "serve.server",
        "--engine", "strata",
        "--config", str(CFG_PATH),
        "--host", args.host,
        "--port", str(args.port),
        "--no-api-key",
        "--api-monitor",
    ]
    print(f"\n[LAUNCH] Starting PolyStrata server on http://{args.host}:{args.port} ...", flush=True)
    proc = subprocess.Popen(cmd, cwd=str(ROOT), env=env)

    def _handle_sig(_sig, _frame):
        try:
            proc.terminate()
        except Exception:
            pass

    signal.signal(signal.SIGINT, _handle_sig)
    signal.signal(signal.SIGTERM, _handle_sig)
    return proc.wait()


if __name__ == "__main__":
    raise SystemExit(main())
