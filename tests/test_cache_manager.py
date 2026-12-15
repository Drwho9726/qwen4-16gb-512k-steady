"""Unit tests for scripts/cache_manager.py (HeatTimeDecayCache)."""
from __future__ import annotations

import time
from pathlib import Path

import cache_manager as cm


def _write_blob(cache_dir: Path, rel_path: str, size: int) -> int:
    p = cache_dir / rel_path
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(b"x" * size)
    return size


def test_put_hit_decay_and_reload(work_dir: Path) -> None:
    t0 = time.time() - 700.0
    mgr = cm.HeatTimeDecayCache(
        cache_dir=work_dir,
        max_bytes=10_000,
        ttl_seconds=3600.0,
        max_age_seconds=7200.0,
        half_life_seconds=600.0,
    )
    rel = "responses/r1.json"
    _write_blob(work_dir, rel, 256)
    e = mgr.put("r1", "response", rel, 256, tokens_saved_unit=120, preview="hello", now=t0)
    assert e is not None
    assert mgr.total_bytes() == 256

    # After 1 half-life (600s), effective heat halves before +1.0 boost -> 0.5 + 1.0 = 1.5
    hit = mgr.record_hit("r1", weight_boost=1.0, now=t0 + 600.0)
    assert hit is not None
    assert abs(hit.heat - 1.5) < 1e-6
    assert hit.hit_count == 2
    assert mgr.metrics["resp_hits"] == 1
    assert mgr.metrics["tokens_saved_est"] == 120

    # Orphan files are cleaned up on reload while tracked entries survive
    orphan = work_dir / "kv_slots" / "orphan.bin"
    orphan.write_bytes(b"stale")
    mgr2 = cm.HeatTimeDecayCache(
        cache_dir=work_dir,
        max_bytes=10_000,
        ttl_seconds=3600.0,
        max_age_seconds=7200.0,
        half_life_seconds=600.0,
    )
    assert not orphan.exists()
    assert mgr2.get_valid("r1", now=t0 + 700.0) is not None


def test_ttl_and_max_age_expiration(work_dir: Path) -> None:
    t0 = time.time()
    mgr = cm.HeatTimeDecayCache(
        cache_dir=work_dir,
        max_bytes=10_000,
        ttl_seconds=100.0,
        max_age_seconds=250.0,
        half_life_seconds=50.0,
    )
    _write_blob(work_dir, "kv_slots/k1.bin", 512)
    mgr.put("k1", "kv_slot", "kv_slots/k1.bin", 512, now=t0)

    # Refresh idle timer within TTL twice; still valid at t0+240
    assert mgr.record_hit("k1", now=t0 + 90.0) is not None
    assert mgr.record_hit("k1", now=t0 + 180.0) is not None
    assert mgr.get_valid("k1", now=t0 + 240.0) is not None

    # Exceeds max_age_seconds (t0 + 250) even though idle time < 100s
    assert mgr.get_valid("k1", now=t0 + 260.0) is None
    assert not (work_dir / "kv_slots" / "k1.bin").exists()
    assert mgr.metrics["expired_evictions"] == 1


def test_capacity_eviction_and_protected_keys(work_dir: Path) -> None:
    t0 = time.time()
    mgr = cm.HeatTimeDecayCache(
        cache_dir=work_dir,
        max_bytes=1000,
        ttl_seconds=3600.0,
        half_life_seconds=600.0,
        high_watermark=0.9,
    )
    _write_blob(work_dir, "kv_slots/cold.bin", 400)
    _write_blob(work_dir, "kv_slots/hot.bin", 400)
    mgr.put("cold", "kv_slot", "kv_slots/cold.bin", 400, weight_boost=1.0, now=t0)
    mgr.put("hot", "kv_slot", "kv_slots/hot.bin", 400, weight_boost=5.0, now=t0)

    # Insert 400-byte entry -> forces eviction of cold (lower keep_score), preserving hot
    _write_blob(work_dir, "kv_slots/new.bin", 400)
    mgr.put("new", "kv_slot", "kv_slots/new.bin", 400, now=t0 + 10.0, protected_keys={"hot"})
    assert mgr.get_valid("cold", now=t0 + 10.0) is None
    assert mgr.get_valid("hot", now=t0 + 10.0) is not None
    assert mgr.get_valid("new", now=t0 + 10.0) is not None
    assert mgr.total_bytes() == 800


def test_prefix_alias_keeps_leanest_snapshot_and_persists(work_dir: Path) -> None:
    mgr = cm.HeatTimeDecayCache(cache_dir=work_dir, max_bytes=10_000, ttl_seconds=3600.0)
    _write_blob(work_dir, "kv_slots/big.bin", 900)
    _write_blob(work_dir, "kv_slots/small.bin", 300)
    mgr.put("big", "kv_slot", "kv_slots/big.bin", 900)
    mgr.put("small", "kv_slot", "kv_slots/small.bin", 300)

    assert mgr.register_prefix_alias("root_sys", "big") is True
    assert mgr.resolve_prefix_alias("root_sys") == "big"
    # Smaller snapshot replaces larger alias target
    assert mgr.register_prefix_alias("root_sys", "small") is True
    assert mgr.resolve_prefix_alias("root_sys") == "small"
    # Larger snapshot does NOT overwrite smaller alias target
    assert mgr.register_prefix_alias("root_sys", "big") is False
    assert mgr.resolve_prefix_alias("root_sys") == "small"

    # Persists across reload
    mgr2 = cm.HeatTimeDecayCache(cache_dir=work_dir, max_bytes=10_000, ttl_seconds=3600.0)
    assert mgr2.resolve_prefix_alias("root_sys") == "small"

    # Superseding delete updates superseded counters and invalidates alias
    reclaimed = mgr2.delete("small", reason="superseded")
    assert reclaimed == 300
    assert mgr2.metrics["superseded_evictions"] == 1
    assert mgr2.metrics["superseded_bytes"] == 300
    assert mgr2.resolve_prefix_alias("root_sys") is None
