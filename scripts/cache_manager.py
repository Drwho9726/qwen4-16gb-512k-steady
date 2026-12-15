"""10 GB Heat + Time-Decay Disk Cache Manager for Qwen4-35B-A3B local deployment.

Tracks two persistent cache tiers inside <repo>/cache/:
1. kv_slots/  : llama-server slot KV + Gated DeltaNet state snapshots (.bin) for long-context prefix reuse.
2. responses/ : Deterministic / explicit response payloads (.json) for instant 0ms replay.

Eviction & Retention Algorithm:
- Retention TTL: Entries idle longer than `ttl_seconds` (default 7 days) or older than
  `max_age_seconds` (default 30 days) expire automatically and are deleted from disk.
- Exponential Time-Decayed Hotness (LRFU):
    H_eff(t) = H * 2^(-(t - last_hit_at) / half_life_seconds)
  On each hit:
    H <- H_eff(now) + weight_boost
- KeepScore on 10 GiB cap pressure:
    KeepScore(i) = H_eff(i, now) / max(1.0, (size_mib_i ** 0.25))
  Evicts lowest KeepScore entries down to high-watermark (95% of max_bytes).
"""
from __future__ import annotations

import argparse
import json
import os
import threading
import time
from dataclasses import asdict, dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CACHE_DIR = ROOT / "cache"
DEFAULT_MAX_BYTES = 10 * 1024**3  # 10 GiB = 10,737,418,240 bytes
DEFAULT_TTL_SECONDS = 7 * 24 * 3600.0  # 7 days idle retention
DEFAULT_MAX_AGE_SECONDS = 30 * 24 * 3600.0  # 30 days hard retention
DEFAULT_HALF_LIFE_SECONDS = 24 * 3600.0  # 24h heat half-life


@dataclass
class CacheEntry:
    key: str
    kind: str  # "kv_slot" | "response"
    rel_path: str
    size_bytes: int
    heat: float
    hit_count: int
    created_at: float
    last_hit_at: float
    tokens_saved_unit: int = 0
    preview: str = ""

    def effective_heat(self, now: float, half_life_seconds: float) -> float:
        elapsed = max(0.0, now - self.last_hit_at)
        decay = 0.5 ** (elapsed / max(1.0, half_life_seconds))
        return self.heat * decay

    def keep_score(self, now: float, half_life_seconds: float) -> float:
        size_mib = max(1.0, self.size_bytes / (1024.0**2))
        return self.effective_heat(now, half_life_seconds) / (size_mib**0.25)

    def remaining_ttl(self, now: float, ttl_seconds: float, max_age_seconds: float) -> float:
        idle_rem = ttl_seconds - (now - self.last_hit_at)
        if max_age_seconds > 0:
            age_rem = max_age_seconds - (now - self.created_at)
            return max(0.0, min(idle_rem, age_rem))
        return max(0.0, idle_rem)


class HeatTimeDecayCache:
    """Thread-safe 10 GiB persistent cache index with TTL & time-decayed hotness eviction."""

    def __init__(
        self,
        cache_dir: Path | str = DEFAULT_CACHE_DIR,
        max_bytes: int = DEFAULT_MAX_BYTES,
        ttl_seconds: float = DEFAULT_TTL_SECONDS,
        max_age_seconds: float = DEFAULT_MAX_AGE_SECONDS,
        half_life_seconds: float = DEFAULT_HALF_LIFE_SECONDS,
        high_watermark: float = 0.95,
    ):
        self.cache_dir = Path(cache_dir)
        self.kv_dir = self.cache_dir / "kv_slots"
        self.resp_dir = self.cache_dir / "responses"
        self.index_path = self.cache_dir / "cache_index.json"
        self.max_bytes = int(max_bytes)
        self.ttl_seconds = float(ttl_seconds)
        self.max_age_seconds = float(max_age_seconds)
        self.half_life_seconds = float(half_life_seconds)
        self.high_watermark = float(high_watermark)
        self._lock = threading.RLock()

        self.entries: dict[str, CacheEntry] = {}
        self.prefix_aliases: dict[str, str] = {}
        self.metrics: dict[str, int | float] = {
            "kv_hits": 0,
            "kv_misses": 0,
            "resp_hits": 0,
            "resp_misses": 0,
            "tokens_saved_est": 0,
            "expired_evictions": 0,
            "heat_evictions": 0,
            "superseded_evictions": 0,
            "superseded_bytes": 0,
            "evicted_bytes": 0,
        }

        self.kv_dir.mkdir(parents=True, exist_ok=True)
        self.resp_dir.mkdir(parents=True, exist_ok=True)
        self._load_and_reconcile()

    def _entry_path(self, rel_path: str) -> Path:
        return self.cache_dir / rel_path

    def _delete_backing_file(self, rel_path: str) -> None:
        p = self._entry_path(rel_path)
        try:
            if p.exists():
                p.unlink()
        except OSError:
            pass

    def _reconcile_aliases_locked(self) -> None:
        stale = [ak for ak, tk in self.prefix_aliases.items() if tk not in self.entries]
        for ak in stale:
            self.prefix_aliases.pop(ak, None)

    def _save_index(self) -> None:
        self._reconcile_aliases_locked()
        payload = {
            "config": {
                "max_bytes": self.max_bytes,
                "ttl_seconds": self.ttl_seconds,
                "max_age_seconds": self.max_age_seconds,
                "half_life_seconds": self.half_life_seconds,
            },
            "metrics": self.metrics,
            "prefix_aliases": self.prefix_aliases,
            "entries": [asdict(e) for e in self.entries.values()],
        }
        tmp = self.index_path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, self.index_path)

    def _load_and_reconcile(self) -> None:
        with self._lock:
            if self.index_path.exists():
                try:
                    raw = json.loads(self.index_path.read_text(encoding="utf-8"))
                    self.metrics.update(raw.get("metrics", {}))
                    for item in raw.get("entries", []):
                        e = CacheEntry(**item)
                        fp = self._entry_path(e.rel_path)
                        if fp.exists():
                            e.size_bytes = fp.stat().st_size
                            self.entries[e.key] = e
                    raw_aliases = raw.get("prefix_aliases")
                    if isinstance(raw_aliases, dict):
                        for ak, tk in raw_aliases.items():
                            if isinstance(ak, str) and isinstance(tk, str) and tk in self.entries:
                                self.prefix_aliases[ak] = tk
                except Exception:
                    self.entries.clear()
                    self.prefix_aliases.clear()

            # Remove orphan backing files not tracked in index
            tracked = {self._entry_path(e.rel_path).resolve() for e in self.entries.values()}
            for sub in (self.kv_dir, self.resp_dir):
                for fp in sub.iterdir():
                    if fp.is_file() and fp.resolve() not in tracked:
                        try:
                            fp.unlink()
                        except OSError:
                            pass

            self.prune(now=time.time())
            self._enforce_capacity(incoming_bytes=0, now=time.time())
            self._save_index()

    def total_bytes(self) -> int:
        return sum(e.size_bytes for e in self.entries.values())

    def _is_expired(self, e: CacheEntry, now: float) -> bool:
        if (now - e.last_hit_at) > self.ttl_seconds:
            return True
        if self.max_age_seconds > 0 and (now - e.created_at) > self.max_age_seconds:
            return True
        return not self._entry_path(e.rel_path).exists()

    def prune(self, now: float | None = None) -> int:
        """Delete all TTL-expired or missing-file entries."""
        t = time.time() if now is None else float(now)
        with self._lock:
            expired_keys = [k for k, e in self.entries.items() if self._is_expired(e, t)]
            for k in expired_keys:
                e = self.entries.pop(k)
                self._delete_backing_file(e.rel_path)
                self.metrics["expired_evictions"] += 1
                self.metrics["evicted_bytes"] += e.size_bytes
            if expired_keys:
                self._save_index()
            return len(expired_keys)

    def _enforce_capacity(
        self, incoming_bytes: int, now: float, protected_keys: set[str] | None = None
    ) -> int:
        protected = protected_keys or set()
        evicted = 0
        if self.total_bytes() + incoming_bytes <= self.max_bytes:
            return 0

        target_cap = max(0, int(self.max_bytes * self.high_watermark) - incoming_bytes)
        # First evict down to high-watermark; if protected items prevent reaching watermark, at least fit max_bytes
        while self.total_bytes() + incoming_bytes > self.max_bytes or (
            self.total_bytes() > target_cap and evicted == 0
        ):
            candidates = [e for k, e in self.entries.items() if k not in protected]
            if not candidates:
                break
            victim = min(
                candidates,
                key=lambda e: (e.keep_score(now, self.half_life_seconds), e.last_hit_at, -e.size_bytes),
            )
            self.entries.pop(victim.key, None)
            self._delete_backing_file(victim.rel_path)
            self.metrics["heat_evictions"] += 1
            self.metrics["evicted_bytes"] += victim.size_bytes
            evicted += 1
            if self.total_bytes() <= target_cap and self.total_bytes() + incoming_bytes <= self.max_bytes:
                break
        return evicted

    def get_valid(self, key: str, now: float | None = None) -> CacheEntry | None:
        t = time.time() if now is None else float(now)
        with self._lock:
            e = self.entries.get(key)
            if e is None:
                return None
            if self._is_expired(e, t):
                self.entries.pop(key, None)
                self._delete_backing_file(e.rel_path)
                self.metrics["expired_evictions"] += 1
                self.metrics["evicted_bytes"] += e.size_bytes
                self._save_index()
                return None
            return e

    def record_hit(
        self, key: str, weight_boost: float = 1.0, tokens_saved: int | None = None, now: float | None = None
    ) -> CacheEntry | None:
        t = time.time() if now is None else float(now)
        with self._lock:
            e = self.get_valid(key, now=t)
            if e is None:
                return None
            e.heat = e.effective_heat(t, self.half_life_seconds) + weight_boost
            e.hit_count += 1
            e.last_hit_at = t
            if e.kind == "kv_slot":
                self.metrics["kv_hits"] += 1
            else:
                self.metrics["resp_hits"] += 1
            saved = e.tokens_saved_unit if tokens_saved is None else tokens_saved
            self.metrics["tokens_saved_est"] += max(0, int(saved))
            self._save_index()
            return e

    def record_miss(self, kind: str) -> None:
        with self._lock:
            if kind == "kv_slot":
                self.metrics["kv_misses"] += 1
            else:
                self.metrics["resp_misses"] += 1
            self._save_index()

    def put(
        self,
        key: str,
        kind: str,
        rel_path: str,
        size_bytes: int,
        tokens_saved_unit: int = 0,
        preview: str = "",
        weight_boost: float = 1.0,
        now: float | None = None,
        protected_keys: set[str] | None = None,
    ) -> CacheEntry | None:
        t = time.time() if now is None else float(now)
        with self._lock:
            self.prune(now=t)
            if size_bytes <= 0 or size_bytes > self.max_bytes:
                self._delete_backing_file(rel_path)
                return None

            existing = self.entries.pop(key, None)
            if existing and existing.rel_path != rel_path:
                self._delete_backing_file(existing.rel_path)

            self._enforce_capacity(incoming_bytes=size_bytes, now=t, protected_keys=protected_keys)
            if self.total_bytes() + size_bytes > self.max_bytes:
                self._delete_backing_file(rel_path)
                return None

            if existing:
                heat = existing.effective_heat(t, self.half_life_seconds) + weight_boost
                hits = existing.hit_count + 1
                created_at = existing.created_at
            else:
                heat = weight_boost
                hits = 1
                created_at = t

            entry = CacheEntry(
                key=key,
                kind=kind,
                rel_path=rel_path,
                size_bytes=int(size_bytes),
                heat=round(heat, 4),
                hit_count=hits,
                created_at=created_at,
                last_hit_at=t,
                tokens_saved_unit=int(tokens_saved_unit),
                preview=preview[:120],
            )
            self.entries[key] = entry
            self._save_index()
            return entry

    def delete(self, key: str, reason: str = "superseded") -> int:
        """Explicitly remove a superseded entry and its backing file; returns bytes reclaimed."""
        with self._lock:
            e = self.entries.pop(key, None)
            if e is None:
                return 0
            self._delete_backing_file(e.rel_path)
            if reason == "superseded":
                self.metrics["superseded_evictions"] = int(self.metrics.get("superseded_evictions", 0)) + 1
                self.metrics["superseded_bytes"] = int(self.metrics.get("superseded_bytes", 0)) + e.size_bytes
            else:
                self.metrics["heat_evictions"] = int(self.metrics.get("heat_evictions", 0)) + 1
                self.metrics["evicted_bytes"] = int(self.metrics.get("evicted_bytes", 0)) + e.size_bytes
            self._save_index()
            return e.size_bytes

    def register_prefix_alias(self, alias_key: str, target_key: str, max_aliases: int = 512) -> bool:
        """Persist alias_key -> leanest valid target_key in cache_index.json (survives restarts)."""
        if not alias_key or not target_key or alias_key == target_key:
            return False
        with self._lock:
            new_e = self.get_valid(target_key)
            if new_e is None:
                return False
            cur_target = self.prefix_aliases.get(alias_key)
            if cur_target and cur_target != target_key:
                cur_e = self.get_valid(cur_target)
                if cur_e is not None and cur_e.size_bytes <= new_e.size_bytes:
                    # Keep the smaller backing snapshot; refresh recency order
                    self.prefix_aliases.pop(alias_key, None)
                    self.prefix_aliases[alias_key] = cur_target
                    return False
            self.prefix_aliases.pop(alias_key, None)
            self.prefix_aliases[alias_key] = target_key
            while len(self.prefix_aliases) > max_aliases:
                oldest = next(iter(self.prefix_aliases))
                self.prefix_aliases.pop(oldest, None)
            self._save_index()
            return True

    def resolve_prefix_alias(self, alias_key: str) -> str | None:
        with self._lock:
            target = self.prefix_aliases.get(alias_key)
            if not target:
                return None
            if self.get_valid(target) is None:
                self.prefix_aliases.pop(alias_key, None)
                self._save_index()
                return None
            return target

    def protected_alias_targets(self) -> set[str]:
        with self._lock:
            self._reconcile_aliases_locked()
            return set(self.prefix_aliases.values())

    def alias_count(self) -> int:
        with self._lock:
            self._reconcile_aliases_locked()
            return len(self.prefix_aliases)

    def stats(self, now: float | None = None, top_n: int = 20) -> dict:
        t = time.time() if now is None else float(now)
        with self._lock:
            self.prune(now=t)
            used = self.total_bytes()
            items = []
            for e in self.entries.values():
                eff_heat = e.effective_heat(t, self.half_life_seconds)
                keep = e.keep_score(t, self.half_life_seconds)
                rem_ttl = e.remaining_ttl(t, self.ttl_seconds, self.max_age_seconds)
                items.append({
                    "key": e.key[:16],
                    "kind": e.kind,
                    "size_mib": round(e.size_bytes / (1024**2), 2),
                    "hit_count": e.hit_count,
                    "raw_heat": round(e.heat, 3),
                    "effective_heat": round(eff_heat, 3),
                    "keep_score": round(keep, 3),
                    "ttl_remaining_hours": round(rem_ttl / 3600.0, 1),
                    "tokens_saved_unit": e.tokens_saved_unit,
                    "preview": e.preview,
                })
            items.sort(key=lambda x: -x["keep_score"])

            total_req = self.metrics["kv_hits"] + self.metrics["kv_misses"] + self.metrics["resp_hits"] + self.metrics["resp_misses"]
            total_hits = self.metrics["kv_hits"] + self.metrics["resp_hits"]
            return {
                "used_bytes": used,
                "used_gib": round(used / (1024**3), 4),
                "max_bytes": self.max_bytes,
                "max_gib": round(self.max_bytes / (1024**3), 2),
                "utilization_pct": round(used / max(1, self.max_bytes) * 100.0, 2),
                "ttl_hours": round(self.ttl_seconds / 3600.0, 1),
                "max_age_hours": round(self.max_age_seconds / 3600.0, 1),
                "half_life_hours": round(self.half_life_seconds / 3600.0, 1),
                "entry_count": len(self.entries),
                "hit_rate_pct": round(total_hits / max(1, total_req) * 100.0, 2),
                "metrics": dict(self.metrics),
                "top_entries": items[:top_n],
            }


def main() -> int:
    ap = argparse.ArgumentParser(description="Inspect or prune the 10 GiB Heat+Time-Decay cache")
    ap.add_argument("--cache-dir", default=str(DEFAULT_CACHE_DIR))
    ap.add_argument("--max-gib", type=float, default=10.0)
    ap.add_argument("--ttl-hours", type=float, default=168.0)
    ap.add_argument("--half-life-hours", type=float, default=24.0)
    ap.add_argument("--prune", action="store_true", help="Prune expired items now")
    args = ap.parse_args()

    mgr = HeatTimeDecayCache(
        cache_dir=Path(args.cache_dir),
        max_bytes=int(args.max_gib * 1024**3),
        ttl_seconds=args.ttl_hours * 3600.0,
        half_life_seconds=args.half_life_hours * 3600.0,
    )
    if args.prune:
        n = mgr.prune()
        print(f"Pruned {n} expired cache entries.")
    print(json.dumps(mgr.stats(), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
