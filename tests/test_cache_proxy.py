"""Unit tests for protocol normalization, SlotPool scheduling, and lineage pruning in cache_proxy.py."""
from __future__ import annotations

import collections
import threading
from pathlib import Path

import cache_manager as cm
import cache_proxy as cp
import pytest


def test_normalize_reasoning_params() -> None:
    req = {
        "reasoning_effort": "medium",
        "chat_template_kwargs": {"reasoning_effort": "minimal"},
        "reasoning": {"effort": "max"},
    }
    assert cp._normalize_reasoning_params(req) is True
    assert req["reasoning_effort"] == "high"
    assert req["chat_template_kwargs"]["reasoning_effort"] == "low"
    assert req["reasoning"]["effort"] == "xhigh"

    req_off = {
        "reasoning_effort": "high",
        "chat_template_kwargs": {"enable_thinking": False, "reasoning_effort": "high"},
    }
    assert cp._normalize_reasoning_params(req_off) is True
    assert req_off["reasoning_effort"] == "off"
    assert req_off["chat_template_kwargs"]["reasoning_effort"] == "off"


def test_canonicalize_tools_is_order_invariant() -> None:
    t_a = {"type": "function", "function": {"name": "alpha", "parameters": {}}}
    t_b = {"type": "function", "function": {"name": "beta", "parameters": {}}}
    req1 = {"tools": [t_b, t_a]}
    req2 = {"tools": [t_a, t_b]}

    assert cp._canonicalize_tools(req1) is True
    assert cp._canonicalize_tools(req2) is False
    assert cp.sha256_hex(req1["tools"]) == cp.sha256_hex(req2["tools"])


def test_prepare_agent_and_media_payload_aliases() -> None:
    payload = {
        "reasoning_effort": "none",
        "messages": [
            {
                "role": "assistant",
                "content": None,
                "tool_calls": [{"function": {"name": "read_file", "arguments": ""}}],
            },
            {
                "role": "user",
                "content": [
                    {"type": "input_image", "source": {"type": "base64", "media_type": "image/jpeg", "data": "AAAA"}},
                    {"type": "image_url", "image_url": "https://example.com/a.png"},
                    {"type": "input_video", "url": "https://example.com/v.mp4"},
                ],
            },
        ],
    }
    changed, notes = cp.prepare_agent_and_media_payload(
        payload,
        "/v1/chat/completions",
        ffmpeg_dir=None,
        server_video_fps=2.0,
        video_max_frames=96,
        vid_cache=collections.OrderedDict(),
        vid_lock=threading.Lock(),
    )
    assert changed is True
    assert notes == []
    assert payload["reasoning_effort"] == "off"

    tc = payload["messages"][0]["tool_calls"][0]
    assert tc["type"] == "function"
    assert tc["id"] == "call_0"
    assert tc["function"]["arguments"] == "{}"

    parts = payload["messages"][1]["content"]
    assert parts[0] == {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64,AAAA"}}
    assert parts[1] == {"type": "image_url", "image_url": {"url": "https://example.com/a.png"}}
    assert parts[2] == {"type": "video_url", "video_url": {"url": "https://example.com/v.mp4"}}


def test_norm_messages_compacts_base64_and_detects_media() -> None:
    big_b64 = "data:image/png;base64," + ("A" * 2048)
    msgs = [{"role": "user", "content": [{"type": "image_url", "image_url": {"url": big_b64}}]}]
    norm, chars, has_media = cp.norm_messages_for_key(msgs)
    assert has_media is True
    assert chars >= 512
    url_val = norm[0]["content"][0]["image_url"]["url"]
    assert url_val.startswith("__b2b:")


def test_slot_pool_affinity_and_queue_limit() -> None:
    pool = cp.SlotPool(n_slots=2, max_queue=1)
    l0 = pool.acquire()
    pool.release(l0, new_kv_key="kv_exact_a", new_root_key="root_1", new_fuzzy_key="fuzzy_1")

    l1 = pool.acquire()
    pool.release(l1, new_kv_key="kv_exact_b", new_root_key="root_2", new_fuzzy_key="fuzzy_2")

    # Priority 1: exact match picks slot 1
    got_exact = pool.acquire(preferred_kv_keys=["kv_exact_b"])
    assert got_exact.slot_id == l1.slot_id
    # Priority 2: root match picks slot 0
    got_root = pool.acquire(preferred_kv_keys=["kv_miss"], root_key="root_1")
    assert got_root.slot_id == l0.slot_id

    # Both slots busy; test bounded queue cap (max_queue=1)
    entered_wait = threading.Event()
    waiter_done = threading.Event()

    def _waiter() -> None:
        entered_wait.set()
        lease = pool.acquire(preferred_kv_keys=[])
        pool.release(lease, None)
        waiter_done.set()

    t = threading.Thread(target=_waiter, daemon=True)
    t.start()
    entered_wait.wait(timeout=2.0)
    # Wait briefly until waiter registers in _waiters
    for _ in range(50):
        if pool.waiting_count == 1:
            break
        threading.Event().wait(0.02)
    assert pool.waiting_count == 1

    with pytest.raises(cp.QueueFullError):
        pool.acquire(preferred_kv_keys=[])
    assert pool.rejected_429 == 1

    pool.release(got_exact, None)
    pool.release(got_root, None)
    assert waiter_done.wait(timeout=2.0)


def test_gateway_state_lineage_prunes_linear_grandparent_only(work_dir: Path) -> None:
    cache = cm.HeatTimeDecayCache(cache_dir=work_dir, max_bytes=10_000, ttl_seconds=3600.0)
    state = cp.GatewayState("127.0.0.1", 8091, cache, n_slots=2)

    for key in ("t1", "t2", "t3", "t4_a", "t4_b"):
        p = work_dir / "kv_slots" / f"{key}.bin"
        p.write_bytes(b"0" * 128)
        cache.put(key, "kv_slot", f"kv_slots/{key}.bin", 128)

    # t1 -> t2 (no grandparent yet)
    assert state.record_lineage_and_prune("t1", "t2") == 0
    # t2 -> t3 (grandparent t1 is linear and unprotected -> reclaimed!)
    assert state.record_lineage_and_prune("t2", "t3") == 128
    assert cache.get_valid("t1") is None
    assert cache.get_valid("t2") is not None

    # Branching from t3 (t3 -> t4_a, t3 -> t4_b): t2 is grandparent of t4_a -> pruned on first linear step,
    # then t3 has 2 children so further child of t4_a must NOT prune t3!
    assert state.record_lineage_and_prune("t3", "t4_a") == 128
    assert state.record_lineage_and_prune("t3", "t4_b") == 0

    p5 = work_dir / "kv_slots" / "t5.bin"
    p5.write_bytes(b"0" * 128)
    cache.put("t5", "kv_slot", "kv_slots/t5.bin", 128)
    assert state.record_lineage_and_prune("t4_a", "t5") == 0
    assert cache.get_valid("t3") is not None
