"""Persistent AOI raster cache with bounded LRU memory, disk eviction, and single-flight dedup.

Cache keys strictly incorporate:
- scene_id (and collection/sensor)
- canonical AOI geometry hash
- target spatial resolution (GSD in meters)
- preprocessing / radiometric configuration fingerprint
- layer/band identifier (e.g., B04, B08, MSK_CLASSI, S1_VV, S1_VH)

Because bands are cached individually on the exact snapped target grid, bands downloaded
for 13-band segmentation are reused directly by NDVI/NDWI/NDBI spectral indices (and
vice versa) with zero redundant upstream HTTP range reads.
"""

from __future__ import annotations

from collections import OrderedDict
import hashlib
import json
import logging
import os
from pathlib import Path
import threading
import time
from typing import Any, Callable

import numpy as np
from rasterio.crs import CRS
from rasterio.transform import Affine

from backend.core.config import Settings, get_settings

logger = logging.getLogger("satquery.raster_cache")


def canonical_aoi_hash(aoi_geojson: dict[str, Any]) -> str:
    """Deterministic short hash of an AOI GeoJSON geometry."""
    payload = json.dumps(aoi_geojson, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def build_cache_key(
    *,
    scene_id: str,
    aoi_geojson: dict[str, Any],
    target_gsd_m: float,
    preprocessing_fingerprint: str,
    layer_name: str,
) -> str:
    """Build a collision-resistant filesystem-safe cache key."""
    aoi_h = canonical_aoi_hash(aoi_geojson)
    raw = f"{scene_id}|{aoi_h}|{target_gsd_m:.2f}|{preprocessing_fingerprint}|{layer_name}"
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]
    safe_scene = "".join(ch if ch.isalnum() or ch in ("_", "-") else "_" for ch in scene_id)[:40]
    safe_layer = "".join(ch if ch.isalnum() or ch in ("_", "-") else "_" for ch in layer_name)[:20]
    return f"{safe_scene}__{safe_layer}__{digest}"


class _InFlightSlot:
    """Tracks a single active fetch for duplicate in-flight request prevention."""

    def __init__(self) -> None:
        self.event = threading.Event()
        self.result: Any = None
        self.error: BaseException | None = None


class PersistentAOIRasterCache:
    """Two-tier (in-memory LRU + persistent disk) raster cache with single-flight deduplication."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self._lock = threading.Lock()
        self._mem: OrderedDict[str, dict[str, Any]] = OrderedDict()
        self._inflight: dict[str, _InFlightSlot] = {}
        self.stats = {
            "memory_hits": 0,
            "disk_hits": 0,
            "misses": 0,
            "deduped_waits": 0,
            "writes": 0,
            "evictions": 0,
        }

    @property
    def cache_dir(self) -> Path:
        p = self.settings.raster_cache_dir
        resolved = p if p.is_absolute() else (self.settings.repo_root / p)
        resolved.mkdir(parents=True, exist_ok=True)
        return resolved

    def _disk_path(self, key: str) -> Path:
        return self.cache_dir / f"{key}.npz"

    def _put_memory(self, key: str, payload: dict[str, Any]) -> None:
        max_items = max(1, int(self.settings.raster_memory_cache_items))
        self._mem[key] = payload
        self._mem.move_to_end(key)
        while len(self._mem) > max_items:
            self._mem.popitem(last=False)

    def _read_disk(self, key: str) -> dict[str, Any] | None:
        path = self._disk_path(key)
        if not path.is_file():
            return None
        try:
            with np.load(path, allow_pickle=False) as data:
                meta = json.loads(str(data["meta_json"]))
                arr = np.array(data["array"])
            # Touch mtime for LRU tracking
            os.utime(path, None)
            payload = {
                "array": arr,
                "crs": CRS.from_wkt(meta["crs_wkt"]) if meta.get("crs_wkt") else None,
                "transform": Affine(*meta["transform"]) if meta.get("transform") else None,
                "meta": meta,
            }
            return payload
        except Exception as exc:
            logger.warning("Corrupted raster cache entry %s removed: %s", path.name, exc)
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass
            return None

    def _write_disk(self, key: str, payload: dict[str, Any]) -> None:
        path = self._disk_path(key)
        tmp_path = path.with_suffix(".tmp.npz")
        meta = dict(payload.get("meta") or {})
        crs = payload.get("crs")
        tf = payload.get("transform")
        if crs is not None:
            meta["crs_wkt"] = crs.to_wkt()
        if tf is not None:
            meta["transform"] = list(tf)[:6]
        meta["cached_at"] = time.time()

        try:
            np.savez_compressed(
                tmp_path,
                array=payload["array"],
                meta_json=np.array(json.dumps(meta)),
            )
            os.replace(tmp_path, path)
            with self._lock:
                self.stats["writes"] += 1
            self._enforce_disk_limit()
        except Exception as exc:
            logger.warning("Failed writing raster cache entry %s: %s", key, exc)
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass

    def _enforce_disk_limit(self) -> None:
        max_bytes = max(16, int(self.settings.raster_cache_max_mb)) * 1024 * 1024
        files = []
        total = 0
        for p in self.cache_dir.glob("*.npz"):
            try:
                st = p.stat()
                files.append((st.st_mtime, st.st_size, p))
                total += st.st_size
            except OSError:
                continue
        if total <= max_bytes:
            return
        files.sort(key=lambda item: item[0])  # oldest mtime first
        evicted = 0
        for _, sz, p in files:
            if total <= max_bytes:
                break
            try:
                p.unlink(missing_ok=True)
                total -= sz
                evicted += 1
            except OSError:
                continue
        if evicted:
            with self._lock:
                self.stats["evictions"] += evicted

    def get(self, key: str) -> dict[str, Any] | None:
        """Retrieve a cached array payload from memory or disk."""
        with self._lock:
            if key in self._mem:
                self._mem.move_to_end(key)
                self.stats["memory_hits"] += 1
                return self._mem[key]
        disk_payload = self._read_disk(key)
        if disk_payload is not None:
            with self._lock:
                self._put_memory(key, disk_payload)
                self.stats["disk_hits"] += 1
            return disk_payload
        return None

    def get_or_compute(
        self,
        key: str,
        loader: Callable[[], dict[str, Any]],
        *,
        bypass_cache: bool = False,
    ) -> tuple[dict[str, Any], str]:
        """Return (payload, source_tag) with single-flight deduplication across threads.

        source_tag is one of: 'memory_cache', 'disk_cache', 'inflight_dedup', 'remote_fetch'.
        """
        if not bypass_cache:
            with self._lock:
                if key in self._mem:
                    self._mem.move_to_end(key)
                    self.stats["memory_hits"] += 1
                    return self._mem[key], "memory_cache"
            disk_payload = self._read_disk(key)
            if disk_payload is not None:
                with self._lock:
                    self._put_memory(key, disk_payload)
                    self.stats["disk_hits"] += 1
                return disk_payload, "disk_cache"

        # Single-flight coordination: prevent duplicate simultaneous upstream fetches
        with self._lock:
            existing_slot = self._inflight.get(key)
            if existing_slot is None:
                slot = _InFlightSlot()
                self._inflight[key] = slot
                self.stats["misses"] += 1
                is_owner = True
            else:
                slot = existing_slot
                self.stats["deduped_waits"] += 1
                is_owner = False

        if not is_owner:
            slot.event.wait()
            if slot.error is not None:
                raise slot.error
            return slot.result, "inflight_dedup"

        try:
            payload = loader()
            self._write_disk(key, payload)
            with self._lock:
                self._put_memory(key, payload)
            slot.result = payload
            return payload, "remote_fetch"
        except BaseException as exc:
            slot.error = exc
            raise
        finally:
            slot.event.set()
            with self._lock:
                self._inflight.pop(key, None)

    def clear(self) -> None:
        """Clear memory and disk cache entries (used in benchmarking/tests)."""
        with self._lock:
            self._mem.clear()
        for p in self.cache_dir.glob("*.npz"):
            try:
                p.unlink(missing_ok=True)
            except OSError:
                pass

    def get_summary(self) -> dict[str, Any]:
        """Return current cache utilization and hit/miss telemetry."""
        files = list(self.cache_dir.glob("*.npz"))
        disk_bytes = sum(p.stat().st_size for p in files if p.exists())
        with self._lock:
            snap = dict(self.stats)
            mem_count = len(self._mem)
        return {
            **snap,
            "memory_entries": mem_count,
            "disk_entries": len(files),
            "disk_mb": round(disk_bytes / (1024 * 1024), 2),
            "max_disk_mb": int(self.settings.raster_cache_max_mb),
            "cache_dir": str(self.cache_dir),
        }


_GLOBAL_RASTER_CACHE: PersistentAOIRasterCache | None = None
_CACHE_INIT_LOCK = threading.Lock()


def get_raster_cache() -> PersistentAOIRasterCache:
    """Return process-wide singleton PersistentAOIRasterCache."""
    global _GLOBAL_RASTER_CACHE
    if _GLOBAL_RASTER_CACHE is None:
        with _CACHE_INIT_LOCK:
            if _GLOBAL_RASTER_CACHE is None:
                _GLOBAL_RASTER_CACHE = PersistentAOIRasterCache()
    return _GLOBAL_RASTER_CACHE
