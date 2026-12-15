"""Multi-thread, resumable, LFS-refresh-safe downloader for heabsy/Qwen4-35B-A3B-Uncensored-GGUF."""
import argparse
import json
import os
import sys
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

REPO = "heabsy/Qwen4-35B-A3B-Uncensored-GGUF"
FILES = {
    "main": ("Qwen4-35B-A3B-Uncensored-HC-IQ3_S.gguf", 23378656160),
    "mmproj": ("mmproj-Qwen4-35B-A3B-Uncensored-F16.gguf", 899283648),
    "mtp_q8": ("mtp-Qwen4-35B-A3B-Uncensored-Q8_0.gguf", 2006806752),
}

CHUNK_SIZE = 8 * 1024 * 1024  # 8 MiB chunks


def build_opener(proxy: str | None) -> urllib.request.OpenerDirector:
    if proxy is None or proxy.lower() == "system":
        return urllib.request.build_opener()
    if proxy == "" or proxy.lower() == "none":
        return urllib.request.build_opener(urllib.request.ProxyHandler({}))
    p = proxy if "://" in proxy else f"http://{proxy}"
    return urllib.request.build_opener(urllib.request.ProxyHandler({"http": p, "https": p}))


def resolve_cdn(opener: urllib.request.OpenerDirector, url: str) -> tuple[str, int]:
    """Resolve Hugging Face redirect to signed CDN URL with retries."""
    for attempt in range(10):
        try:
            req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "Mozilla/5.0"})
            with opener.open(req, timeout=25) as r:
                total = int(r.headers.get("Content-Length") or 0)
                return r.geturl(), total
        except Exception as exc:
            print(f"[WARN] HEAD resolve attempt {attempt + 1} failed: {exc}", flush=True)
            time.sleep(min(8.0, 1.0 * (attempt + 1)))
    raise RuntimeError(f"Failed to resolve {url}")


def download_resumable(
    url: str,
    dest: str,
    expected_size: int,
    workers: int = 24,
    proxy: str | None = "system",
) -> None:
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    if os.path.exists(dest):
        if os.path.getsize(dest) == expected_size:
            print(f"[SKIP] Already complete: {dest} ({expected_size} bytes)")
            return
        raise RuntimeError(f"Existing file size mismatch at {dest}; remove or rename it before retrying.")

    opener = build_opener(proxy)
    part_path = dest + ".part"
    state_path = dest + ".state.json"

    cdn_state = {"url": "", "ts": 0.0}
    cdn_lock = threading.Lock()
    file_lock = threading.Lock()

    def get_cdn_url(force: bool = False) -> str:
        with cdn_lock:
            if force or not cdn_state["url"] or (time.time() - cdn_state["ts"] > 1200):
                resolved, total = resolve_cdn(opener, url)
                if total and total != expected_size:
                    raise RuntimeError(f"Remote size {total} != expected {expected_size}")
                cdn_state["url"] = resolved
                cdn_state["ts"] = time.time()
            return cdn_state["url"]

    get_cdn_url(force=True)

    ranges = [
        (i, i * CHUNK_SIZE, min((i + 1) * CHUNK_SIZE - 1, expected_size - 1))
        for i in range((expected_size + CHUNK_SIZE - 1) // CHUNK_SIZE)
    ]

    done_chunks: set[int] = set()
    if os.path.exists(part_path) and os.path.exists(state_path):
        try:
            with open(state_path, "r", encoding="utf-8") as sf:
                meta = json.load(sf)
            if meta.get("expected_size") == expected_size and meta.get("chunk_size") == CHUNK_SIZE:
                done_chunks = set(meta.get("done", []))
                print(f"[RESUME] {os.path.basename(dest)}: {len(done_chunks)}/{len(ranges)} chunks already done", flush=True)
        except Exception:
            done_chunks = set()

    if not os.path.exists(part_path) or os.path.getsize(part_path) != expected_size:
        if not done_chunks:
            print(f"[ALLOC] Pre-allocating {expected_size / (1024**3):.2f} GiB -> {part_path}", flush=True)
            with open(part_path, "wb") as f:
                f.seek(expected_size - 1)
                f.write(b"\0")

    pending = [item for item in ranges if item[0] not in done_chunks]
    already_bytes = sum(e - s + 1 for idx, s, e in ranges if idx in done_chunks)
    progress = {"new_bytes": 0, "total_bytes": already_bytes}
    t0 = time.time()
    last_log = t0

    def save_state() -> None:
        tmp_s = state_path + ".tmp"
        with open(tmp_s, "w", encoding="utf-8") as sf:
            json.dump({"expected_size": expected_size, "chunk_size": CHUNK_SIZE, "done": sorted(done_chunks)}, sf)
        os.replace(tmp_s, state_path)

    def worker(item: tuple[int, int, int]) -> None:
        idx, s, e = item
        exp_len = e - s + 1
        force_refresh = False
        for attempt in range(12):
            try:
                cur_url = get_cdn_url(force=force_refresh)
                force_refresh = False
                req = urllib.request.Request(cur_url, headers={"User-Agent": "Mozilla/5.0", "Range": f"bytes={s}-{e}"})
                with opener.open(req, timeout=45) as resp:
                    if resp.status not in (200, 206):
                        raise RuntimeError(f"Unexpected HTTP {resp.status}")
                    buf = resp.read()
                if len(buf) != exp_len:
                    raise RuntimeError(f"Short read {len(buf)} != {exp_len}")
                with file_lock:
                    with open(part_path, "r+b") as pf:
                        pf.seek(s)
                        pf.write(buf)
                    done_chunks.add(idx)
                    progress["new_bytes"] += exp_len
                    progress["total_bytes"] += exp_len
                    if len(done_chunks) % 12 == 0 or progress["total_bytes"] >= expected_size:
                        save_state()
                return
            except urllib.error.HTTPError as he:
                if he.code in (401, 403):
                    force_refresh = True
                time.sleep(min(10.0, 0.8 * (attempt + 1)))
            except Exception:
                time.sleep(min(10.0, 0.8 * (attempt + 1)))
        raise RuntimeError(f"Failed chunk {idx} ({s}-{e}) after 12 attempts")

    print(
        f"[START] {os.path.basename(dest)} ({expected_size / (1024**3):.2f} GiB) | "
        f"workers={workers} | proxy={proxy}",
        flush=True,
    )
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futures = [ex.submit(worker, it) for it in pending]
        while any(not f.done() for f in futures):
            time.sleep(2.0)
            now = time.time()
            if now - last_log >= 5.0:
                with file_lock:
                    tot = progress["total_bytes"]
                    newb = progress["new_bytes"]
                elapsed = max(0.01, now - t0)
                spd = newb / (1024 * 1024) / elapsed
                pct = tot * 100.0 / expected_size
                eta_min = (expected_size - tot) / max(1.0, newb / elapsed) / 60.0 if newb > 0 else 0.0
                print(
                    f"  {pct:5.1f}% | {tot / (1024**3):5.2f}/{expected_size / (1024**3):5.2f} GiB | "
                    f"{spd:5.2f} MB/s | ETA {eta_min:4.1f} min",
                    flush=True,
                )
                last_log = now
        for f in futures:
            f.result()

    save_state()
    if len(done_chunks) != len(ranges) or os.path.getsize(part_path) != expected_size:
        raise RuntimeError("Incomplete download verification failed.")
    os.replace(part_path, dest)
    if os.path.exists(state_path):
        os.remove(state_path)
    print(f"[DONE] Saved & verified: {dest}", flush=True)


def main() -> int:
    ap = argparse.ArgumentParser()
    default_models_dir = str(Path(__file__).resolve().parent.parent / "models")
    ap.add_argument("--models-dir", default=default_models_dir)
    ap.add_argument("--mirror", action="store_true", help="Use hf-mirror.com instead of huggingface.co")
    ap.add_argument("--workers", type=int, default=24, help="Parallel range download workers (default: 24)")
    ap.add_argument(
        "--proxy",
        default="system",
        help="Proxy URL (e.g. http://127.0.0.1:7890), 'system' (default), or 'none'",
    )
    ap.add_argument("--with-mmproj", action="store_true", help="Also download vision projector (0.9 GB)")
    ap.add_argument("--with-mtp", action="store_true", help="Also download standalone Q8_0 MTP head (2.0 GB)")
    args = ap.parse_args()

    host = "https://hf-mirror.com" if args.mirror else "https://huggingface.co"
    targets = [FILES["main"]]
    if args.with_mmproj:
        targets.append(FILES["mmproj"])
    if args.with_mtp:
        targets.append(FILES["mtp_q8"])

    for fname, expected in targets:
        url = f"{host}/{REPO}/resolve/main/{fname}"
        dest = os.path.join(args.models_dir, fname)
        download_resumable(url, dest, expected, workers=args.workers, proxy=args.proxy)
    return 0


if __name__ == "__main__":
    sys.exit(main())
