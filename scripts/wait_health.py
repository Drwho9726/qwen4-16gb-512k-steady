"""Health-check and startup wait helper for 一键启动服务.bat (bypasses system proxy)."""
import argparse
import json
import sys
import time
import urllib.request

OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def is_healthy(url: str) -> bool:
    try:
        with OPENER.open(f"{url}/health", timeout=2) as r:
            return r.status == 200
    except Exception:
        return False


def print_runtime_summary(url: str) -> None:
    try:
        with OPENER.open(f"{url}/agent/config", timeout=5) as r:
            cfg = json.loads(r.read().decode("utf-8"))
        rt = cfg.get("runtime") or {}
        print(
            f"  实时规格     : 上下文 {rt.get('n_ctx', 204800)} | 蜂群 {rt.get('n_parallel', 3)} 槽 | "
            f"内存缓存上限 {rt.get('cram_mib', 2048)} MiB | 检查点 {rt.get('ctx_checkpoints', 6)} | "
            f"图像={rt.get('has_vision')} 视频={rt.get('has_video')}",
            flush=True,
        )
    except Exception:
        pass


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(line_buffering=True)
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://127.0.0.1:8090")
    ap.add_argument("--check-only", action="store_true")
    ap.add_argument("--summary-only", action="store_true")
    ap.add_argument("--timeout", type=int, default=120)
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
            print(f"      仍在加载模型到显存中... ({sec}s)", flush=True)
        time.sleep(1.0)
    print(f"[错误] 等待 {args.timeout} 秒超时，请查看最小化窗口或 logs\\llama_server_smart.log 排查原因。", flush=True)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
