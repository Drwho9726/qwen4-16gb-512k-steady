"""Unit tests for smart_launch.py, inspect_gguf_header.py, and download_model.py sessions."""
from __future__ import annotations

import struct
from pathlib import Path

import download_model as dm
import inspect_gguf_header as igh
import smart_launch as sl


def test_plan_schedule_16gb_200k_single_channel() -> None:
    res = {"vram_total_mib": 16380, "vram_used_mib": 960, "vram_free_mib": 15420, "ram_avail_gib": 19.2}
    plan = sl.plan_schedule(
        res,
        ctx=204800,
        kv_type="q8_0",
        profile=None,
        mmproj_mode="auto",
        has_mmproj=True,
        n_parallel=1,
        has_mtp=True,
    )
    assert plan["n_parallel"] == 1
    assert plan["mmproj_gpu"] is False
    assert plan["cram_mib"] == 2048
    assert 10 <= plan["static_gpu_layers"] <= 20
    assert plan["moe_cache_mib"] >= 1200
    assert plan["est_vram_margin_mib"] >= 700.0


def test_plan_schedule_24gb_auto_offloads_mmproj() -> None:
    res = {"vram_total_mib": 24576, "vram_used_mib": 800, "vram_free_mib": 23776, "ram_avail_gib": 40.0}
    plan = sl.plan_schedule(
        res,
        ctx=204800,
        kv_type="q8_0",
        profile=None,
        mmproj_mode="auto",
        has_mmproj=True,
        n_parallel=1,
        has_mtp=True,
    )
    assert plan["mmproj_gpu"] is True
    assert plan["cram_mib"] == 4096
    assert plan["static_gpu_layers"] >= 18


def test_plan_schedule_tight_ram_reduces_cram() -> None:
    res = {"vram_total_mib": 12288, "vram_used_mib": 700, "vram_free_mib": 11588, "ram_avail_gib": 11.0}
    plan = sl.plan_schedule(
        res,
        ctx=65536,
        kv_type="q8_0",
        profile=None,
        mmproj_mode="off",
        has_mmproj=False,
        n_parallel=1,
        has_mtp=False,
    )
    assert plan["cram_mib"] == 1024
    assert plan["mmproj_gpu"] is False


def test_parse_mct_trace_synthetic(work_dir: Path) -> None:
    # Build minimal valid MCT1 binary trace: 2 layers, 2 experts used per token, 0 groups
    buf = bytearray(b"MCT1")
    buf += struct.pack("<3I", 2, 2, 0)
    # Layer 0: 4 expert activations (2 tokens): experts [1, 2, 1, 2]
    buf += struct.pack("<3i", 0, 2, 4) + struct.pack("<4i", 1, 2, 1, 2)
    # Layer 1: 4 expert activations: experts [5, 5, 5, 6]
    buf += struct.pack("<3i", 1, 2, 4) + struct.pack("<4i", 5, 5, 5, 6)

    trace_file = work_dir / "sample.mct"
    trace_file.write_bytes(bytes(buf))
    summary = sl.parse_mct_trace(trace_file)
    assert summary["tokens_sampled"] == 2
    assert summary["layers_traced"] == 2
    assert summary["avg_top10_share"] == 1.0
    assert summary["per_layer"]["1"]["top12_experts"][0] == 5


def test_gguf_reader_binary_primitives() -> None:
    payload = struct.pack("<IQ", 42, 3) + b"abc"
    r = igh.Reader(payload)
    assert r.u32() == 42
    assert r.string() == "abc"


def test_download_model_session_proxy_modes() -> None:
    s_sys = dm.make_session("system")
    assert s_sys.trust_env is True
    assert s_sys.proxies == {}

    s_none = dm.make_session("none")
    assert s_none.trust_env is False

    s_custom = dm.make_session("http://127.0.0.1:7890")
    assert s_custom.proxies["http"] == "http://127.0.0.1:7890"
    assert s_custom.proxies["https"] == "http://127.0.0.1:7890"
