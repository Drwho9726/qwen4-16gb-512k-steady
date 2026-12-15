"""Transparent HTTP Caching & Agent-Protocol Gateway for llama-server.

Listens on --listen-port (default 8090), forwards to llama-server on --backend-port (default 8091).
Integrates:
- 10 GiB Heat+Time-Decay Cache Manager (Tier 1 disk KV+DeltaNet slots, Tier 2 0ms response cache)
- Agent Protocol Hardening (OpenAI Chat / Responses / Anthropic Messages): reasoning_effort
  normalization for Qwen4 Jinja safety, tool_calls history & stream chunk integrity,
  stream_options.include_usage, cached_tokens telemetry, schema-isolated cache keys
- Dynamic Input Pipeline: O(1) BLAKE2b media hashing, OpenAI/Responses/Anthropic image & video
  part normalization, and FFmpeg adaptive frame compaction for long/4K videos
- Thread-local persistent keep-alive backend connection pooling for minimal loopback latency
"""
from __future__ import annotations

import argparse
import base64
import collections
import hashlib
import html
import http.client
import http.server
import json
import socket
import subprocess
import tempfile
import threading
import time
import urllib.parse
from pathlib import Path

from cache_manager import DEFAULT_CACHE_DIR, HeatTimeDecayCache

HOP_BY_HOP = {
    "connection",
    "keep-alive",
    "proxy-authenticate",
    "proxy-authorization",
    "te",
    "trailers",
    "transfer-encoding",
    "upgrade",
    "host",
    "accept-encoding",
    "content-length",
}

EFFORT_MAP = {
    "xhigh": "xhigh",
    "high": "high",
    "low": "low",
    "off": "off",
    "minimal": "low",
    "medium": "high",
    "max": "xhigh",
    "none": "off",
}

CORS_ALLOW_HEADERS = (
    "Authorization, Content-Type, X-API-Key, anthropic-version, anthropic-beta, "
    "Cache-Control, X-Cache-Response, X-Dynamic-Video-Frames"
)
CORS_EXPOSE_HEADERS = "X-Cache, X-Dynamic-Media, X-Swarm-Slot, X-Swarm-Queue"


def blake2b_str(s: str) -> str:
    return hashlib.blake2b(s.encode("utf-8", errors="ignore"), digest_size=16).hexdigest()


def sha256_hex(obj) -> str:
    raw = json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _compact_value_for_key(val):
    """Hash oversized data URIs/blobs once via BLAKE2b instead of copying megabytes."""
    if isinstance(val, str):
        if len(val) > 1024 and (val.startswith("data:") or ";base64," in val[:96]):
            return f"__b2b:{blake2b_str(val)}:{len(val)}"
        return val
    if isinstance(val, list):
        return [_compact_value_for_key(x) for x in val]
    if isinstance(val, dict):
        return {k: _compact_value_for_key(v) for k, v in val.items()}
    return val


def norm_messages_for_key(msgs: list[dict], include_reasoning: bool = False) -> tuple[list[dict], int, bool]:
    """Normalize chat messages for deterministic hashing, returning (norm, approx_chars, has_media)."""
    out = []
    approx_chars = 0
    has_media = False
    for m in msgs:
        raw_content = m.get("content")
        if raw_content is None:
            norm_content = ""
        elif isinstance(raw_content, str):
            norm_content = _compact_value_for_key(raw_content)
            approx_chars += len(raw_content)
        elif isinstance(raw_content, list):
            norm_content = _compact_value_for_key(raw_content)
            for part in raw_content:
                if isinstance(part, dict):
                    ptype = str(part.get("type", "")).lower()
                    if any(tag in ptype for tag in ("image", "video", "audio")):
                        has_media = True
                        approx_chars += 512
                    elif "text" in part:
                        approx_chars += len(str(part.get("text") or ""))
                elif isinstance(part, str):
                    approx_chars += len(part)
        else:
            norm_content = _compact_value_for_key(raw_content)
            approx_chars += 64

        item = {"role": m.get("role", ""), "content": norm_content}
        if m.get("name") is not None:
            item["name"] = m["name"]
        if m.get("tool_call_id") is not None:
            item["tool_call_id"] = m["tool_call_id"]
        if m.get("tool_calls"):
            item["tool_calls"] = m["tool_calls"]
            approx_chars += len(json.dumps(m["tool_calls"], ensure_ascii=False))
        if include_reasoning and m.get("reasoning_content"):
            item["reasoning_content"] = m["reasoning_content"]
        out.append(item)
    return out, approx_chars, has_media


def merge_tool_call_deltas(acc: dict[int, dict], deltas: list[dict]) -> None:
    """Merge OpenAI streaming delta.tool_calls chunks into complete tool_calls list."""
    for d in deltas:
        idx = int(d.get("index", 0))
        cur = acc.setdefault(idx, {"id": "", "type": "function", "function": {"name": "", "arguments": ""}})
        if d.get("id"):
            cur["id"] += d["id"]
        if d.get("type"):
            cur["type"] = d["type"]
        fn = d.get("function") or {}
        if fn.get("name"):
            cur["function"]["name"] += fn["name"]
        if fn.get("arguments"):
            cur["function"]["arguments"] += fn["arguments"]


def safe_preview(msg: dict) -> str:
    c = msg.get("content")
    if isinstance(c, str) and c.strip():
        return c.strip()[:80]
    if isinstance(c, list):
        tags = []
        txt = ""
        for p in c:
            if isinstance(p, dict):
                pt = str(p.get("type", ""))
                if pt == "text" and not txt:
                    txt = str(p.get("text") or "").strip()[:60]
                elif pt:
                    tags.append(pt)
        prefix = f"[{'/'.join(tags[:2])}] " if tags else ""
        return (prefix + txt)[:80] or "[multimodal]"
    if msg.get("tool_calls"):
        return json.dumps(msg["tool_calls"], ensure_ascii=False)[:80]
    return json.dumps(c, ensure_ascii=False)[:80] if c is not None else ""


def _extract_msg_text(msg: dict) -> str:
    """Extract normalized plain text from a message for fuzzy prefix-bucket routing."""
    if not isinstance(msg, dict):
        return ""
    c = msg.get("content")
    if isinstance(c, str):
        return c
    if isinstance(c, list):
        parts = []
        for p in c:
            if isinstance(p, dict) and p.get("type") in ("text", "input_text") and isinstance(p.get("text"), str):
                parts.append(p["text"])
            elif isinstance(p, str):
                parts.append(p)
        return "\n".join(parts)
    return ""


def _tool_sort_key(t) -> tuple[str, str, str]:
    if not isinstance(t, dict):
        return ("", "", str(t))
    fn = t.get("function")
    name = (fn.get("name") if isinstance(fn, dict) else None) or t.get("name") or ""
    ttype = str(t.get("type") or "")
    return (str(name), ttype, sha256_hex(t))


def _canonicalize_tools(req_json: dict) -> bool:
    """Sort tools deterministically by tool name so MCP reconnect order jitter never invalidates KV/LCP."""
    tools = req_json.get("tools")
    if not isinstance(tools, list) or len(tools) <= 1:
        return False
    sorted_tools = sorted(tools, key=_tool_sort_key)
    if sorted_tools != tools:
        req_json["tools"] = sorted_tools
        return True
    return False


def _inject_cached_tokens(resp_obj: dict, cached_tok: int, strict_timings: bool = False) -> None:
    if not isinstance(resp_obj, dict):
        return
    timings = resp_obj.get("timings")
    if strict_timings and isinstance(timings, dict) and "cache_n" in timings:
        eff = int(timings.get("cache_n") or 0)
    else:
        timings_cache = int((timings or {}).get("cache_n", 0) or 0) if isinstance(timings, dict) else 0
        eff = timings_cache if timings_cache > 0 else int(cached_tok or 0)
    if eff <= 0:
        return
    usage = resp_obj.setdefault("usage", {})
    if isinstance(usage, dict):
        p_tok = int(usage.get("prompt_tokens", 0) or 0)
        if p_tok > 0:
            eff = min(eff, p_tok)
        details = usage.setdefault("prompt_tokens_details", {})
        if isinstance(details, dict):
            details["cached_tokens"] = max(int(details.get("cached_tokens", 0) or 0), eff)


def _normalize_reasoning_params(req_json: dict) -> bool:
    """Align caller reasoning params with Qwen4 template constraints; returns True if mutated."""
    changed = False
    re_eff = req_json.get("reasoning_effort")
    if isinstance(re_eff, str):
        mapped = EFFORT_MAP.get(re_eff.strip().lower(), "high")
        if mapped != re_eff:
            req_json["reasoning_effort"] = mapped
            changed = True

    ctk = req_json.get("chat_template_kwargs")
    if isinstance(ctk, dict):
        ctk_eff = ctk.get("reasoning_effort")
        if isinstance(ctk_eff, str):
            mapped = EFFORT_MAP.get(ctk_eff.strip().lower(), "high")
            if mapped != ctk_eff:
                ctk["reasoning_effort"] = mapped
                changed = True
        if ctk.get("enable_thinking") is False:
            if req_json.get("reasoning_effort") not in (None, "off"):
                req_json["reasoning_effort"] = "off"
                changed = True
            if ctk.get("reasoning_effort") not in (None, "off"):
                ctk["reasoning_effort"] = "off"
                changed = True

    # OpenAI Responses API reasoning object
    rs_obj = req_json.get("reasoning")
    if isinstance(rs_obj, dict) and isinstance(rs_obj.get("effort"), str):
        mapped = EFFORT_MAP.get(rs_obj["effort"].strip().lower(), "high")
        if mapped != rs_obj["effort"]:
            rs_obj["effort"] = mapped
            changed = True
    return changed


def _compact_video_data_uri(
    data_uri: str,
    ffmpeg_dir: Path | None,
    target_fps: float,
    max_frames: int,
    vid_cache: collections.OrderedDict[str, str],
    vid_lock: threading.Lock,
) -> tuple[str, bool]:
    """Adaptively sample long/4K base64 videos into compact 2fps keyframe streams to protect 200K ctx."""
    if not ffmpeg_dir or not data_uri.startswith("data:video/") or ";base64," not in data_uri[:64]:
        return data_uri, False
    ffmpeg_exe = ffmpeg_dir / "ffmpeg.exe"
    ffprobe_exe = ffmpeg_dir / "ffprobe.exe"
    if not ffmpeg_exe.exists() or not ffprobe_exe.exists():
        return data_uri, False

    header, b64_payload = data_uri.split(";base64,", 1)
    # Skip probing only tiny blobs (< ~6 KB raw)
    if len(b64_payload) < 8_000:
        return data_uri, False

    cache_k = f"{blake2b_str(b64_payload)}:{max_frames}"
    with vid_lock:
        cached = vid_cache.get(cache_k)
        if cached is not None:
            vid_cache.move_to_end(cache_k)
            return cached, cached != data_uri

    try:
        raw_bytes = base64.b64decode(b64_payload, validate=False)
    except Exception:
        return data_uri, False

    with tempfile.TemporaryDirectory(prefix="dvid_") as td:
        in_path = Path(td) / "in.mp4"
        out_path = Path(td) / "out.mp4"
        in_path.write_bytes(raw_bytes)
        try:
            probe_out = subprocess.check_output(
                [
                    str(ffprobe_exe), "-v", "error", "-select_streams", "v:0",
                    "-show_entries", "format=duration:stream=width,height",
                    "-of", "json", str(in_path),
                ],
                timeout=8,
                stderr=subprocess.DEVNULL,
            )
            pinfo = json.loads(probe_out.decode("utf-8", errors="replace"))
            dur = float((pinfo.get("format") or {}).get("duration") or 0.0)
        except Exception:
            return data_uri, False

        est_frames = dur * target_fps
        # Zero-loss-first: leave clips untouched unless frame count genuinely overflows budget or raw size > 50 MiB.
        needs_sample = dur > 0 and (est_frames > max_frames or len(raw_bytes) > 50 * 1024 * 1024)
        if not needs_sample:
            with vid_lock:
                vid_cache[cache_k] = data_uri
                if len(vid_cache) > 16:
                    vid_cache.popitem(last=False)
            return data_uri, False

        n_frames = max(4, min(max_frames, int(round(est_frames)) if est_frames >= 4 else max_frames))
        sample_fps = max(0.05, n_frames / max(0.5, dur))
        # High-fidelity overflow guard: preserve up to 1280px edge & CRF 20 so screen text stays sharp.
        vf = (
            f"fps={sample_fps:.6f},"
            "scale='if(gte(iw,ih),min(1280,iw),-2)':'if(gte(iw,ih),-2,min(1280,ih))',"
            f"setpts=N/({target_fps:.4f}*TB)"
        )
        cmd = [
            str(ffmpeg_exe), "-y", "-i", str(in_path), "-an",
            "-vf", vf, "-r", f"{target_fps:.4f}",
            "-frames:v", str(n_frames),
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
            str(out_path),
        ]
        try:
            subprocess.run(cmd, check=True, timeout=25, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            comp_bytes = out_path.read_bytes()
            if not comp_bytes:
                return data_uri, False
            comp_uri = "data:video/mp4;base64," + base64.b64encode(comp_bytes).decode("ascii")
            with vid_lock:
                vid_cache[cache_k] = comp_uri
                if len(vid_cache) > 16:
                    vid_cache.popitem(last=False)
            return comp_uri, True
        except Exception:
            return data_uri, False


def prepare_agent_and_media_payload(
    req_json: dict,
    path: str,
    ffmpeg_dir: Path | None,
    server_video_fps: float,
    video_max_frames: int,
    vid_cache: collections.OrderedDict[str, str],
    vid_lock: threading.Lock,
) -> tuple[bool, list[str]]:
    """Normalize Agent payloads & multimodal blocks; return (mutated, dynamic_notes)."""
    changed = _normalize_reasoning_params(req_json)
    if _canonicalize_tools(req_json):
        changed = True
    notes: list[str] = []

    if path not in ("/v1/chat/completions", "/chat/completions"):
        return changed, notes

    for msg in req_json.get("messages") or []:
        if not isinstance(msg, dict):
            continue
        # Fix assistant tool_calls history compatibility with strict Qwen4 Jinja dict handling
        if msg.get("role") == "assistant" and msg.get("tool_calls"):
            for i, tc in enumerate(msg["tool_calls"]):
                if not isinstance(tc, dict):
                    continue
                if not tc.get("type"):
                    tc["type"] = "function"
                    changed = True
                if not tc.get("id"):
                    tc["id"] = f"call_{i}"
                    changed = True
                fn = tc.get("function")
                if isinstance(fn, dict) and fn.get("arguments") in ("", None):
                    fn["arguments"] = "{}"
                    changed = True

        content = msg.get("content")
        if not isinstance(content, list):
            continue
        for part in content:
            if not isinstance(part, dict):
                continue
            ptype = part.get("type")
            # Normalize OpenAI-Responses / Anthropic / custom client media part aliases
            if ptype in ("input_image", "image"):
                src = part.get("source")
                raw_u = part.get("image_url") or part.get("url")
                if isinstance(src, dict) and src.get("type") == "base64" and src.get("data"):
                    mt = src.get("media_type") or "image/png"
                    raw_u = f"data:{mt};base64,{src['data']}"
                elif isinstance(src, dict) and src.get("url"):
                    raw_u = src["url"]
                part["type"] = "image_url"
                if isinstance(raw_u, str):
                    part["image_url"] = {"url": raw_u}
                elif isinstance(raw_u, dict):
                    part["image_url"] = raw_u
                part.pop("source", None)
                part.pop("url", None)
                changed = True
            elif ptype == "image_url" and isinstance(part.get("image_url"), str):
                part["image_url"] = {"url": part["image_url"]}
                changed = True
            elif ptype in ("input_video", "video"):
                raw_v = part.get("video_url") or part.get("url")
                part["type"] = "video_url"
                if isinstance(raw_v, str):
                    part["video_url"] = {"url": raw_v}
                elif isinstance(raw_v, dict):
                    part["video_url"] = raw_v
                part.pop("url", None)
                changed = True
            elif ptype == "video_url" and isinstance(part.get("video_url"), str):
                part["video_url"] = {"url": part["video_url"]}
                changed = True

            if part.get("type") == "video_url" and isinstance(part.get("video_url"), dict):
                vurl = part["video_url"].get("url")
                if isinstance(vurl, str) and vurl.startswith("data:video/"):
                    comp, compacted = _compact_video_data_uri(
                        vurl, ffmpeg_dir, server_video_fps, video_max_frames, vid_cache, vid_lock
                    )
                    if compacted:
                        part["video_url"]["url"] = comp
                        changed = True
                        notes.append(f"video<= {video_max_frames}f")
    return changed, notes


class ClientDisconnectedError(Exception):
    """Raised when a queued streaming client closes the socket before obtaining a GPU slot."""


class QueueFullError(Exception):
    """Raised when Swarm admission queue reaches hard max_queue limit (triggers HTTP 429 Retry-After)."""


class SwarmHTTPServer(http.server.ThreadingHTTPServer):
    """High-backlog, TCP_NODELAY multi-threaded HTTP server built to absorb 100+ simultaneous Swarm connects."""
    request_queue_size = 256
    allow_reuse_address = True
    daemon_threads = True

    def process_request(self, request, client_address):
        try:
            request.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        except Exception:
            pass
        super().process_request(request, client_address)


class SlotLease:
    def __init__(
        self,
        slot_id: int,
        prev_kv_key: str | None,
        prev_root_key: str | None = None,
        prev_fuzzy_key: str | None = None,
        waited_s: float = 0.0,
    ):
        self.slot_id = slot_id
        self.prev_kv_key = prev_kv_key
        self.prev_root_key = prev_root_key
        self.prev_fuzzy_key = prev_fuzzy_key
        self.waited_s = waited_s


class SlotPool:
    """Multi-slot Swarm scheduler with exact/root/fuzzy KV affinity, bounded FIFO queue, 429 backpressure & SSE heartbeats."""

    def __init__(self, n_slots: int = 3, max_queue: int = 64):
        self.n_slots = max(1, int(n_slots))
        self.max_queue = max(1, int(max_queue))
        self._cond = threading.Condition()
        self._slots: list[dict] = [
            {"id": i, "busy": False, "saving": False, "kv_key": None, "root_key": None, "fuzzy_key": None, "last_used": 0.0}
            for i in range(self.n_slots)
        ]
        self._waiters: list[int] = []
        self._next_ticket = 0
        self.active_count = 0
        self.waiting_count = 0
        self.peak_concurrent = 0
        self.total_queued = 0
        self.heartbeats_sent = 0
        self.rejected_429 = 0

    def _pick_idle_locked(
        self, preferred_kv_keys: list[str], root_key: str | None = None, fuzzy_key: str | None = None
    ) -> dict | None:
        idle = [s for s in self._slots if not s["busy"]]
        if not idle:
            return None
        # Priority 1: Exact multi-turn conversation key (or historical assistant boundary) already warm in GPU RAM
        for k in preferred_kv_keys:
            for s in idle:
                if s["kv_key"] == k:
                    return s
        # Priority 2: Shared Swarm system+tools root prefix already warm in GPU RAM (0ms disk I/O + ~99% prefill skip)
        if root_key:
            for s in idle:
                if s["root_key"] == root_key:
                    return s
        # Priority 3: Fuzzy system-prefix bucket already warm in GPU RAM (0ms disk I/O + engine token-level LCP)
        if fuzzy_key:
            for s in idle:
                if s["fuzzy_key"] == fuzzy_key:
                    return s
        # Priority 4: Unused empty slot
        empty = [s for s in idle if s["kv_key"] is None and s["root_key"] is None]
        if empty:
            return empty[0]
        # Priority 5: Least-recently-used idle slot
        return min(idle, key=lambda s: s["last_used"])

    def _has_saving_match_locked(self, preferred_kv_keys: list[str]) -> bool:
        if not preferred_kv_keys:
            return False
        pref_set = set(preferred_kv_keys)
        return any(s["busy"] and s["saving"] and s["kv_key"] in pref_set for s in self._slots)

    def mark_saving(
        self, lease: SlotLease, conv_key: str, root_key: str | None = None, fuzzy_key: str | None = None
    ) -> None:
        """Register completed conversation & root/fuzzy key BEFORE flushing HTTP response to prevent Turn-2 race."""
        with self._cond:
            s = self._slots[lease.slot_id]
            s["kv_key"] = conv_key
            if root_key:
                s["root_key"] = root_key
            if fuzzy_key:
                s["fuzzy_key"] = fuzzy_key
            s["saving"] = True

    def try_acquire(
        self,
        preferred_kv_keys: list[str] | None = None,
        root_key: str | None = None,
        fuzzy_key: str | None = None,
    ) -> SlotLease | None:
        pref = preferred_kv_keys or []
        with self._cond:
            deadline = time.monotonic() + 2.5
            while self._has_saving_match_locked(pref):
                rem = deadline - time.monotonic()
                if rem <= 0:
                    break
                self._cond.wait(timeout=min(0.25, rem))
            chosen = self._pick_idle_locked(pref, root_key=root_key, fuzzy_key=fuzzy_key)
            if chosen is None:
                return None
            # Respect FIFO queue fairness when older Swarm requests are already waiting (unless exact match)
            if self._waiters and chosen["kv_key"] not in pref:
                return None
            chosen["busy"] = True
            chosen["saving"] = False
            chosen["last_used"] = time.monotonic()
            self.active_count += 1
            if self.active_count > self.peak_concurrent:
                self.peak_concurrent = self.active_count
            return SlotLease(chosen["id"], chosen["kv_key"], chosen["root_key"], chosen["fuzzy_key"], waited_s=0.0)

    def check_queue_capacity(self) -> bool:
        with self._cond:
            if self.waiting_count >= self.max_queue:
                self.rejected_429 += 1
                return False
            return True

    def acquire(
        self,
        preferred_kv_keys: list[str] | None = None,
        root_key: str | None = None,
        fuzzy_key: str | None = None,
        on_wait_tick=None,
        tick_s: float = 4.0,
    ) -> SlotLease:
        pref = preferred_kv_keys or []
        t0 = time.monotonic()
        with self._cond:
            chosen = self._pick_idle_locked(pref, root_key=root_key, fuzzy_key=fuzzy_key)
            if chosen is not None and (not self._waiters or chosen["kv_key"] in pref):
                chosen["busy"] = True
                chosen["saving"] = False
                chosen["last_used"] = time.monotonic()
                self.active_count += 1
                if self.active_count > self.peak_concurrent:
                    self.peak_concurrent = self.active_count
                return SlotLease(chosen["id"], chosen["kv_key"], chosen["root_key"], chosen["fuzzy_key"], waited_s=0.0)

            if self.waiting_count >= self.max_queue:
                self.rejected_429 += 1
                raise QueueFullError(f"Swarm queue full ({self.waiting_count}/{self.max_queue})")

            self._next_ticket += 1
            my_ticket = self._next_ticket
            self._waiters.append(my_ticket)
            self.waiting_count += 1
            self.total_queued += 1
            last_hb = t0
            try:
                while True:
                    chosen = self._pick_idle_locked(pref, root_key=root_key, fuzzy_key=fuzzy_key)
                    is_head = bool(self._waiters) and self._waiters[0] == my_ticket
                    if chosen is not None and (is_head or (chosen["kv_key"] in pref)):
                        chosen["busy"] = True
                        chosen["saving"] = False
                        chosen["last_used"] = time.monotonic()
                        self.active_count += 1
                        if self.active_count > self.peak_concurrent:
                            self.peak_concurrent = self.active_count
                        return SlotLease(
                            chosen["id"], chosen["kv_key"], chosen["root_key"], chosen["fuzzy_key"], waited_s=time.monotonic() - t0
                        )
                    now = time.monotonic()
                    if on_wait_tick is not None and (now - last_hb) >= tick_s:
                        last_hb = now
                        snap = (self.active_count, self.n_slots, self.waiting_count)
                        self._cond.release()
                        try:
                            on_wait_tick(*snap)
                        except Exception as exc:
                            raise ClientDisconnectedError() from exc
                        finally:
                            self._cond.acquire()
                        self.heartbeats_sent += 1
                        continue
                    wait_for = max(0.05, tick_s - (now - last_hb)) if on_wait_tick is not None else tick_s
                    self._cond.wait(timeout=wait_for)
            finally:
                if my_ticket in self._waiters:
                    self._waiters.remove(my_ticket)
                self.waiting_count = max(0, self.waiting_count - 1)
                self._cond.notify_all()

    def release(
        self,
        lease: SlotLease,
        new_kv_key: str | None,
        new_root_key: str | None = None,
        new_fuzzy_key: str | None = None,
    ) -> None:
        with self._cond:
            s = self._slots[lease.slot_id]
            s["busy"] = False
            s["saving"] = False
            s["kv_key"] = new_kv_key
            s["root_key"] = new_root_key
            s["fuzzy_key"] = new_fuzzy_key
            s["last_used"] = time.monotonic()
            self.active_count = max(0, self.active_count - 1)
            self._cond.notify_all()

    def active_kv_keys(self) -> set[str]:
        with self._cond:
            return {s["kv_key"] for s in self._slots if s["kv_key"]}

    def snapshot(self) -> dict:
        with self._cond:
            return {
                "n_slots": self.n_slots,
                "max_queue": self.max_queue,
                "active": self.active_count,
                "waiting": self.waiting_count,
                "peak_concurrent": self.peak_concurrent,
                "total_queued": self.total_queued,
                "heartbeats_sent": self.heartbeats_sent,
                "rejected_429": self.rejected_429,
                "slots": [
                    {"id": s["id"], "busy": s["busy"], "has_kv": bool(s["kv_key"]), "has_root": bool(s["root_key"])}
                    for s in self._slots
                ],
            }


class GatewayState:
    def __init__(
        self,
        backend_host: str,
        backend_port: int,
        cache: HeatTimeDecayCache,
        ffmpeg_dir: Path | str | None = None,
        video_fps: float = 2.0,
        video_max_frames: int = 96,
        n_slots: int = 3,
        max_queue: int = 64,
        runtime_meta: dict | None = None,
    ):
        self.backend_host = backend_host
        self.backend_port = backend_port
        self.cache = cache
        self.ffmpeg_dir = Path(ffmpeg_dir) if ffmpeg_dir else None
        self.video_fps = float(video_fps)
        self.video_max_frames = int(video_max_frames)
        self.runtime_meta = dict(runtime_meta or {})
        self.slot_pool = SlotPool(n_slots=n_slots, max_queue=max_queue)
        self._save_lock = threading.Lock()
        self._tls = threading.local()
        self.vid_cache: collections.OrderedDict[str, str] = collections.OrderedDict()
        self.vid_lock = threading.Lock()
        # Shared Swarm system+tools root & fuzzy prefix aliases (persisted in cache_index.json across restarts)
        self.shared_prefix_hits = 0
        self.fuzzy_prefix_hits = 0
        self.backtrack_hits = 0
        # Same-session linear ancestry tracker (conv_key -> parent_conv_key) for safe grandparent superseding
        self._lineage_lock = threading.Lock()
        self.kv_parent: dict[str, str] = {}
        self.kv_children: dict[str, set[str]] = {}
        # Single-flight in-flight deterministic request deduplication
        self._inflight_lock = threading.Lock()
        self._inflight_resp: dict[str, threading.Event] = {}
        self.coalesced_hits = 0

    @property
    def prefix_aliases(self) -> dict[str, str]:
        return self.cache.prefix_aliases

    def register_prefix_alias(self, root_key: str | None, conv_key: str) -> None:
        """Pin root_key / fuzzy_key to the SMALLEST valid .bin in cache_index.json so Swarm & reboot restores stay fast."""
        if not root_key or root_key == conv_key:
            return
        self.cache.register_prefix_alias(root_key, conv_key)

    def protected_alias_targets(self) -> set[str]:
        return self.cache.protected_alias_targets()

    def record_lineage_and_prune(self, parent_key: str | None, child_key: str) -> int:
        """Keep lean root alias + immediate parent (for instant edit/regen) + latest turn; supersede older linear ancestors."""
        if not parent_key or parent_key == child_key:
            return 0
        grandparent = None
        with self._lineage_lock:
            self.kv_parent[child_key] = parent_key
            self.kv_children.setdefault(parent_key, set()).add(child_key)
            gp = self.kv_parent.get(parent_key)
            # Only supersede gp if it was a linear chain (no branch fork from gp)
            if gp and gp != parent_key and gp != child_key and len(self.kv_children.get(gp, ())) <= 1:
                grandparent = gp
        if not grandparent:
            return 0
        protected = self.protected_alias_targets() | self.slot_pool.active_kv_keys() | {parent_key, child_key}
        if grandparent in protected:
            return 0
        reclaimed = self.cache.delete(grandparent, reason="superseded")
        if reclaimed > 0:
            with self._lineage_lock:
                self.kv_parent.pop(grandparent, None)
                self.kv_children.pop(grandparent, None)
                if self.kv_parent.get(parent_key) == grandparent:
                    self.kv_parent.pop(parent_key, None)
        return reclaimed

    def resolve_kv_disk_key(self, candidate_key: str) -> tuple[str | None, bool]:
        """Return (backing_disk_key, is_shared_alias) if a valid .bin exists on disk."""
        if self.cache.get_valid(candidate_key) is not None:
            return candidate_key, False
        target = self.cache.resolve_prefix_alias(candidate_key)
        if target is not None:
            return target, True
        return None, False

    def claim_or_join_inflight(self, resp_key: str) -> tuple[bool, threading.Event]:
        with self._inflight_lock:
            ev = self._inflight_resp.get(resp_key)
            if ev is not None:
                return False, ev
            ev = threading.Event()
            self._inflight_resp[resp_key] = ev
            return True, ev

    def finish_inflight(self, resp_key: str, ev: threading.Event) -> None:
        with self._inflight_lock:
            if self._inflight_resp.get(resp_key) is ev:
                del self._inflight_resp[resp_key]
        ev.set()

    def swarm_snapshot(self) -> dict:
        snap = self.slot_pool.snapshot()
        snap["shared_prefix_hits"] = self.shared_prefix_hits
        snap["fuzzy_prefix_hits"] = self.fuzzy_prefix_hits
        snap["backtrack_hits"] = self.backtrack_hits
        snap["coalesced_hits"] = self.coalesced_hits
        snap["prefix_alias_count"] = self.cache.alias_count()
        return snap

    def _get_conn(self, slot: str = "infer") -> http.client.HTTPConnection:
        conns = getattr(self._tls, "conns", None)
        if conns is None:
            conns = {}
            self._tls.conns = conns
        conn = conns.get(slot)
        if conn is None:
            conn = http.client.HTTPConnection(self.backend_host, self.backend_port, timeout=900)
            conns[slot] = conn
        return conn

    def _drop_conn(self, slot: str = "infer") -> None:
        conns = getattr(self._tls, "conns", None)
        if conns and slot in conns:
            try:
                conns[slot].close()
            except Exception:
                pass
            del conns[slot]

    def backend_request(
        self, method: str, path: str, body: bytes | None, headers: dict[str, str], slot: str = "infer"
    ) -> http.client.HTTPResponse:
        for attempt in range(2):
            conn = self._get_conn(slot)
            try:
                conn.request(method, path, body=body, headers=headers)
                return conn.getresponse()
            except (http.client.HTTPException, OSError):
                self._drop_conn(slot)
                if attempt == 1:
                    raise

    def backend_post_json(self, path: str, payload: dict, timeout: float = 30.0) -> tuple[int, dict]:
        body = json.dumps(payload).encode("utf-8")
        headers = {"Content-Type": "application/json", "Content-Length": str(len(body)), "Connection": "keep-alive"}
        try:
            resp = self.backend_request("POST", path, body, headers, slot="ctrl")
            data = resp.read().decode("utf-8", errors="replace")
            try:
                return resp.status, json.loads(data)
            except Exception:
                return resp.status, {"raw": data}
        except Exception:
            self._drop_conn("ctrl")
            raise


def render_stats_html(st: dict) -> str:
    rows = []
    for item in st.get("top_entries", []):
        rows.append(
            "<tr>"
            f"<td><code>{html.escape(item['key'])}</code></td>"
            f"<td>{html.escape(item['kind'])}</td>"
            f"<td>{item['size_mib']:.2f} MiB</td>"
            f"<td>{item['hit_count']}</td>"
            f"<td><b>{item['effective_heat']:.3f}</b> <small>(raw {item['raw_heat']:.2f})</small></td>"
            f"<td>{item['keep_score']:.3f}</td>"
            f"<td>{item['ttl_remaining_hours']:.1f} h</td>"
            f"<td>{item['tokens_saved_unit']}</td>"
            f"<td>{html.escape(item['preview'])}</td>"
            "</tr>"
        )
    m = st["metrics"]
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<title>Qwen4 10GB 热度+时间衰减缓存看板</title>
<style>
  body {{ font-family: system-ui, sans-serif; background: #0f172a; color: #e2e8f0; margin: 24px; }}
  .cards {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(190px, 1fr)); gap: 12px; margin: 16px 0; }}
  .card {{ background: #1e293b; border: 1px solid #334155; border-radius: 10px; padding: 14px; }}
  .val {{ font-size: 1.5rem; font-weight: 700; color: #38bdf8; margin-top: 6px; }}
  table {{ width: 100%; border-collapse: collapse; margin-top: 14px; background: #1e293b; border-radius: 8px; overflow: hidden; }}
  th, td {{ padding: 8px 10px; border-bottom: 1px solid #334155; text-align: left; font-size: 0.88rem; }}
  th {{ background: #0b1220; color: #94a3b8; }}
  a {{ color: #38bdf8; }}
</style>
</head>
<body>
  <h2>本地大模型 10 GiB 热度 × 时间衰减缓存监控 (<a href="/">返回 Llama Chat</a> | <a href="/cache/stats?format=json">JSON</a> | <a href="/agent/config">Agent 接入参数</a>)</h2>
  <p>策略：空间硬上限 <b>{st['max_gib']} GiB</b> · 闲置保存时长 <b>{st['ttl_hours']} 小时</b> · 热度半衰期 <b>{st['half_life_hours']} 小时</b></p>
  <div class="cards">
    <div class="card"><div>已用缓存空间</div><div class="val">{st['used_gib']:.3f} / {st['max_gib']} GiB ({st['utilization_pct']}%)</div></div>
    <div class="card"><div>总命中率</div><div class="val">{st['hit_rate_pct']}%</div></div>
    <div class="card"><div>KV / 响应命中</div><div class="val">{m['kv_hits']} / {m['resp_hits']}</div></div>
    <div class="card"><div>蜂群并发槽位</div><div class="val">{st.get('swarm', {}).get('active', 0)} / {st.get('swarm', {}).get('n_slots', 1)} (排队 {st.get('swarm', {}).get('waiting', 0)}/{st.get('swarm', {}).get('max_queue', 64)})</div></div>
    <div class="card"><div>共享前缀 / 模糊LCP / 回溯 / 合流</div><div class="val">{st.get('swarm', {}).get('shared_prefix_hits', 0)} / {st.get('swarm', {}).get('fuzzy_prefix_hits', 0)} / {st.get('swarm', {}).get('backtrack_hits', 0)} / {st.get('swarm', {}).get('coalesced_hits', 0)}</div></div>
    <div class="card"><div>峰值并发 / 心跳 / 429限流</div><div class="val">{st.get('swarm', {}).get('peak_concurrent', 0)} / {st.get('swarm', {}).get('heartbeats_sent', 0)} / {st.get('swarm', {}).get('rejected_429', 0)}</div></div>
    <div class="card"><div>同会话链式回收</div><div class="val">{m.get('superseded_evictions', 0)} 次 ({m.get('superseded_bytes', 0)/(1024**2):.0f} MiB)</div></div>
    <div class="card"><div>累计节省 Token</div><div class="val">{m['tokens_saved_est']}</div></div>
  </div>
  <table>
    <thead><tr><th>Key</th><th>类型</th><th>体积</th><th>命中次数</th><th>当前衰减热度</th><th>保留综合分</th><th>剩余时长</th><th>单次省Token</th><th>内容摘要</th></tr></thead>
    <tbody>{''.join(rows) or '<tr><td colspan="9">暂无缓存条目，开始对话后将自动写入。</td></tr>'}</tbody>
  </table>
</body>
</html>"""


def make_handler(state: GatewayState):
    class ProxyHandler(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, format, *args):
            return

        def _send_json(self, code: int, data: dict, extra_headers: dict | None = None) -> None:
            raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Headers", CORS_ALLOW_HEADERS)
            self.send_header("Access-Control-Expose-Headers", CORS_EXPOSE_HEADERS)
            self.send_header("Content-Length", str(len(raw)))
            if extra_headers:
                for k, v in extra_headers.items():
                    self.send_header(k, v)
            self.end_headers()
            self.wfile.write(raw)
            self.wfile.flush()

        def _send_cached_sse(
            self,
            resp_obj: dict,
            x_cache: str,
            include_usage: bool = False,
            dyn_hdr: str | None = None,
        ) -> None:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Headers", CORS_ALLOW_HEADERS)
            self.send_header("Access-Control-Expose-Headers", CORS_EXPOSE_HEADERS)
            self.send_header("Connection", "close")
            self.send_header("X-Cache", x_cache)
            if dyn_hdr:
                self.send_header("X-Dynamic-Media", dyn_hdr)
            self.end_headers()

            choice = (resp_obj.get("choices") or [{}])[0]
            msg = choice.get("message", {})
            delta = {}
            if msg.get("reasoning_content"):
                delta["reasoning_content"] = msg["reasoning_content"]
            if msg.get("content"):
                delta["content"] = msg["content"]
            if msg.get("tool_calls"):
                delta["tool_calls"] = [
                    {"index": idx, **tc} for idx, tc in enumerate(msg["tool_calls"])
                ]
            usage_obj = dict(resp_obj.get("usage") or {})
            prompt_tok = int(usage_obj.get("prompt_tokens", 0) or 0)
            if prompt_tok > 0:
                usage_obj.setdefault("prompt_tokens_details", {})["cached_tokens"] = prompt_tok

            chunk1 = {
                "id": resp_obj.get("id", "cached"),
                "object": "chat.completion.chunk",
                "created": int(time.time()),
                "model": resp_obj.get("model", "cached"),
                "choices": [{"index": 0, "delta": {"role": "assistant", **delta}, "finish_reason": None}],
            }
            chunk2 = {
                "id": resp_obj.get("id", "cached"),
                "object": "chat.completion.chunk",
                "created": int(time.time()),
                "model": resp_obj.get("model", "cached"),
                "choices": [{"index": 0, "delta": {}, "finish_reason": choice.get("finish_reason", "stop")}],
                "timings": resp_obj.get("timings", {}),
            }
            chunks = [chunk1, chunk2]
            if include_usage:
                chunks.append({
                    "id": resp_obj.get("id", "cached"),
                    "object": "chat.completion.chunk",
                    "created": int(time.time()),
                    "model": resp_obj.get("model", "cached"),
                    "choices": [],
                    "usage": usage_obj,
                })
            else:
                chunk2["usage"] = usage_obj

            for c in chunks:
                self.wfile.write(f"data: {json.dumps(c, ensure_ascii=False)}\n\n".encode("utf-8"))
            self.wfile.write(b"data: [DONE]\n\n")
            self.wfile.flush()

        def _passthrough(self, method: str, body: bytes | None = None, extra_headers: dict | None = None) -> None:
            fwd_headers = {k: v for k, v in self.headers.items() if k.lower() not in HOP_BY_HOP}
            fwd_headers["Connection"] = "keep-alive"
            if body is not None:
                fwd_headers["Content-Length"] = str(len(body))
            try:
                resp = state.backend_request(method, self.path, body, fwd_headers, slot="pass")
            except Exception as exc:
                self._send_json(502, {"error": f"Backend error: {exc}"})
                return

            ctype = resp.getheader("Content-Type", "")
            self.send_response(resp.status)
            for k, v in resp.getheaders():
                if k.lower() not in HOP_BY_HOP:
                    self.send_header(k, v)
            self.send_header("Access-Control-Expose-Headers", CORS_EXPOSE_HEADERS)
            if extra_headers:
                for k, v in extra_headers.items():
                    self.send_header(k, v)

            if "text/event-stream" in ctype.lower():
                self.send_header("Connection", "close")
                self.end_headers()
                try:
                    while True:
                        line = resp.readline()
                        if not line:
                            break
                        self.wfile.write(line)
                        if line == b"\n" or line == b"\r\n":
                            self.wfile.flush()
                    self.wfile.flush()
                except Exception:
                    state._drop_conn("pass")
            else:
                raw = resp.read()
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
                self.wfile.flush()

        def do_OPTIONS(self):
            self.send_response(204)
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS, DELETE")
            self.send_header("Access-Control-Allow-Headers", CORS_ALLOW_HEADERS)
            self.send_header("Access-Control-Expose-Headers", CORS_EXPOSE_HEADERS)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def _build_agent_config(self) -> dict:
            rm = state.runtime_meta
            port = int(rm.get("listen_port", 8090))
            n_ctx = int(rm.get("n_ctx", 204800))
            max_out = int(rm.get("max_output_tokens", 65536))
            has_vis = bool(rm.get("has_vision", True))
            has_vid = bool(rm.get("has_video", bool(state.ffmpeg_dir)))
            return {
                "service": "local-qwen4-gateway",
                "model_id": "Qwen4-35B-A3B-Uncensored",
                "aliases": ["Qwen4-35B-A3B-Uncensored", "qwen4-35b-a3b"],
                "context_window": n_ctx,
                "max_output_tokens": max_out,
                "capabilities": {
                    "text": True,
                    "vision": has_vis,
                    "video": has_vid,
                    "tools": True,
                    "parallel_tool_calls": True,
                    "structured_outputs": True,
                    "reasoning": True,
                    "preserve_thinking": True,
                    "prompt_caching": True,
                },
                "runtime": {**rm, "swarm": state.swarm_snapshot()},
                "deepseek_harness_ui": {
                    "provider_id": "local-qwen4",
                    "display_name": "Local Qwen4 35B-A3B",
                    "api_protocol": "OpenAI Chat Completions",
                    "api_base_url": f"http://127.0.0.1:{port}/v1",
                    "api_key": "sk-local",
                    "model_id": "Qwen4-35B-A3B-Uncensored",
                    "model_display_name": "Qwen4-35B-A3B (200K 满血多模态)",
                    "context_window": n_ctx,
                    "max_output_tokens": max_out,
                    "input_types": ["text", "image"] if has_vis else ["text"],
                    "reasoning_toggle": True,
                    "reasoning_levels": [
                        {"tier": "low", "api_value": "low"},
                        {"tier": "medium", "api_value": "high"},
                        {"tier": "high", "api_value": "high"},
                        {"tier": "xhigh", "api_value": "xhigh"},
                    ],
                },
                "endpoints": {
                    "openai_chat": f"http://127.0.0.1:{port}/v1/chat/completions",
                    "openai_responses": f"http://127.0.0.1:{port}/v1/responses",
                    "anthropic_messages": f"http://127.0.0.1:{port}/v1/messages",
                    "models": f"http://127.0.0.1:{port}/v1/models",
                    "cache_dashboard": f"http://127.0.0.1:{port}/cache/stats",
                },
            }

        def do_GET(self):
            parsed = urllib.parse.urlparse(self.path)
            if parsed.path == "/agent/config":
                self._send_json(200, self._build_agent_config())
                return
            if parsed.path in ("/v1/models", "/models"):
                try:
                    resp = state.backend_request("GET", self.path, None, {"Connection": "keep-alive"}, slot="pass")
                    raw = resp.read()
                    if resp.status == 200:
                        obj = json.loads(raw.decode("utf-8"))
                        rm = state.runtime_meta
                        for item in obj.get("data") or []:
                            meta = item.get("meta") or {}
                            n_ctx = int(meta.get("n_ctx") or rm.get("n_ctx", 204800))
                            item["context_length"] = n_ctx
                            item["max_output_tokens"] = int(rm.get("max_output_tokens", 65536))
                            item["reasoning_efforts"] = ["off", "low", "high", "xhigh"]
                            item["supported_parameters"] = [
                                "tools", "tool_choice", "parallel_tool_calls",
                                "reasoning_effort", "response_format", "structured_outputs", "stream_options",
                            ]
                            item["capabilities"] = {
                                "vision": bool(rm.get("has_vision", True)),
                                "video": bool(rm.get("has_video", bool(state.ffmpeg_dir))),
                                "tools": True,
                                "reasoning": True,
                                "prompt_caching": True,
                            }
                        self._send_json(200, obj)
                        return
                except Exception:
                    state._drop_conn("pass")
                self._passthrough("GET")
                return
            if parsed.path == "/cache/stats":
                st = state.cache.stats()
                st["swarm"] = state.swarm_snapshot()
                qs = urllib.parse.parse_qs(parsed.query)
                if qs.get("format", [""])[0] == "json" or "application/json" in self.headers.get("Accept", ""):
                    self._send_json(200, st)
                else:
                    html_bytes = render_stats_html(st).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Content-Length", str(len(html_bytes)))
                    self.end_headers()
                    self.wfile.write(html_bytes)
                    self.wfile.flush()
                return
            self._passthrough("GET")

        def _acquire_with_sse_keepalive(
            self,
            preferred_kv_keys: list[str] | None,
            stream: bool,
            dyn_hdr: str | None = None,
            root_key: str | None = None,
            fuzzy_key: str | None = None,
        ) -> tuple[SlotLease | None, bool]:
            """Acquire a GPU slot; enforce bounded queue with HTTP 429 backpressure & SSE heartbeats."""
            lease = state.slot_pool.try_acquire(preferred_kv_keys, root_key=root_key, fuzzy_key=fuzzy_key)
            if lease is not None:
                return lease, False

            if not state.slot_pool.check_queue_capacity():
                self._send_json(
                    429,
                    {
                        "error": {
                            "type": "rate_limit_error",
                            "code": "swarm_queue_full",
                            "message": f"Local Swarm queue full ({state.slot_pool.max_queue} waiting across {state.slot_pool.n_slots} GPU slots). Retry shortly.",
                        }
                    },
                    {"Retry-After": "5", "X-Swarm-Queue": "full"},
                )
                return None, False

            headers_sent = False
            if stream:
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                self.send_header("Cache-Control", "no-cache")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Access-Control-Allow-Headers", CORS_ALLOW_HEADERS)
                self.send_header("Access-Control-Expose-Headers", CORS_EXPOSE_HEADERS)
                self.send_header("Connection", "close")
                self.send_header("X-Cache", "QUEUED")
                self.send_header("X-Swarm-Queue", "waiting")
                if dyn_hdr:
                    self.send_header("X-Dynamic-Media", dyn_hdr)
                self.end_headers()
                self.wfile.write(b": swarm-queued\n\n")
                self.wfile.flush()
                headers_sent = True

            def _heartbeat(active: int, total: int, waiting: int) -> None:
                if headers_sent:
                    self.wfile.write(f": swarm-heartbeat active={active}/{total} waiting={waiting}\n\n".encode("ascii"))
                    self.wfile.flush()

            try:
                lease = state.slot_pool.acquire(
                    preferred_kv_keys,
                    root_key=root_key,
                    fuzzy_key=fuzzy_key,
                    on_wait_tick=_heartbeat if headers_sent else None,
                    tick_s=4.0,
                )
                return lease, headers_sent
            except QueueFullError:
                if headers_sent:
                    self.wfile.write(b'data: {"error":{"type":"rate_limit_error","code":"swarm_queue_full"}}\n\ndata: [DONE]\n\n')
                    self.wfile.flush()
                else:
                    self._send_json(
                        429,
                        {"error": {"type": "rate_limit_error", "code": "swarm_queue_full", "message": "Swarm queue full. Retry shortly."}},
                        {"Retry-After": "5", "X-Swarm-Queue": "full"},
                    )
                return None, headers_sent
            except ClientDisconnectedError:
                return None, headers_sent

        def _passthrough_with_lease(
            self,
            method: str,
            body: bytes | None,
            stream: bool,
            extra_headers: dict | None = None,
            dyn_hdr: str | None = None,
        ) -> None:
            lease, headers_sent = self._acquire_with_sse_keepalive(None, stream=stream, dyn_hdr=dyn_hdr)
            if lease is None:
                return
            try:
                fwd_headers = {k: v for k, v in self.headers.items() if k.lower() not in HOP_BY_HOP}
                fwd_headers["Connection"] = "keep-alive"
                if body is not None:
                    fwd_headers["Content-Length"] = str(len(body))
                try:
                    resp = state.backend_request(method, self.path, body, fwd_headers, slot="pass")
                except Exception as exc:
                    if headers_sent:
                        self.wfile.write(f'data: {json.dumps({"error": str(exc)})}\n\n'.encode("utf-8"))
                        self.wfile.flush()
                    else:
                        self._send_json(502, {"error": f"Backend error: {exc}"})
                    return

                ctype = resp.getheader("Content-Type", "")
                if not headers_sent:
                    self.send_response(resp.status)
                    for k, v in resp.getheaders():
                        if k.lower() not in HOP_BY_HOP:
                            self.send_header(k, v)
                    self.send_header("Access-Control-Expose-Headers", CORS_EXPOSE_HEADERS)
                    self.send_header("X-Swarm-Slot", str(lease.slot_id))
                    if extra_headers:
                        for k, v in extra_headers.items():
                            self.send_header(k, v)

                if "text/event-stream" in ctype.lower() or headers_sent:
                    if not headers_sent:
                        self.send_header("Connection", "close")
                        self.end_headers()
                    if resp.status != 200 and headers_sent:
                        err_raw = resp.read().decode("utf-8", errors="replace")
                        self.wfile.write(f'data: {json.dumps({"error": err_raw, "status": resp.status})}\n\n'.encode("utf-8"))
                        self.wfile.flush()
                        return
                    try:
                        while True:
                            line = resp.readline()
                            if not line:
                                break
                            self.wfile.write(line)
                            if line == b"\n" or line == b"\r\n":
                                self.wfile.flush()
                        self.wfile.flush()
                    except Exception:
                        state._drop_conn("pass")
                else:
                    raw = resp.read()
                    self.send_header("Content-Length", str(len(raw)))
                    self.end_headers()
                    self.wfile.write(raw)
                    self.wfile.flush()
            finally:
                state.slot_pool.release(lease, None)

        def do_POST(self):
            parsed = urllib.parse.urlparse(self.path)
            length = int(self.headers.get("Content-Length", "0") or 0)
            body = self.rfile.read(length) if length > 0 else b""

            try:
                req_json = json.loads(body.decode("utf-8"))
            except Exception:
                self._passthrough("POST", body)
                return

            try:
                vframes_hdr = int(self.headers.get("X-Dynamic-Video-Frames", state.video_max_frames))
            except Exception:
                vframes_hdr = state.video_max_frames

            mutated, dyn_notes = prepare_agent_and_media_payload(
                req_json,
                parsed.path,
                state.ffmpeg_dir,
                state.video_fps,
                max(4, min(128, vframes_hdr)),
                state.vid_cache,
                state.vid_lock,
            )
            dyn_hdr = ",".join(dyn_notes) if dyn_notes else None
            if mutated:
                body = json.dumps(req_json, ensure_ascii=False).encode("utf-8")

            if parsed.path not in ("/v1/chat/completions", "/chat/completions"):
                extra = {"X-Dynamic-Media": dyn_hdr} if dyn_hdr else None
                # Coordinate cross-protocol inference endpoints (/v1/messages, /v1/responses) on SlotPool
                if parsed.path in ("/v1/messages", "/v1/responses", "/responses", "/completions", "/v1/completions"):
                    self._passthrough_with_lease(
                        "POST",
                        body,
                        stream=bool(req_json.get("stream", False)),
                        extra_headers=extra,
                        dyn_hdr=dyn_hdr,
                    )
                else:
                    self._passthrough("POST", body, extra_headers=extra)
                return

            msgs = req_json.get("messages") or []
            stream = bool(req_json.get("stream", False))
            include_usage = bool((req_json.get("stream_options") or {}).get("include_usage", False))
            temp = float(req_json.get("temperature", 1.0))
            no_cache = "no-cache" in self.headers.get("Cache-Control", "").lower() or req_json.get("cache_prompt") is False
            resp_cache_eligible = (not no_cache) and (
                temp <= 0.05 or self.headers.get("X-Cache-Response", "").lower() in ("1", "true", "on")
            )

            tools_sig = {
                "tools": req_json.get("tools"),
                "tool_choice": req_json.get("tool_choice"),
                "parallel_tool_calls": req_json.get("parallel_tool_calls"),
                "response_format": req_json.get("response_format"),
            }
            norm_r, _, _ = norm_messages_for_key(msgs, include_reasoning=True) if (resp_cache_eligible and msgs) else ([], 0, False)
            resp_key = None
            if resp_cache_eligible and msgs:
                resp_key = "resp_" + sha256_hex({
                    "messages": norm_r,
                    "temp": temp,
                    "top_p": req_json.get("top_p"),
                    "max_tokens": req_json.get("max_tokens", req_json.get("max_completion_tokens")),
                    "reasoning_effort": req_json.get("reasoning_effort"),
                    "chat_template_kwargs": req_json.get("chat_template_kwargs"),
                    **tools_sig,
                })
                entry = state.cache.get_valid(resp_key)
                if entry is not None:
                    fp = state.cache.cache_dir / entry.rel_path
                    try:
                        cached_obj = json.loads(fp.read_text(encoding="utf-8"))
                        state.cache.record_hit(resp_key)
                        prompt_tok = int((cached_obj.get("usage") or {}).get("prompt_tokens", 0) or 0)
                        _inject_cached_tokens(cached_obj, prompt_tok)
                        if stream:
                            self._send_cached_sse(cached_obj, "HIT-RESPONSE", include_usage=include_usage, dyn_hdr=dyn_hdr)
                        else:
                            extra = {"X-Cache": "HIT-RESPONSE"}
                            if dyn_hdr:
                                extra["X-Dynamic-Media"] = dyn_hdr
                            self._send_json(200, cached_obj, extra)
                        return
                    except Exception:
                        pass
                state.cache.record_miss("response")

            # Single-flight request coalescing for simultaneous identical deterministic Swarm requests
            inflight_leader_ev: threading.Event | None = None
            inflight_key: str | None = None
            if resp_key:
                is_leader, ev = state.claim_or_join_inflight(resp_key)
                if not is_leader:
                    ev.wait(timeout=180.0)
                    entry = state.cache.get_valid(resp_key)
                    if entry is not None:
                        fp = state.cache.cache_dir / entry.rel_path
                        try:
                            cached_obj = json.loads(fp.read_text(encoding="utf-8"))
                            state.cache.record_hit(resp_key)
                            state.coalesced_hits += 1
                            prompt_tok = int((cached_obj.get("usage") or {}).get("prompt_tokens", 0) or 0)
                            _inject_cached_tokens(cached_obj, prompt_tok)
                            if stream:
                                self._send_cached_sse(cached_obj, "HIT-RESPONSE-COALESCED", include_usage=include_usage, dyn_hdr=dyn_hdr)
                            else:
                                extra = {"X-Cache": "HIT-RESPONSE-COALESCED"}
                                if dyn_hdr:
                                    extra["X-Dynamic-Media"] = dyn_hdr
                                self._send_json(200, cached_obj, extra)
                            return
                        except Exception:
                            pass
                else:
                    inflight_leader_ev = ev
                    inflight_key = resp_key

            kv_tools = req_json.get("tools")
            norm_no_rc, msg_chars, msg_has_media = norm_messages_for_key(msgs, include_reasoning=False) if msgs else ([], 0, False)
            root_key: str | None = None
            fuzzy_keys: list[str] = []
            if not no_cache and msgs and msgs[0].get("role") in ("system", "developer"):
                sys_raw_len = len(json.dumps(norm_no_rc[0], ensure_ascii=False))
                if sys_raw_len >= 200 or kv_tools:
                    root_key = "kv_" + sha256_hex({"tools": kv_tools, "messages": [norm_no_rc[0]]})
                sys_txt = _extract_msg_text(msgs[0])
                if len(sys_txt) > 4096:
                    fuzzy_keys.append("kvf4k_" + sha256_hex({"tools": kv_tools, "sys_prefix": sys_txt[:4096]}))
                if len(sys_txt) > 1536 or (kv_tools and len(sys_txt) >= 400):
                    fuzzy_keys.append("kvf1k_" + sha256_hex({"tools": kv_tools, "sys_prefix": sys_txt[:1536]}))
            primary_fuzzy_key = fuzzy_keys[0] if fuzzy_keys else None

            kv_candidates: list[str] = []
            exact_direct_key: str | None = None
            backtrack_keys: set[str] = set()
            if not no_cache and msgs:
                if len(msgs) >= 2:
                    hist_chars = sum(len(json.dumps(x, ensure_ascii=False)) for x in norm_no_rc[:-1])
                    if hist_chars >= 200 or kv_tools or msg_has_media:
                        exact_direct_key = "kv_" + sha256_hex({"tools": kv_tools, "messages": norm_no_rc[:-1]})
                        kv_candidates.append(exact_direct_key)
                    # Full historical assistant-boundary backtracking (catches tool + attached-image user bursts!)
                    bt_added = 0
                    for cut in range(len(msgs) - 2, 0, -1):
                        if msgs[cut].get("role") == "assistant":
                            hist_slice = norm_no_rc[: cut + 1]
                            if sum(len(json.dumps(x, ensure_ascii=False)) for x in hist_slice) >= 200 or kv_tools or msg_has_media:
                                kb = "kv_" + sha256_hex({"tools": kv_tools, "messages": hist_slice})
                                if kb not in kv_candidates:
                                    kv_candidates.append(kb)
                                    backtrack_keys.add(kb)
                                bt_added += 1
                                if bt_added >= 16:
                                    break
                if len(msgs) == 1 and (msg_chars >= 1000 or kv_tools or msg_has_media):
                    kv_candidates.append("kv_" + sha256_hex({"tools": kv_tools, "messages": norm_no_rc}))
                if root_key and root_key not in kv_candidates:
                    kv_candidates.append(root_key)
                for fk in fuzzy_keys:
                    if fk not in kv_candidates:
                        kv_candidates.append(fk)

            try:
                lease, headers_sent = self._acquire_with_sse_keepalive(
                    kv_candidates, stream=stream, dyn_hdr=dyn_hdr, root_key=root_key, fuzzy_key=primary_fuzzy_key
                )
            except Exception:
                if inflight_leader_ev is not None and inflight_key:
                    state.finish_inflight(inflight_key, inflight_leader_ev)
                raise
            if lease is None:
                if inflight_leader_ev is not None and inflight_key:
                    state.finish_inflight(inflight_key, inflight_leader_ev)
                return

            final_slot_kv_key: str | None = None
            final_slot_root_key: str | None = root_key
            final_slot_fuzzy_key: str | None = primary_fuzzy_key
            try:
                slot_id = lease.slot_id
                x_cache_hdr = "MISS"
                matched_kv_key = None
                backing_disk_key = None
                is_prefix_alias = False
                is_fuzzy_hit = False
                restored_tokens = 0
                fuzzy_set = set(fuzzy_keys)
                for k in kv_candidates:
                    if lease.prev_kv_key == k:
                        matched_kv_key = k
                        break
                    bk, is_al = state.resolve_kv_disk_key(k)
                    if bk is not None:
                        matched_kv_key = k
                        backing_disk_key = bk
                        is_prefix_alias = is_al
                        break

                if matched_kv_key and lease.prev_kv_key == matched_kv_key:
                    rec = state.cache.record_hit(matched_kv_key)
                    restored_tokens = rec.tokens_saved_unit if rec else 0
                    if matched_kv_key in backtrack_keys:
                        state.backtrack_hits += 1
                        x_cache_hdr = "HIT-KV-RAM-BACKTRACK"
                    else:
                        x_cache_hdr = "HIT-KV-RAM"
                    final_slot_kv_key = matched_kv_key
                elif root_key and lease.prev_root_key == root_key and (not matched_kv_key or matched_kv_key == root_key or matched_kv_key in fuzzy_set):
                    # Shared Swarm system+tools root already warm on this GPU slot — 0ms disk I/O + ~99% prefill skip!
                    state.shared_prefix_hits += 1
                    if backing_disk_key:
                        state.cache.record_hit(backing_disk_key)
                    x_cache_hdr = "HIT-KV-RAM-PREFIX"
                    final_slot_kv_key = lease.prev_kv_key
                elif primary_fuzzy_key and lease.prev_fuzzy_key == primary_fuzzy_key and (not matched_kv_key or matched_kv_key in fuzzy_set):
                    # Fuzzy prefix bucket already warm on this GPU slot — 0ms disk I/O, llama-server applies native token LCP!
                    state.shared_prefix_hits += 1
                    state.fuzzy_prefix_hits += 1
                    is_fuzzy_hit = True
                    if backing_disk_key:
                        state.cache.record_hit(backing_disk_key)
                    x_cache_hdr = "HIT-KV-RAM-FUZZY"
                    final_slot_kv_key = lease.prev_kv_key
                elif matched_kv_key and backing_disk_key:
                    st_code, rdata = state.backend_post_json(
                        f"/slots/{slot_id}?action=restore", {"filename": f"{backing_disk_key}.bin"}
                    )
                    if st_code == 200 and rdata.get("n_restored", 0) > 0:
                        n_res = int(rdata["n_restored"])
                        restored_tokens = n_res
                        state.cache.record_hit(
                            backing_disk_key,
                            weight_boost=1.0 + min(2.0, n_res / 16384.0),
                            tokens_saved=n_res,
                        )
                        final_slot_kv_key = backing_disk_key
                        if matched_kv_key in fuzzy_set:
                            state.shared_prefix_hits += 1
                            state.fuzzy_prefix_hits += 1
                            is_fuzzy_hit = True
                            x_cache_hdr = f"HIT-KV-DISK-FUZZY ({n_res} tok)"
                        elif is_prefix_alias:
                            state.shared_prefix_hits += 1
                            x_cache_hdr = f"HIT-KV-DISK-PREFIX ({n_res} tok)"
                        elif matched_kv_key in backtrack_keys:
                            state.backtrack_hits += 1
                            x_cache_hdr = f"HIT-KV-DISK-BACKTRACK ({n_res} tok)"
                        else:
                            x_cache_hdr = f"HIT-KV-DISK ({n_res} tok)"
                    else:
                        state.cache.record_miss("kv_slot")
                else:
                    if kv_candidates:
                        state.cache.record_miss("kv_slot")

                # Pin request explicitly to the leased slot_id so concurrent Swarm requests stay isolated
                req_json["id_slot"] = slot_id
                fwd_body = json.dumps(req_json, ensure_ascii=False).encode("utf-8")

                assistant_content_parts = []
                assistant_rc_parts = []
                tool_calls_acc: dict[int, dict] = {}
                final_obj = None

                fwd_headers = {k: v for k, v in self.headers.items() if k.lower() not in HOP_BY_HOP}
                fwd_headers["Connection"] = "keep-alive"
                fwd_headers["Content-Length"] = str(len(fwd_body))
                try:
                    resp = state.backend_request("POST", self.path, fwd_body, fwd_headers, slot="infer")
                except Exception as exc:
                    if headers_sent:
                        self.wfile.write(f'data: {json.dumps({"error": str(exc)})}\n\ndata: [DONE]\n\n'.encode("utf-8"))
                        self.wfile.flush()
                    else:
                        self._send_json(502, {"error": f"Backend inference connection error: {exc}"})
                    return

                if not headers_sent:
                    self.send_response(resp.status)
                    for k, v in resp.getheaders():
                        if k.lower() not in HOP_BY_HOP:
                            self.send_header(k, v)
                    self.send_header("Access-Control-Expose-Headers", CORS_EXPOSE_HEADERS)
                    self.send_header("X-Cache", x_cache_hdr)
                    self.send_header("X-Swarm-Slot", str(slot_id))
                    if dyn_hdr:
                        self.send_header("X-Dynamic-Media", dyn_hdr)

                if stream:
                    if not headers_sent:
                        self.send_header("Connection", "close")
                        self.end_headers()
                    if resp.status != 200 and headers_sent:
                        err_raw = resp.read().decode("utf-8", errors="replace")
                        self.wfile.write(f'data: {json.dumps({"error": err_raw, "status": resp.status})}\n\ndata: [DONE]\n\n'.encode("utf-8"))
                        self.wfile.flush()
                        return
                    try:
                        while True:
                            line = resp.readline()
                            if not line:
                                break
                            sline = line.decode("utf-8", errors="replace").strip()
                            if sline == "data: [DONE]":
                                # Register saving affinity BEFORE flushing [DONE] so immediate Turn 2 hits this slot!
                                _asst_t = "".join(assistant_content_parts)
                                _asst_tc = [tool_calls_acc[k] for k in sorted(tool_calls_acc)] if tool_calls_acc else []
                                if not no_cache and msgs and (_asst_t or _asst_tc):
                                    _nm = list(norm_no_rc)
                                    _ae = {"role": "assistant", "content": _asst_t}
                                    if _asst_tc:
                                        _ae["tool_calls"] = _asst_tc
                                    _nm.append(_ae)
                                    state.slot_pool.mark_saving(
                                        lease,
                                        "kv_" + sha256_hex({"tools": kv_tools, "messages": _nm}),
                                        root_key=root_key,
                                        fuzzy_key=primary_fuzzy_key,
                                    )
                            elif sline.startswith("data:"):
                                try:
                                    ev = json.loads(sline[5:].strip())
                                    ch = (ev.get("choices") or [{}])[0]
                                    dl = ch.get("delta", {})
                                    if dl.get("content"):
                                        assistant_content_parts.append(dl["content"])
                                    if dl.get("reasoning_content"):
                                        assistant_rc_parts.append(dl["reasoning_content"])
                                    if dl.get("tool_calls"):
                                        merge_tool_call_deltas(tool_calls_acc, dl["tool_calls"])
                                    if ev.get("usage"):
                                        if restored_tokens > 0 or (ev.get("timings") or {}).get("cache_n", 0) > 0:
                                            _inject_cached_tokens(ev, restored_tokens, strict_timings=is_fuzzy_hit)
                                            line = f"data: {json.dumps(ev, ensure_ascii=False)}\n".encode("utf-8")
                                        final_obj = ev
                                except Exception:
                                    pass
                            self.wfile.write(line)
                            if line == b"\n" or line == b"\r\n":
                                self.wfile.flush()
                        self.wfile.flush()
                    except Exception:
                        state._drop_conn("infer")
                else:
                    raw = resp.read()
                    if resp.status == 200:
                        try:
                            final_obj = json.loads(raw.decode("utf-8"))
                            if restored_tokens > 0 or (final_obj.get("timings") or {}).get("cache_n", 0) > 0:
                                _inject_cached_tokens(final_obj, restored_tokens, strict_timings=is_fuzzy_hit)
                                raw = json.dumps(final_obj, ensure_ascii=False).encode("utf-8")
                            msg_out = (final_obj.get("choices") or [{}])[0].get("message", {})
                            if msg_out.get("content"):
                                assistant_content_parts.append(msg_out["content"])
                            if msg_out.get("reasoning_content"):
                                assistant_rc_parts.append(msg_out["reasoning_content"])
                            if msg_out.get("tool_calls"):
                                for idx, tc in enumerate(msg_out["tool_calls"]):
                                    tool_calls_acc[idx] = tc
                        except Exception:
                            final_obj = None
                    asst_text_pre = "".join(assistant_content_parts)
                    asst_tc_pre = [tool_calls_acc[k] for k in sorted(tool_calls_acc)] if tool_calls_acc else []
                    # Register saving affinity BEFORE flushing HTTP response so immediate Turn 2 waits ~150ms & hits RAM!
                    if not no_cache and msgs and (asst_text_pre or asst_tc_pre):
                        _nm_pre = list(norm_no_rc)
                        _ae_pre = {"role": "assistant", "content": asst_text_pre}
                        if asst_tc_pre:
                            _ae_pre["tool_calls"] = asst_tc_pre
                        _nm_pre.append(_ae_pre)
                        state.slot_pool.mark_saving(
                            lease,
                            "kv_" + sha256_hex({"tools": kv_tools, "messages": _nm_pre}),
                            root_key=root_key,
                            fuzzy_key=primary_fuzzy_key,
                        )
                    if resp_key and resp_cache_eligible and (asst_text_pre or asst_tc_pre) and final_obj:
                        rel = f"responses/{resp_key}.json"
                        rp = state.cache.cache_dir / rel
                        rp.write_text(json.dumps(final_obj, ensure_ascii=False), encoding="utf-8")
                        prompt_tok = int((final_obj.get("usage") or {}).get("prompt_tokens", 0) or 0)
                        state.cache.put(
                            key=resp_key,
                            kind="response",
                            rel_path=rel,
                            size_bytes=rp.stat().st_size,
                            tokens_saved_unit=prompt_tok + int((final_obj.get("usage") or {}).get("completion_tokens", 0) or 0),
                            preview=safe_preview(msgs[-1]),
                        )
                        if inflight_leader_ev is not None and inflight_key:
                            state.finish_inflight(inflight_key, inflight_leader_ev)
                            inflight_leader_ev = None
                        resp_key = None
                    self.send_header("Content-Length", str(len(raw)))
                    self.end_headers()
                    self.wfile.write(raw)
                    self.wfile.flush()

                asst_text = "".join(assistant_content_parts)
                asst_rc = "".join(assistant_rc_parts)
                asst_tcs = [tool_calls_acc[k] for k in sorted(tool_calls_acc)] if tool_calls_acc else []
                if resp_key and resp_cache_eligible and (asst_text or asst_tcs):
                    msg_saved = {"role": "assistant", "content": asst_text}
                    if asst_rc:
                        msg_saved["reasoning_content"] = asst_rc
                    if asst_tcs:
                        msg_saved["tool_calls"] = asst_tcs
                    save_obj = {
                        "id": "cached-" + resp_key[:12],
                        "object": "chat.completion",
                        "created": int(time.time()),
                        "model": req_json.get("model", "Qwen4-35B-A3B-Uncensored"),
                        "choices": [{
                            "index": 0,
                            "message": msg_saved,
                            "finish_reason": "tool_calls" if asst_tcs else "stop",
                        }],
                        "usage": (final_obj or {}).get("usage", {}),
                        "timings": (final_obj or {}).get("timings", {}),
                    }
                    rel = f"responses/{resp_key}.json"
                    rp = state.cache.cache_dir / rel
                    rp.write_text(json.dumps(save_obj, ensure_ascii=False), encoding="utf-8")
                    prompt_tok = int((save_obj.get("usage") or {}).get("prompt_tokens", 0) or 0)
                    state.cache.put(
                        key=resp_key,
                        kind="response",
                        rel_path=rel,
                        size_bytes=rp.stat().st_size,
                        tokens_saved_unit=prompt_tok + int((save_obj.get("usage") or {}).get("completion_tokens", 0) or 0),
                        preview=safe_preview(msgs[-1]),
                    )
                    if inflight_leader_ev is not None and inflight_key:
                        state.finish_inflight(inflight_key, inflight_leader_ev)
                        inflight_leader_ev = None

                conv_chars = msg_chars + len(asst_text) + len(json.dumps(asst_tcs, ensure_ascii=False))
                save_eligible = (len(msgs) >= 2 and conv_chars >= 800) or conv_chars >= 1500 or bool(kv_tools and asst_tcs) or msg_has_media
                if not no_cache and msgs and (asst_text or asst_tcs) and save_eligible:
                    next_msgs = list(norm_no_rc)
                    asst_entry = {"role": "assistant", "content": asst_text}
                    if asst_tcs:
                        asst_entry["tool_calls"] = asst_tcs
                    next_msgs.append(asst_entry)
                    conv_key = "kv_" + sha256_hex({"tools": kv_tools, "messages": next_msgs})
                    final_slot_kv_key = conv_key
                    # Under heavy swarm queue pressure, skip SSD write for tiny non-tool/non-media turns (RAM slot still warm)
                    skip_disk_save = (
                        state.slot_pool.waiting_count > 0
                        and conv_chars < 1500
                        and not (kv_tools and asst_tcs)
                        and not msg_has_media
                    )
                    if not skip_disk_save:
                        fname = f"{conv_key}.bin"
                        try:
                            with state._save_lock:
                                sc, sdata = state.backend_post_json(f"/slots/{slot_id}?action=save", {"filename": fname})
                                if sc == 200 and sdata.get("n_written", 0) > 0:
                                    fp = state.cache.kv_dir / fname
                                    if fp.exists():
                                        n_saved = int(sdata.get("n_saved", 0))
                                        # Reclaim obsolete linear grandparent BEFORE put() so the new turn reuses its own
                                        # session's disk space instead of evicting other Swarm agents' hot caches!
                                        if (
                                            matched_kv_key
                                            and not is_prefix_alias
                                            and matched_kv_key != root_key
                                            and matched_kv_key not in fuzzy_set
                                        ):
                                            state.record_lineage_and_prune(matched_kv_key, conv_key)
                                        # Only protect active slots + current request's own root/fuzzy aliases during capacity eviction
                                        cur_alias_prot = set()
                                        if root_key:
                                            rt = state.cache.resolve_prefix_alias(root_key)
                                            if rt:
                                                cur_alias_prot.add(rt)
                                        for fk in fuzzy_keys:
                                            ft = state.cache.resolve_prefix_alias(fk)
                                            if ft:
                                                cur_alias_prot.add(ft)
                                        prot = {conv_key} | state.slot_pool.active_kv_keys() | cur_alias_prot
                                        if matched_kv_key:
                                            prot.add(matched_kv_key)
                                        state.cache.put(
                                            key=conv_key,
                                            kind="kv_slot",
                                            rel_path=f"kv_slots/{fname}",
                                            size_bytes=fp.stat().st_size,
                                            tokens_saved_unit=n_saved,
                                            preview=safe_preview(msgs[-1]),
                                            weight_boost=1.0 + min(2.0, n_saved / 16384.0),
                                            protected_keys=prot,
                                        )
                                        if root_key:
                                            state.register_prefix_alias(root_key, conv_key)
                                        for fk in fuzzy_keys:
                                            state.register_prefix_alias(fk, conv_key)
                        except Exception:
                            pass
            finally:
                if inflight_leader_ev is not None and inflight_key:
                    state.finish_inflight(inflight_key, inflight_leader_ev)
                state.slot_pool.release(lease, final_slot_kv_key, final_slot_root_key, final_slot_fuzzy_key)

    return ProxyHandler


def start_proxy_server(
    listen_host: str = "127.0.0.1",
    listen_port: int = 8090,
    backend_host: str = "127.0.0.1",
    backend_port: int = 8091,
    cache_dir: Path | str = DEFAULT_CACHE_DIR,
    max_gib: float = 10.0,
    ttl_hours: float = 168.0,
    half_life_hours: float = 24.0,
    ffmpeg_dir: Path | str | None = None,
    video_fps: float = 2.0,
    video_max_frames: int = 96,
    n_slots: int = 3,
    max_queue: int = 64,
    runtime_meta: dict | None = None,
) -> http.server.ThreadingHTTPServer:
    mgr = HeatTimeDecayCache(
        cache_dir=cache_dir,
        max_bytes=int(max_gib * 1024**3),
        ttl_seconds=ttl_hours * 3600.0,
        half_life_seconds=half_life_hours * 3600.0,
    )
    state = GatewayState(
        backend_host=backend_host,
        backend_port=backend_port,
        cache=mgr,
        ffmpeg_dir=ffmpeg_dir,
        video_fps=video_fps,
        video_max_frames=video_max_frames,
        n_slots=n_slots,
        max_queue=max_queue,
        runtime_meta=runtime_meta,
    )
    srv = SwarmHTTPServer((listen_host, listen_port), make_handler(state))
    return srv


def main() -> int:
    ap = argparse.ArgumentParser(description="Transparent 10 GiB Heat+Time-Decay Cache & Multi-Slot Swarm Proxy for llama-server")
    ap.add_argument("--listen-port", type=int, default=8090)
    ap.add_argument("--backend-port", type=int, default=8091)
    ap.add_argument("--cache-dir", default=str(DEFAULT_CACHE_DIR))
    ap.add_argument("--max-gib", type=float, default=10.0)
    ap.add_argument("--ttl-hours", type=float, default=168.0)
    ap.add_argument("--half-life-hours", type=float, default=24.0)
    ap.add_argument("--ffmpeg-dir", default="")
    ap.add_argument("--video-fps", type=float, default=2.0)
    ap.add_argument("--video-max-frames", type=int, default=96)
    ap.add_argument("--slots", type=int, default=3)
    args = ap.parse_args()

    srv = start_proxy_server(
        listen_port=args.listen_port,
        backend_port=args.backend_port,
        cache_dir=args.cache_dir,
        max_gib=args.max_gib,
        ttl_hours=args.ttl_hours,
        half_life_hours=args.half_life_hours,
        ffmpeg_dir=args.ffmpeg_dir or None,
        video_fps=args.video_fps,
        video_max_frames=args.video_max_frames,
        n_slots=args.slots,
    )
    print(f"[CACHE-PROXY] Listening on http://127.0.0.1:{args.listen_port} -> backend 127.0.0.1:{args.backend_port} (cap={args.max_gib} GiB, TTL={args.ttl_hours}h, half-life={args.half_life_hours}h)", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
