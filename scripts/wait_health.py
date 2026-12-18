"""Health-check and startup wait helper for 一键启动服务.bat (supports PolyStrata & legacy llama.cpp)."""
from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.request

OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def is_healthy(url: str) -> bool:
    try:
        with OPENER.open(f"{url}/health", timeout=2) as r:
            if r.status != 200:
                return False
            raw = r.read().decode("utf-8", errors="replace").strip()
            if not raw:
                return True
            try:
                obj = json.loads(raw)
                if obj.get("status") in ("loading", "starting", "error"):
                    return False
                if "ready" in obj:
                    return bool(obj["ready"])
            except Exception:
                pass
            return True
    except Exception:
        return False


def print_runtime_summary(url: str) -> None:
    # 1. Try PolyStrata /props first
    try:
        with OPENER.open(f"{url}/props", timeout=4) as r:
            props = json.loads(r.read().decode("utf-8"))
        dgs = props.get("default_generation_settings") or {}
        n_ctx = dgs.get("n_ctx") or props.get("n_ctx") or 524288
        total_slots = props.get("total_slots", 1)
        slot_str = "单通道主力" if int(total_slots or 1) <= 1 else f"{total_slots} 槽并行"
        mod = props.get("modalities") or {}
        has_vis = mod.get("vision", True)
        print(
            f"  实时规格     : PolyStrata Q4_K_M | 上下文 {n_ctx} | {slot_str} | "
            f"全显存 NVFP4 KV + 异步 PLE 预取 + 全 248K 草稿粗筛 | 图像={has_vis} | 原生 Anthropic/OpenAI",
            flush=True,
        )
        return
    except Exception:
        pass
    # 2. Fallback to legacy cache_proxy /agent/config
    try:
        with OPENER.open(f"{url}/agent/config", timeout=5) as r:
            cfg = json.loads(r.read().decode("utf-8"))
        rt = cfg.get("runtime") or {}
        np_val = int(rt.get("n_parallel", 1) or 1)
        slot_str = "单通道" if np_val == 1 else f"蜂群 {np_val} 槽"
        print(
            f"  实时规格     : 上下文 {rt.get('n_ctx', 204800)} | {slot_str} | "
            f"内存缓存上限 {rt.get('cram_mib', 2048)} MiB | 检查点 {rt.get('ctx_checkpoints', 6)} | "
            f"图像={rt.get('has_vision')} 视频={rt.get('has_video')}",
            flush=True,
        )
    except Exception:
        pass


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://127.0.0.1:8090")
    ap.add_argument("--check-only", action="store_true")
    ap.add_argument("--summary-only", action="store_true")
    ap.add_argument("--timeout", type=int, default=180)
    args = ap.parse_args()
    base = args.url.rstrip("/")

    if args.check_only:
        return 0 if is_healthy(base) else 1
    if args.summary_only:
        print_runtime_summary(base)
        return 0

    t0 = time.time()
    for sec in range(1, args.timeout + 1):
        if is_healthy(base):
            print(f"      服务已就绪！（耗时 {time.time() - t0:.1f} 秒）", flush=True)
            return 0
        if sec % 5 == 0:
            print(f"      仍在加载 Q4_K_M 模型与热点专家到显存中... ({sec}s)", flush=True)
        time.sleep(1.0)
    print(f"[错误] 等待 {args.timeout} 秒超时，请查看最小化窗口或 logs\\polystrata_engine.log 排查原因。", flush=True)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
