"""Production launcher for PolyStrata (strata-poly) + Swift-Qwen4-35B-A3B-Uncensored-Heretic UD-Q4_K_XL
(with dealignai Q4_K_M backup preset via --model-preset dealignai).

Key design guarantees (verified on RTX 4060 Ti 16GB + Ryzen 7 9700X + 32GB RAM, Windows 11 CUDA 13):
1. Uses relative ASCII paths with cwd=ROOT so Windows DirectFile (--ple-direct) never hits ANSI path errors
   on non-ASCII workspace paths (e.g. <drive>/<non-ascii-dir>), reading the PLE table straight from NVMe SSD.
2. Default preset (swift) runs OS-Software/Swift-Qwen4-35B-A3B-Uncensored-Heretic-GGUF (UD-Q4_K_XL, 33.75 GiB):
   concise reasoning (solves runaway overthinking), 0 of 40 routed experts modified, built-in Q5_K MTP
   (--draft-screen, STRATA_POLY_MTP_CUM_SCALE=0.70), --snap-dtype bf16 (Top-1=100.0%), 512K full-VRAM
   --kv nvfp4, --vram-reserve-mib 896 (~976 MiB effective reserve), STRATA_PLE_THREADS=8, elastic 1080p
   GPU vision, isolated caches. Pass --model-preset dealignai to roll back to dealignai Q4_K_M + 12-07 MTP.
3. Exposes native OpenAI (/v1/chat/completions, /v1/responses), Anthropic (/v1/messages), Web Monitor UI
   (http://127.0.0.1:8090), Radix prefix reuse, 10 GiB NVMe async disk conversation cache,
   --park-checkpoints 2, and PolyStrata poly.16 POLYSES1 persistent shared prefix.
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
MODEL_PRESETS = {
    "swift": {
        "label": "Swift-Qwen4-35B-A3B-Uncensored-Heretic UD-Q4_K_XL (33.75 GiB, 内置Q5_K MTP)",
        "display_name": "Qwen4-35B-A3B Swift Heretic UD-Q4_K_XL (PolyStrata)",
        "model_rel": "models/swift/Swift-Qwen4-35B-A3B-Uncensored-Heretic-UD-Q4_K_XL-00001-of-00002.gguf",
        "mtp_rel": None,
        "pack_dir": POLY_DIR / "pack_swift_q4",
        "profile_rel": "logs/polystrata_swift_profile.prof",
        "conv_disk_rel": "cache/polystrata_swift_disk",
        "shared_prefix_rel": "cache/polystrata_swift_shared",
        "default_boost": 1.0,
        "default_cum_scale": 0.70,
        "default_leviathan": True,
        "default_draw_temp": 1.2,
    },
    "dealignai": {
        "label": "dealignai Qwen4-35B-A3B Q4_K_M (34.88 GiB, 外挂12-07 MTP 备份)",
        "display_name": "Qwen4-35B-A3B DealignAI Q4_K_M (PolyStrata)",
        "model_rel": "models/dealignai-Qwen4-35B-A3B-Q4_K_M.gguf",
        "mtp_rel": "models/dealignai-mtp-Qwen4-35B-A3B-Q4_K_M.gguf",
        "pack_dir": POLY_DIR / "pack_dealignai_q4",
        "profile_rel": "logs/polystrata_expert_profile.prof",
        "conv_disk_rel": "cache/polystrata_disk",
        "shared_prefix_rel": "cache/polystrata_shared",
        "default_boost": 4.0,
        "default_cum_scale": 1.0,
        "default_leviathan": False,
        "default_draw_temp": 0.4,
    },
}
MMPROJ_REL = "models/mmproj-Qwen4-35B-A3B-BF16.gguf"
DRAFT_VOCAB_REL = "bin/polystrata/terminal/data/draft_vocab.bin"
DEFAULT_PROFILE_SRC = POLY_DIR / "profiles" / "qwen4exp-40x256.prof"
CFG_PATH = ROOT / "logs" / "polystrata_runtime.json"
ENGINE_LOG = ROOT / "logs" / "polystrata_engine.log"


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


def should_use_shared_prefix_disk(
    *,
    shared_prefix_mib: int = 1024,
    no_shared_prefix_disk: bool = False,
) -> bool:
    return shared_prefix_mib > 0 and not no_shared_prefix_disk


def build_engine_args(
    *,
    model_preset: str = "swift",
    ctx: int = 524288,
    kv: str = "nvfp4",
    kv_block_cache: int = 0,
    vram_reserve_mib: int = 896,
    threads: int = 8,
    snap_dtype: str = "bf16",
    dense_requant: str = "off",
    ple_direct: bool = True,
    has_mtp: bool = True,
    draft_mode: str = "screen",
    draft_cache_boost: float | None = None,
    has_draft_vocab: bool = False,
    leviathan: str = "auto",
    no_stochastic_mtp: bool = False,
    draw_temp: float | None = None,
    conv_cache_mib: int = 2048,
    disk_cache_gib: float = 10.0,
    park_checkpoints: int = 2,
    shared_prefix_mib: int = 1024,
    no_shared_prefix_disk: bool = False,
    parallel: int = 1,
) -> list[str]:
    preset = MODEL_PRESETS[model_preset]
    model_rel = preset["model_rel"]
    mtp_rel = preset["mtp_rel"]
    profile_rel = preset["profile_rel"]
    conv_disk_rel = preset["conv_disk_rel"]
    shared_prefix_rel = preset["shared_prefix_rel"]
    boost = preset["default_boost"] if draft_cache_boost is None else draft_cache_boost
    use_leviathan = bool(preset["default_leviathan"]) if leviathan == "auto" else (leviathan == "on")
    eff_draw_temp = preset["default_draw_temp"] if draw_temp is None else draw_temp

    args = [
        "--model", model_rel,
        "--max-context", str(ctx),
        "--kv", kv,
        "--vram-pool",
        "--vram-reserve-mib", str(vram_reserve_mib),
        "--threads", str(threads),
        "--expert-profile", profile_rel,
    ]
    if kv_block_cache > 0 and ctx > 32768:
        args.extend(["--kv-block-cache", str(kv_block_cache)])
    if snap_dtype != "f32":
        args.extend(["--snap-dtype", snap_dtype])
    if dense_requant != "off":
        args.extend(["--dense-requant", dense_requant])
    if ple_direct:
        args.append("--ple-direct")
    if has_mtp:
        if mtp_rel:
            args.extend(["--draft-model", mtp_rel])
        if draft_mode == "screen":
            args.append("--draft-screen")
        elif draft_mode == "vocab" and has_draft_vocab:
            args.extend(["--draft-vocab-file", DRAFT_VOCAB_REL])
        if boost and boost > 1.0:
            args.extend(["--draft-cache-boost", f"{boost:g}"])
        if use_leviathan:
            args.append("--leviathan")
            args.append("--no-stochastic-mtp" if no_stochastic_mtp else "--stochastic-mtp")
            args.extend(["--draw-temp", f"{eff_draw_temp:g}"])
    else:
        args.append("--no-draft")
    if conv_cache_mib > 0:
        args.extend([
            "--conversation-cache-mib", str(conv_cache_mib),
            "--conversation-cache-disk-dir", conv_disk_rel,
            "--conversation-cache-disk-mib", str(int(disk_cache_gib * 1024)),
        ])
        if park_checkpoints >= 2:
            args.extend(["--park-checkpoints", str(park_checkpoints)])
    if shared_prefix_mib > 0:
        args.extend(["--shared-prefix-mib", str(shared_prefix_mib)])
        if should_use_shared_prefix_disk(
            shared_prefix_mib=shared_prefix_mib,
            no_shared_prefix_disk=no_shared_prefix_disk,
        ):
            args.extend(["--shared-prefix-dir", shared_prefix_rel])
    args.append("--radix-prefix")
    if parallel >= 2:
        args.extend(["--batch", str(parallel), "--batch-mtp", "auto"])
    return args


def build_launch_env(
    base_env: dict[str, str],
    *,
    term_dir: str,
    ram_keep_gib: int = 4,
    ple_direct: bool = True,
    ple_ahead: bool = True,
    ple_cache_rows: int = 4194304,
    ple_threads: int = 8,
    has_mtp: bool = True,
    mtp_cum_scale: float = 0.70,
) -> dict[str, str]:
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
        if ple_threads > 0:
            env["STRATA_PLE_THREADS"] = str(ple_threads)
        else:
            env.pop("STRATA_PLE_THREADS", None)
    else:
        env.pop("STRATA_QWEN4_PLE_AHEAD", None)
        env.pop("STRATA_PLE_CACHE_ROWS", None)
        env.pop("STRATA_PLE_THREADS", None)
    if has_mtp and mtp_cum_scale and mtp_cum_scale != 1.0:
        env["STRATA_POLY_MTP_CUM_SCALE"] = f"{mtp_cum_scale:g}"
    else:
        env.pop("STRATA_POLY_MTP_CUM_SCALE", None)
    return env


def build_reasoning_guard_cfg(
    *,
    loop_recovery: str = "wrap",
    reasoning_budget: int = 0,
) -> dict[str, object]:
    cfg: dict[str, object] = {
        "reasoning_loop_recovery": False if loop_recovery == "off" else loop_recovery,
        "reasoning_close_retry": True,
        "degenerate_loop_guard": True,
    }
    if reasoning_budget > 0:
        cfg["reasoning_budget_tokens"] = reasoning_budget
    return cfg


def build_vision_cfg(
    *,
    model_rel: str,
    vision_mode: str = "elastic-gpu",
    threads: int = 8,
    vision_max_tokens: int = 2048,
    vision_elastic_mib: int = 1472,
    vision_idle_s: int = 120,
) -> dict[str, object]:
    vcfg: dict[str, object] = {
        "exe": str(EXE_VISION),
        "mmproj": MMPROJ_REL,
        "model": model_rel,
        "gpu": vision_mode in ("elastic-gpu", "gpu"),
        "threads": threads,
        "max_tokens": vision_max_tokens,
    }
    if vision_mode == "elastic-gpu":
        vcfg["elastic"] = True
        vcfg["elastic_mib"] = vision_elastic_mib
        vcfg["elastic_idle_s"] = vision_idle_s
    return vcfg


def build_server_config(
    *,
    engine_args: list[str],
    model_preset: str = "swift",
    tok_dir: str | Path = "",
    port: int = 8090,
    host: str = "127.0.0.1",
    reasoning_loop_recovery: str = "wrap",
    reasoning_budget: int = 0,
    parallel: int = 1,
    has_vision: bool = False,
    vision_mode: str = "elastic-gpu",
    threads: int = 8,
    vision_max_tokens: int = 2048,
    vision_elastic_mib: int = 1472,
    vision_idle_s: int = 120,
) -> dict[str, object]:
    preset = MODEL_PRESETS[model_preset]
    cfg: dict[str, object] = {
        "exe": str(EXE_POLY),
        "args": engine_args,
        "cwd": str(ROOT),
        "tokenizer": str(tok_dir),
        "model_name": "Qwen4-35B-A3B-Uncensored",
        "aliases": [
            "qwen4-35b-a3b-uncensored",
            "qwen4-35b-a3b",
            "Qwen4-35B-A3B-Heretic",
            "swift-qwen4-35b-a3b",
            "swift-heretic-q4",
            "dealignai-q4_k_m",
        ],
        "display_name": preset["display_name"],
        "arch": "qwen4exp",
        "log": str(ENGINE_LOG),
        "port": port,
        "host": host,
        "anthropic_thinking": "on_request",
        "effort_position": "end",
        "api_monitor": True,
        **build_reasoning_guard_cfg(
            loop_recovery=reasoning_loop_recovery,
            reasoning_budget=reasoning_budget,
        ),
        "sampling": {
            "temperature": 1.0,
            "top_p": 0.95,
            "top_k": 20,
            "min_p": 0.0,
        },
    }
    if has_vision and vision_mode != "off":
        cfg["vision"] = build_vision_cfg(
            model_rel=preset["model_rel"],
            vision_mode=vision_mode,
            threads=threads,
            vision_max_tokens=vision_max_tokens,
            vision_elastic_mib=vision_elastic_mib,
            vision_idle_s=vision_idle_s,
        )
    if parallel >= 2:
        cfg["parallel"] = parallel
    return cfg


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


def ensure_tokenizer(model_path: Path, pack_dir: Path) -> Path:
    tok_dir = pack_dir / "tokenizer"
    if (tok_dir / "vocab.json").exists() and (tok_dir / "chat_template.jinja").exists():
        return tok_dir
    print("[INIT] 首次运行：正在从模型头提取 Qwen4 分词器与聊天模板...", flush=True)
    pack_dir.mkdir(parents=True, exist_ok=True)
    subprocess.check_call(
        [sys.executable, str(TERM_DIR / "tools" / "strata_tokenizer.py"), "--gguf", str(model_path), "--out", str(pack_dir)],
        cwd=str(ROOT),
    )
    return tok_dir


def ensure_profile(profile_rel: str) -> Path:
    dst = ROOT / profile_rel
    dst.parent.mkdir(parents=True, exist_ok=True)
    if not dst.exists() and DEFAULT_PROFILE_SRC.exists():
        shutil.copy2(DEFAULT_PROFILE_SRC, dst)
    return dst


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)

    ap = argparse.ArgumentParser(description="PolyStrata + Swift/dealignai Qwen4-35B-A3B production launcher")
    ap.add_argument("--model-preset", choices=["swift", "dealignai"], default="swift", help="Model preset (default swift: UD-Q4_K_XL zero-loss; dealignai: backup Q4_K_M)")
    ap.add_argument("--port", type=int, default=8090)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--ctx", type=int, default=524288)
    ap.add_argument("--kv", default="nvfp4", choices=["fp16", "q8_0", "q4_0", "nvfp4"])
    ap.add_argument("--kv-block-cache", type=int, default=0)
    ap.add_argument("--vram-reserve-mib", type=int, default=896)
    ap.add_argument("--threads", type=int, default=8)
    ap.add_argument("--conv-cache-mib", type=int, default=2048)
    ap.add_argument("--park-checkpoints", type=int, default=2)
    ap.add_argument("--disk-cache-gib", type=float, default=10.0)
    ap.add_argument("--shared-prefix-mib", type=int, default=1024)
    ap.add_argument("--no-shared-prefix-disk", action="store_true")
    ap.add_argument("--ram-keep-gib", type=int, default=4)
    ap.add_argument("--parallel", type=int, default=1)
    ap.add_argument("--vision", choices=["elastic-gpu", "cpu", "gpu", "off"], default="elastic-gpu")
    ap.add_argument("--vision-max-tokens", type=int, default=2048)
    ap.add_argument("--vision-elastic-mib", type=int, default=1472)
    ap.add_argument("--vision-idle-s", type=int, default=120)
    ap.add_argument("--draft-mode", choices=["screen", "vocab", "none"], default="screen")
    ap.add_argument("--draft-cache-boost", type=float, default=None)
    ap.add_argument("--mtp-cum-scale", type=float, default=None)
    ap.add_argument("--leviathan", choices=["auto", "on", "off"], default="auto", help="Exact Leviathan lossless rejection sampling for temperature > 0 (default auto: on for swift)")
    ap.add_argument("--no-stochastic-mtp", action="store_true", help="Use one-hot MTP drafting instead of stochastic top-16 under --leviathan")
    ap.add_argument("--draw-temp", type=float, default=None, help="Draft draw temperature scale under --leviathan (default 1.2 for swift, 0.4 otherwise)")
    ap.add_argument("--snap-dtype", choices=["f32", "bf16", "fp16"], default="bf16")
    ap.add_argument("--dense-requant", choices=["off", "q5_k", "q4_k", "q5_k+head", "q4_k+head"], default="off")
    ap.add_argument("--ple-cache-rows", type=int, default=4194304)
    ap.add_argument("--ple-threads", type=int, default=8)
    ap.add_argument("--no-ple-ahead", action="store_true")
    ap.add_argument("--no-mtp", action="store_true")
    ap.add_argument("--no-ple-direct", action="store_true")
    ap.add_argument("--reasoning-loop-recovery", choices=["wrap", "recover", "stop", "off"], default="wrap")
    ap.add_argument("--reasoning-budget", type=int, default=0)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    if args.reasoning_budget < 0:
        ap.error("--reasoning-budget must be 0 or more")

    preset = MODEL_PRESETS[args.model_preset]
    model_abs = ROOT / preset["model_rel"]
    mtp_abs = (ROOT / preset["mtp_rel"]) if preset["mtp_rel"] else None
    mmproj_abs = ROOT / MMPROJ_REL
    draft_vocab_abs = ROOT / DRAFT_VOCAB_REL
    draft_boost = preset["default_boost"] if args.draft_cache_boost is None else args.draft_cache_boost
    mtp_cum_scale = preset["default_cum_scale"] if args.mtp_cum_scale is None else args.mtp_cum_scale

    if not EXE_POLY.exists():
        print(f"[错误] 缺少 PolyStrata 推理引擎: {EXE_POLY}", flush=True)
        return 1
    if not model_abs.exists():
        print(f"[错误] 缺少主模型文件: {model_abs}", flush=True)
        return 1

    res = get_system_resources()
    tok_dir = ensure_tokenizer(model_abs, preset["pack_dir"])
    ensure_profile(preset["profile_rel"])

    (ROOT / preset["conv_disk_rel"]).mkdir(parents=True, exist_ok=True)
    (ROOT / preset["shared_prefix_rel"]).mkdir(parents=True, exist_ok=True)
    (ROOT / "logs").mkdir(parents=True, exist_ok=True)

    has_ext_mtp = mtp_abs is not None and mtp_abs.exists() and not args.no_mtp
    has_builtin_mtp = mtp_abs is None and not args.no_mtp
    has_mtp = has_ext_mtp or has_builtin_mtp
    has_vision = EXE_VISION.exists() and mmproj_abs.exists() and args.vision != "off"

    engine_args = build_engine_args(
        model_preset=args.model_preset,
        ctx=args.ctx,
        kv=args.kv,
        kv_block_cache=args.kv_block_cache,
        vram_reserve_mib=args.vram_reserve_mib,
        threads=args.threads,
        snap_dtype=args.snap_dtype,
        dense_requant=args.dense_requant,
        ple_direct=not args.no_ple_direct,
        has_mtp=has_mtp,
        draft_mode=args.draft_mode,
        draft_cache_boost=draft_boost,
        has_draft_vocab=draft_vocab_abs.exists(),
        leviathan=args.leviathan,
        no_stochastic_mtp=args.no_stochastic_mtp,
        draw_temp=args.draw_temp,
        conv_cache_mib=args.conv_cache_mib,
        disk_cache_gib=args.disk_cache_gib,
        park_checkpoints=args.park_checkpoints,
        shared_prefix_mib=args.shared_prefix_mib,
        no_shared_prefix_disk=args.no_shared_prefix_disk,
        parallel=args.parallel,
    )
    cfg = build_server_config(
        engine_args=engine_args,
        model_preset=args.model_preset,
        tok_dir=tok_dir,
        port=args.port,
        host=args.host,
        reasoning_loop_recovery=args.reasoning_loop_recovery,
        reasoning_budget=args.reasoning_budget,
        parallel=args.parallel,
        has_vision=has_vision,
        vision_mode=args.vision,
        threads=args.threads,
        vision_max_tokens=args.vision_max_tokens,
        vision_elastic_mib=args.vision_elastic_mib,
        vision_idle_s=args.vision_idle_s,
    )

    print(f"=== PolyStrata + {preset['label']} 调度计划 ===")
    print(f"  当前可用显存 / 内存 : {res['vram_free_mib']} MiB / {res['ram_avail_gib']} GiB (总内存 {res['ram_total_gib']} GiB)")
    print(f"  推理引擎 / 底座模型 : PolyStrata v0.2.20-poly.16 | {preset['model_rel']}")
    print(f"  上下文 / KV / 并发  : {args.ctx} tokens / {args.kv} | snap={args.snap_dtype} | dense_req={args.dense_requant} | parallel={args.parallel}")
    print(f"  显存池与 PLE 策略   : --vram-pool --vram-reserve-mib {args.vram_reserve_mib} | PLE_THREADS={args.ple_threads} | MTP_CUM_SCALE={mtp_cum_scale:g}")
    print(f"  对外接口 (无代理直连): http://{args.host}:{args.port} (OpenAI /v1 + Anthropic /v1/messages + 监控看板)")

    if args.dry_run:
        print("\n[DRY-RUN] Engine args:", " ".join(engine_args))
        return 0

    CFG_PATH.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")
    env = build_launch_env(
        os.environ,
        term_dir=str(TERM_DIR),
        ram_keep_gib=args.ram_keep_gib,
        ple_direct=not args.no_ple_direct,
        ple_ahead=not args.no_ple_ahead,
        ple_cache_rows=args.ple_cache_rows,
        ple_threads=args.ple_threads,
        has_mtp=has_mtp,
        mtp_cum_scale=mtp_cum_scale,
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
