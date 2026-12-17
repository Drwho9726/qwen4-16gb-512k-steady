"""Multi-thread, resumable, SHA256-verified downloader for dealignai/Qwen4-35B-A3B-UNCENSORED-GGUF (Q4_K_M + 12-07 MTP + BF16 mmproj).

Uses requests.Session (safe for Hugging Face Xet Storage CDN) and automatically normalizes
trailing singleton dims (e.g. [2048,256,1,1] -> [2048,256]) in the MTP GGUF header for PolyStrata compatibility.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import struct
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests

REPO = "dealignai/Qwen4-35B-A3B-UNCENSORED-GGUF"
FILES = {
    "main": (
        "Qwen4-35B-A3B-Q4_K_M.gguf",
        "dealignai-Qwen4-35B-A3B-Q4_K_M.gguf",
        37449203072,
        "a7254fdeb94baa5f4f89c28f4c818b27c8042d0fde027da1795ff01ed7f2b42a",
    ),
    "mtp_q4": (
        "mtp-Qwen4-35B-A3B-Q4_K_M.gguf",
        "dealignai-mtp-Qwen4-35B-A3B-Q4_K_M.gguf",
        1300972000,
        "29bf7d9371629b611db953225fba8f4f03c103fe6326771c6506fa02766a1d3c",
    ),
    "mmproj": (
        "mmproj-Qwen4-35B-A3B-BF16.gguf",
        "mmproj-Qwen4-35B-A3B-BF16.gguf",
        902822208,
        "3b6819118ca85176938c9ef68422de0018379ba24db240fc05e6c36989742cbe",
    ),
}
CHUNK_SIZE = 16 * 1024 * 1024  # 16 MiB chunks


def make_session(proxy: str | None) -> requests.Session:
    s = requests.Session()
    if proxy and proxy.lower() not in ("none", "system"):
        p = proxy if "://" in proxy else f"http://{proxy}"
        s.proxies.update({"http": p, "https": p})
    elif proxy and proxy.lower() == "none":
        s.trust_env = False
    s.headers.update({"User-Agent": "Mozilla/5.0"})
    adapter = requests.adapters.HTTPAdapter(pool_connections=32, pool_maxsize=32)
    s.mount("http://", adapter)
    s.mount("https://", adapter)
    return s


def resolve_cdn(sess: requests.Session, url: str) -> tuple[str, int]:
    for attempt in range(10):
        try:
            r = sess.head(url, allow_redirects=True, timeout=30)
            r.raise_for_status()
            return r.url, int(r.headers.get("Content-Length") or 0)
        except Exception as exc:
            print(f"[WARN] HEAD attempt {attempt + 1} failed: {exc}", flush=True)
            time.sleep(min(10.0, 1.0 * (attempt + 1)))
    raise RuntimeError(f"Failed to resolve {url}")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            buf = f.read(16 * 1024 * 1024)
            if not buf:
                break
            h.update(buf)
    return h.hexdigest()


def squeeze_mtp_header(path: Path) -> None:
    """Losslessly strip trailing singleton (==1) dims from MTP GGUF tensor descriptors for PolyStrata."""
    with open(path, "rb") as f:
        if f.read(4) != b"GGUF":
            return
        _ver, n_t, n_kv = struct.unpack("<IQQ", f.read(20))

        def rstr():
            return f.read(struct.unpack("<Q", f.read(8))[0])

        alignment = 32

        def read_val(t):
            if t in (0, 1, 7):
                return f.read(1)
            if t in (2, 3):
                return f.read(2)
            if t in (4, 5, 6):
                return f.read(4)
            if t in (10, 11, 12):
                return f.read(8)
            if t == 8:
                n = struct.unpack("<Q", f.read(8))[0]
                return struct.pack("<Q", n) + f.read(n)
            if t == 9:
                et, cnt = struct.unpack("<IQ", f.read(12))
                return b"".join([struct.pack("<IQ", et, cnt)] + [read_val(et) for _ in range(cnt)])
            raise ValueError(f"Unknown GGUF type {t}")

        for _ in range(n_kv):
            k = rstr()
            vt = struct.unpack("<I", f.read(4))[0]
            raw_v = read_val(vt)
            if k == b"general.alignment" and vt == 4:
                alignment = struct.unpack("<I", raw_v)[0]
        kv_end = f.tell()
        f.seek(0)
        prefix = f.read(kv_end)

        needs_fix = False
        tensors = []
        for _ in range(n_t):
            nb = rstr()
            nd = struct.unpack("<I", f.read(4))[0]
            dims = list(struct.unpack(f"<{nd}Q", f.read(8 * nd)))
            tt, off = struct.unpack("<IQ", f.read(12))
            orig_len = len(dims)
            while len(dims) > 1 and dims[-1] == 1:
                dims.pop()
            if len(dims) != orig_len:
                needs_fix = True
            tensors.append((nb, dims, tt, off))
        if not needs_fix:
            return

        old_data_off = (f.tell() + alignment - 1) // alignment * alignment
        f.seek(0, os.SEEK_END)
        data_len = f.tell() - old_data_off

        out_hdr = bytearray(prefix)
        for nb, dims, tt, off in tensors:
            out_hdr += struct.pack("<Q", len(nb)) + nb
            out_hdr += struct.pack("<I", len(dims))
            out_hdr += struct.pack(f"<{len(dims)}Q", *dims)
            out_hdr += struct.pack("<IQ", tt, off)
        out_hdr += b"\x00" * ((-len(out_hdr)) % alignment)

        tmp = Path(str(path) + ".squeezed")
        f.seek(old_data_off)
        with open(tmp, "wb") as out:
            out.write(out_hdr)
            rem = data_len
            while rem > 0:
                chunk = f.read(min(16 * 1024 * 1024, rem))
                out.write(chunk)
                rem -= len(chunk)
    os.replace(tmp, path)
    print(f"[PATCH] Normalized trailing singleton dims in {path.name} for PolyStrata compatibility", flush=True)


def download_resumable(
    url: str,
    dest: Path,
    expected_size: int,
    expected_sha: str,
    workers: int = 16,
    proxy: str | None = "system",
    squeeze_dims: bool = False,
) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        sz = dest.stat().st_size
        if sz == expected_size or (squeeze_dims and abs(sz - expected_size) <= 4096):
            print(f"[SKIP] Already complete: {dest.name} ({sz:,} bytes)", flush=True)
            if squeeze_dims:
                squeeze_mtp_header(dest)
            return
        raise RuntimeError(f"Existing file size mismatch at {dest}; remove or rename it before retrying.")

    sess = make_session(proxy)
    part_path = Path(str(dest) + ".part")
    state_path = Path(str(dest) + ".state.json")

    cdn_state = {"url": "", "ts": 0.0}
    cdn_lock = threading.Lock()
    file_lock = threading.Lock()

    def get_cdn(force: bool = False) -> str:
        with cdn_lock:
            if force or not cdn_state["url"] or (time.time() - cdn_state["ts"] > 900):
                resolved, total = resolve_cdn(sess, url)
                if total and total != expected_size:
                    raise RuntimeError(f"Remote size {total} != expected {expected_size}")
                cdn_state["url"] = resolved
                cdn_state["ts"] = time.time()
            return cdn_state["url"]

    get_cdn(force=True)
    ranges = [
        (i, i * CHUNK_SIZE, min((i + 1) * CHUNK_SIZE - 1, expected_size - 1))
        for i in range((expected_size + CHUNK_SIZE - 1) // CHUNK_SIZE)
    ]

    done_chunks: set[int] = set()
    if part_path.exists() and state_path.exists():
        try:
            meta = json.loads(state_path.read_text(encoding="utf-8"))
            if meta.get("expected_size") == expected_size and meta.get("chunk_size") == CHUNK_SIZE:
                done_chunks = set(meta.get("done", []))
                print(f"[RESUME] {dest.name}: {len(done_chunks)}/{len(ranges)} chunks done", flush=True)
        except Exception:
            done_chunks = set()

    if not part_path.exists() or part_path.stat().st_size != expected_size:
        if not done_chunks:
            print(f"[ALLOC] Pre-allocating {expected_size / 1024**3:.2f} GiB -> {part_path}", flush=True)
            with open(part_path, "wb") as f:
                f.seek(expected_size - 1)
                f.write(b"\0")

    pending = [it for it in ranges if it[0] not in done_chunks]
    already = sum(e - s + 1 for i, s, e in ranges if i in done_chunks)
    prog = {"new": 0, "total": already}
    t0 = time.time()
    last_log = t0

    def save_state() -> None:
        tmp = Path(str(state_path) + ".tmp")
        tmp.write_text(json.dumps({"expected_size": expected_size, "chunk_size": CHUNK_SIZE, "done": sorted(done_chunks)}), encoding="utf-8")
        os.replace(tmp, state_path)

    def worker(item: tuple[int, int, int]) -> None:
        nonlocal last_log
        idx, s, e = item
        exp_len = e - s + 1
        force_ref = False
        wsess = make_session(proxy)
        for attempt in range(12):
            try:
                cu = get_cdn(force=force_ref)
                force_ref = False
                resp = wsess.get(cu, headers={"Range": f"bytes={s}-{e}"}, timeout=(20, 90))
                if resp.status_code in (401, 403, 404, 410, 502, 503):
                    force_ref = True
                    raise RuntimeError(f"HTTP {resp.status_code}")
                resp.raise_for_status()
                buf = resp.content
                if len(buf) != exp_len:
                    raise RuntimeError(f"Short read {len(buf)} != {exp_len}")
                with file_lock:
                    with open(part_path, "r+b") as f:
                        f.seek(s)
                        f.write(buf)
                    done_chunks.add(idx)
                    prog["new"] += exp_len
                    prog["total"] += exp_len
                    if len(done_chunks) % 8 == 0 or len(done_chunks) == len(ranges):
                        save_state()
                    now = time.time()
                    if now - last_log >= 10.0 or len(done_chunks) == len(ranges):
                        dt = max(0.1, now - t0)
                        spd = prog["new"] / dt / (1024**2)
                        pct = prog["total"] * 100.0 / expected_size
                        eta = (expected_size - prog["total"]) / max(1.0, prog["new"] / dt)
                        print(f"[DL] {dest.name}: {pct:5.1f}% ({prog['total']/1024**3:.2f}/{expected_size/1024**3:.2f} GiB) | {spd:.1f} MiB/s | ETA {eta:.0f}s", flush=True)
                        last_log = now
                return
            except Exception as exc:
                if attempt == 11:
                    raise RuntimeError(f"Chunk {idx} failed after 12 retries: {exc}") from exc
                time.sleep(min(8.0, 0.8 * (attempt + 1)))

    if pending:
        with ThreadPoolExecutor(max_workers=workers) as ex:
            for ft in [ex.submit(worker, it) for it in pending]:
                ft.result()

    if len(done_chunks) != len(ranges):
        raise RuntimeError(f"Incomplete download: {len(done_chunks)}/{len(ranges)}")

    print(f"[VERIFY] Computing SHA256 for {dest.name}...", flush=True)
    got_sha = sha256_file(part_path)
    if got_sha != expected_sha:
        raise RuntimeError(f"SHA256 mismatch for {dest.name}: got {got_sha}, expected {expected_sha}")
    os.replace(part_path, dest)
    if state_path.exists():
        state_path.unlink()
    if squeeze_dims:
        squeeze_mtp_header(dest)
    print(f"[OK] Verified & saved: {dest.name} (sha256={got_sha[:16]}...)", flush=True)


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
    ap = argparse.ArgumentParser(description="Download dealignai/Qwen4-35B-A3B-UNCENSORED-GGUF (Q4_K_M + MTP + mmproj)")
    ap.add_argument("--dest-dir", default=str(Path(__file__).resolve().parent.parent / "models"))
    ap.add_argument("--workers", type=int, default=16)
    ap.add_argument(
        "--proxy",
        default="system",
        help="Proxy URL (e.g. http://127.0.0.1:7890), 'system' (default), or 'none'",
    )
    ap.add_argument("--mirror", action="store_true", help="Use https://hf-mirror.com instead of huggingface.co")
    ap.add_argument("--with-mmproj", action="store_true", default=True, help="Include BF16 vision projector (default on)")
    ap.add_argument("--no-mmproj", action="store_true", help="Skip downloading vision projector")
    args = ap.parse_args()

    host = "https://hf-mirror.com" if args.mirror else "https://huggingface.co"
    dest_dir = Path(args.dest_dir)
    keys = ["main", "mtp_q4"]
    if not args.no_mmproj:
        keys.append("mmproj")

    for k in keys:
        remote_name, local_name, sz, sha = FILES[k]
        url = f"{host}/{REPO}/resolve/main/{remote_name}"
        download_resumable(
            url,
            dest_dir / local_name,
            sz,
            sha,
            workers=args.workers,
            proxy=args.proxy,
            squeeze_dims=(k == "mtp_q4"),
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
