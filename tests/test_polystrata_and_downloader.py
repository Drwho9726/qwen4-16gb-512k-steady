"""Unit tests for Gen 3.3 launch_polystrata.py, download_model.squeeze_mtp_header(), and wait_health.py."""
from __future__ import annotations

import http.server
import json
import struct
import threading
from pathlib import Path

import download_model as dm
import launch_polystrata as lp
import wait_health as wh


def _build_synthetic_gguf(tensors: list[tuple[bytes, list[int], int, int]], payload: bytes, alignment: int = 32) -> bytes:
    """Create a minimal valid GGUF v3 file with general.alignment KV + tensor descriptors + aligned payload."""
    buf = bytearray(b"GGUF")
    buf += struct.pack("<IQQ", 3, len(tensors), 1)
    # 1 KV entry: general.alignment = alignment (uint32, type 4)
    k = b"general.alignment"
    buf += struct.pack("<Q", len(k)) + k + struct.pack("<II", 4, alignment)
    for name, dims, ttype, off in tensors:
        buf += struct.pack("<Q", len(name)) + name
        buf += struct.pack("<I", len(dims))
        buf += struct.pack(f"<{len(dims)}Q", *dims)
        buf += struct.pack("<IQ", ttype, off)
    buf += b"\x00" * ((-len(buf)) % alignment)
    buf += payload
    return bytes(buf)


def _read_gguf_descriptors_and_payload(data: bytes) -> tuple[list[tuple[bytes, list[int], int, int]], bytes]:
    pos = 4
    _ver, n_t, n_kv = struct.unpack_from("<IQQ", data, pos)
    pos += 20
    alignment = 32
    for _ in range(n_kv):
        (klen,) = struct.unpack_from("<Q", data, pos)
        pos += 8
        key = data[pos : pos + klen]
        pos += klen
        (vt,) = struct.unpack_from("<I", data, pos)
        pos += 4
        if vt == 4:
            (val,) = struct.unpack_from("<I", data, pos)
            pos += 4
            if key == b"general.alignment":
                alignment = val
        else:
            raise AssertionError(f"Unexpected KV type {vt}")
    tensors = []
    for _ in range(n_t):
        (nlen,) = struct.unpack_from("<Q", data, pos)
        pos += 8
        name = data[pos : pos + nlen]
        pos += nlen
        (nd,) = struct.unpack_from("<I", data, pos)
        pos += 4
        dims = list(struct.unpack_from(f"<{nd}Q", data, pos))
        pos += 8 * nd
        tt, off = struct.unpack_from("<IQ", data, pos)
        pos += 12
        tensors.append((name, dims, tt, off))
    data_off = (pos + alignment - 1) // alignment * alignment
    return tensors, data[data_off:]


def test_polystrata_default_gen39_swift_512k_nvfp4_and_ascii_relative_paths() -> None:
    args = lp.build_engine_args()
    path_flags = {
        "--model",
        "--expert-profile",
        "--conversation-cache-disk-dir",
        "--shared-prefix-dir",
    }
    seen_flags = set()
    for i, tok in enumerate(args):
        if tok in path_flags:
            seen_flags.add(tok)
            val = args[i + 1]
            assert val.isascii(), f"Non-ASCII path passed for {tok}: {val!r}"
            assert ":" not in val, f"Drive letter colon found in relative path for {tok}: {val!r}"
            assert not val.startswith(("/", "\\")), f"Absolute path passed for {tok}: {val!r}"
    assert seen_flags == path_flags
    assert "swift/" in args[args.index("--model") + 1]
    assert "--draft-model" not in args  # built-in Q5_K MTP
    assert "--draft-cache-boost" not in args  # default 1.0
    assert args[args.index("--snap-dtype") + 1] == "bf16"
    assert args[args.index("--shared-prefix-mib") + 1] == "1024"
    assert args[args.index("--park-checkpoints") + 1] == "2"
    assert args[args.index("--max-context") + 1] == "524288"
    assert args[args.index("--kv") + 1] == "nvfp4"
    assert args[args.index("--vram-reserve-mib") + 1] == "896"
    assert "--kv-block-cache" not in args
    assert "--ple-direct" in args
    assert "--draft-screen" in args
    assert "--leviathan" in args
    assert "--stochastic-mtp" in args
    assert args[args.index("--draw-temp") + 1] == "1.2"
    assert "--draft-vocab-file" not in args
    assert "--radix-prefix" in args
    assert "--batch" not in args


def test_polystrata_leviathan_overrides() -> None:
    args_off = lp.build_engine_args(leviathan="off")
    assert "--leviathan" not in args_off
    assert "--stochastic-mtp" not in args_off
    assert "--draw-temp" not in args_off

    args_onehot = lp.build_engine_args(leviathan="on", no_stochastic_mtp=True, draw_temp=0.8)
    assert "--leviathan" in args_onehot
    assert "--no-stochastic-mtp" in args_onehot
    assert "--stochastic-mtp" not in args_onehot
    assert args_onehot[args_onehot.index("--draw-temp") + 1] == "0.8"


def test_polystrata_dealignai_backup_preset_and_q8_block_cache() -> None:
    args = lp.build_engine_args(
        model_preset="dealignai",
        ctx=262144,
        kv="q8_0",
        kv_block_cache=4096,
        vram_reserve_mib=832,
        snap_dtype="f32",
        draft_mode="vocab",
        draft_cache_boost=4.0,
        has_draft_vocab=True,
    )
    assert args[args.index("--model") + 1] == "models/dealignai-Qwen4-35B-A3B-Q4_K_M.gguf"
    assert "--draft-model" in args
    assert args[args.index("--draft-cache-boost") + 1] == "4"
    assert "--snap-dtype" not in args
    assert args[args.index("--kv") + 1] == "q8_0"
    assert args[args.index("--kv-block-cache") + 1] == "4096"
    assert "--draft-vocab-file" in args
    val = args[args.index("--draft-vocab-file") + 1]
    assert val.isascii() and ":" not in val and not val.startswith(("/", "\\"))
    assert "--shared-prefix-dir" in args
    sp_val = args[args.index("--shared-prefix-dir") + 1]
    assert sp_val.isascii() and ":" not in sp_val and not sp_val.startswith(("/", "\\"))
    assert "--draft-screen" not in args


def test_polystrata_engine_args_short_ctx_and_parallel_and_no_mtp() -> None:
    args = lp.build_engine_args(ctx=32768, kv="q8_0", kv_block_cache=4096, parallel=3, ple_direct=False, has_mtp=False)
    assert "--kv-block-cache" not in args
    assert "--ple-direct" not in args
    assert "--no-draft" in args
    assert "--draft-model" not in args
    assert "--draft-screen" not in args
    assert "--draft-cache-boost" not in args
    assert "--batch" in args
    assert args[args.index("--batch") + 1] == "3"
    assert "--batch-mtp" in args


def test_polystrata_draft_mode_none_keeps_draft_model_without_screen_or_vocab() -> None:
    args = lp.build_engine_args(model_preset="dealignai", has_mtp=True, draft_mode="none", draft_cache_boost=1.0)
    assert "--draft-model" in args
    assert "--draft-screen" not in args
    assert "--draft-vocab-file" not in args
    assert "--draft-cache-boost" not in args


def test_polystrata_launch_env_sets_and_clears_ple_ahead() -> None:
    env_on = lp.build_launch_env(
        {"PATH": "x"},
        term_dir="bin/polystrata/terminal",
        ram_keep_gib=4,
        ple_direct=True,
        ple_ahead=True,
        ple_cache_rows=4194304,
    )
    assert env_on["STRATA_RAM_KEEP_GIB"] == "4"
    assert env_on["STRATA_QWEN4_PLE_AHEAD"] == "1"
    assert env_on["STRATA_PLE_CACHE_ROWS"] == "4194304"
    assert env_on["STRATA_PLE_THREADS"] == "8"
    assert env_on["STRATA_POLY_MTP_CUM_SCALE"] == "0.7"

    env_no_ahead = lp.build_launch_env(
        env_on,
        term_dir="bin/polystrata/terminal",
        ram_keep_gib=4,
        ple_direct=True,
        ple_ahead=False,
        ple_cache_rows=0,
    )
    assert "STRATA_QWEN4_PLE_AHEAD" not in env_no_ahead
    assert "STRATA_PLE_CACHE_ROWS" not in env_no_ahead

    env_mmap = lp.build_launch_env(
        env_on,
        term_dir="bin/polystrata/terminal",
        ram_keep_gib=4,
        ple_direct=False,
        ple_ahead=True,
        ple_cache_rows=4194304,
    )
    assert "STRATA_QWEN4_PLE_AHEAD" not in env_mmap
    assert "STRATA_PLE_CACHE_ROWS" not in env_mmap


def test_polystrata_reasoning_guard_cfg_defaults_and_overrides() -> None:
    cfg_default = lp.build_reasoning_guard_cfg()
    assert cfg_default == {
        "reasoning_loop_recovery": "wrap",
        "reasoning_close_retry": True,
        "degenerate_loop_guard": True,
    }
    assert "reasoning_budget_tokens" not in cfg_default

    cfg_off = lp.build_reasoning_guard_cfg(loop_recovery="off", reasoning_budget=24576)
    assert cfg_off == {
        "reasoning_loop_recovery": False,
        "reasoning_close_retry": True,
        "degenerate_loop_guard": True,
        "reasoning_budget_tokens": 24576,
    }

    cfg_recover = lp.build_reasoning_guard_cfg(loop_recovery="recover", reasoning_budget=0)
    assert cfg_recover["reasoning_loop_recovery"] == "recover"
    assert "reasoning_budget_tokens" not in cfg_recover


def test_polystrata_shared_prefix_disk_opt_out_and_park_checkpoints_and_vision() -> None:
    assert lp.should_use_shared_prefix_disk(shared_prefix_mib=1024, no_shared_prefix_disk=False) is True
    assert lp.should_use_shared_prefix_disk(shared_prefix_mib=1024, no_shared_prefix_disk=True) is False
    assert lp.should_use_shared_prefix_disk(shared_prefix_mib=0, no_shared_prefix_disk=False) is False

    args_opt_out = lp.build_engine_args(kv="nvfp4", shared_prefix_mib=1024, no_shared_prefix_disk=True, park_checkpoints=0)
    assert "--shared-prefix-mib" in args_opt_out
    assert "--shared-prefix-dir" not in args_opt_out
    assert "--park-checkpoints" not in args_opt_out

    args_disabled = lp.build_engine_args(kv="q8_0", shared_prefix_mib=0, no_shared_prefix_disk=False)
    assert "--shared-prefix-mib" not in args_disabled
    assert "--shared-prefix-dir" not in args_disabled

    cfg_elastic = lp.build_server_config(
        engine_args=lp.build_engine_args(),
        reasoning_loop_recovery="wrap",
        reasoning_budget=0,
        parallel=2,
        has_vision=True,
        vision_mode="elastic-gpu",
        vision_max_tokens=2048,
        vision_elastic_mib=1472,
        vision_idle_s=120,
    )
    assert cfg_elastic["reasoning_loop_recovery"] == "wrap"
    assert cfg_elastic["reasoning_close_retry"] is True
    assert cfg_elastic["degenerate_loop_guard"] is True
    assert "reasoning_budget_tokens" not in cfg_elastic
    assert cfg_elastic["parallel"] == 2
    assert cfg_elastic["vision"]["gpu"] is True
    assert cfg_elastic["vision"]["elastic"] is True
    assert cfg_elastic["vision"]["elastic_mib"] == 1472
    assert cfg_elastic["vision"]["elastic_idle_s"] == 120
    assert cfg_elastic["vision"]["max_tokens"] == 2048

    cfg_cpu = lp.build_server_config(
        engine_args=lp.build_engine_args(),
        has_vision=True,
        vision_mode="cpu",
    )
    assert cfg_cpu["vision"]["gpu"] is False
    assert "elastic" not in cfg_cpu["vision"]

    cfg_off = lp.build_server_config(
        engine_args=lp.build_engine_args(),
        has_vision=True,
        vision_mode="off",
    )
    assert "vision" not in cfg_off


def test_squeeze_mtp_header_strips_trailing_ones_losslessly(work_dir: Path) -> None:
    raw_payload = bytes(range(256)) * 4  # 1024 deterministic weight bytes
    raw_gguf = _build_synthetic_gguf(
        tensors=[
            (b"blk.0.ffn_gate_inp.weight", [2048, 256, 1, 1], 0, 0),
            (b"blk.0.attn_norm.weight", [2048], 0, 512),
            (b"scalar.weight", [1], 0, 768),
        ],
        payload=raw_payload,
    )
    p = work_dir / "dealignai-mtp.gguf"
    p.write_bytes(raw_gguf)

    dm.squeeze_mtp_header(p)
    after = p.read_bytes()
    assert len(after) <= len(raw_gguf)

    tensors, payload_after = _read_gguf_descriptors_and_payload(after)
    assert tensors[0][1] == [2048, 256]
    assert tensors[1][1] == [2048]
    assert tensors[2][1] == [1]  # 1D tensor keeps its single dimension
    assert payload_after == raw_payload  # Weight payload untouched bit-for-bit

    # Idempotent on second run
    dm.squeeze_mtp_header(p)
    assert p.read_bytes() == after


def test_wait_health_supports_polystrata_status_and_props() -> None:
    state = {"ready": False}

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            return

        def _send(self, obj: dict) -> None:
            raw = json.dumps(obj).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self):
            if self.path == "/health":
                if state["ready"]:
                    self._send({"status": "ok", "ready": True})
                else:
                    self._send({"status": "loading", "ready": False})
            elif self.path == "/props":
                self._send({"default_generation_settings": {"n_ctx": 524288}, "total_slots": 1, "modalities": {"vision": True}})
            else:
                self.send_response(404)
                self.end_headers()

    class _Srv(http.server.ThreadingHTTPServer):
        daemon_threads = True
        allow_reuse_address = True

    srv = _Srv(("127.0.0.1", 0), Handler)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    base = f"http://127.0.0.1:{port}"
    try:
        assert wh.is_healthy(base) is False
        state["ready"] = True
        assert wh.is_healthy(base) is True
        wh.print_runtime_summary(base)
    finally:
        srv.shutdown()
        srv.server_close()
