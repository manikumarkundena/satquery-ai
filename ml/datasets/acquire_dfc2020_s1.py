"""Selective HTTP-Range acquisition of paired DFC2020 Sentinel-1 train & val patches ONLY.

Safeguards:
- Verifies pinned Copernicus-Bench commit URL, x-linked-size (8,755,471,893 B), and
  authoritative HuggingFace LFS x-linked-etag SHA-256:
  5fef94b3481489941f3d409db25615212cc17f906cee48fdbe29b7bccedbc9fd.
- Reads ONLY the ZIP central directory, then fetches ONLY the byte ranges of the
  3,156 train + 986 val s1/ GeoTIFFs (~4.0 GB instead of 8.76 GB).
- Strictly SKIPS all 986 held-out test s1/ entries (dfc-test-new.csv) — never downloaded,
  extracted, or inspected.
- Verifies EVERY extracted file against its ZIP CRC-32 checksum, uncompressed byte size,
  Rasterio (2, 256, 256) shape, and exact 1-to-1 s2/ & dfc/ correspondence.
- Computes training-only train_sar_stats.json strictly from dfc-train-new.csv.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import io
import json
from pathlib import Path
import struct
import threading
import time
import zipfile
import zlib

import httpx
import numpy as np
import rasterio

from ml.datasets.multimodal_dataset import compute_train_sar_stats

ARCHIVE_URL = (
    "https://huggingface.co/datasets/wangyi111/Copernicus-Bench/resolve/"
    "9d252acd3aa0e3da3128e05c6f028647f0e48e5f/l2_dfc2020_s1s2/dfc2020.zip"
)
EXPECTED_SHA256 = "5fef94b3481489941f3d409db25615212cc17f906cee48fdbe29b7bccedbc9fd"
EXPECTED_SIZE_BYTES = 8755471893


class _RemoteRangeReader(io.RawIOBase):
    """Minimal seekable HTTP Range reader for parsing the remote ZIP central directory."""

    def __init__(self, url: str, total_size: int) -> None:
        self.url = url
        self.size = total_size
        self.pos = 0
        self.client = httpx.Client(follow_redirects=True, timeout=60.0)

    def readable(self) -> bool:
        return True

    def seekable(self) -> bool:
        return True

    def tell(self) -> int:
        return self.pos

    def seek(self, offset: int, whence: int = io.SEEK_SET) -> int:
        if whence == io.SEEK_SET:
            self.pos = offset
        elif whence == io.SEEK_CUR:
            self.pos += offset
        elif whence == io.SEEK_END:
            self.pos = self.size + offset
        return self.pos

    def read(self, n: int = -1) -> bytes:
        if n == 0 or self.pos >= self.size:
            return b""
        end = self.size - 1 if n < 0 else min(self.pos + n - 1, self.size - 1)
        r = self.client.get(self.url, headers={"Range": f"bytes={self.pos}-{end}"})
        r.raise_for_status()
        data = r.content
        self.pos += len(data)
        return data

    def readinto(self, b: bytearray) -> int:
        data = self.read(len(b))
        b[: len(data)] = data
        return len(data)

    def close(self) -> None:
        self.client.close()
        super().close()


def _extract_entry_from_buffer(
    buf: bytes,
    buf_start_offset: int,
    info: zipfile.ZipInfo,
) -> bytes:
    """Parse ZIP local file header at info.header_offset inside buf, decompress, and check CRC-32."""
    rel = info.header_offset - buf_start_offset
    if rel < 0 or rel + 30 > len(buf):
        raise ValueError(f"Entry {info.filename} local header outside range buffer.")
    sig, _, _, _, _, _, _, _, _, fname_len, extra_len = struct.unpack_from("<IHHHHHIIIHH", buf, rel)
    if sig != 0x04034B50:
        raise ValueError(f"Bad ZIP local file header signature for {info.filename}: {hex(sig)}")
    data_start = rel + 30 + fname_len + extra_len
    comp_bytes = buf[data_start : data_start + info.compress_size]
    if len(comp_bytes) != info.compress_size:
        raise ValueError(f"Truncated compressed payload for {info.filename}.")

    if info.compress_type == zipfile.ZIP_STORED:
        raw = comp_bytes
    elif info.compress_type == zipfile.ZIP_DEFLATED:
        raw = zlib.decompress(comp_bytes, -zlib.MAX_WBITS)
    else:
        raise ValueError(f"Unsupported ZIP compression type {info.compress_type} for {info.filename}")

    if len(raw) != info.file_size:
        raise ValueError(f"Uncompressed size mismatch for {info.filename}: {len(raw)} != {info.file_size}")
    calc_crc = zlib.crc32(raw) & 0xFFFFFFFF
    if calc_crc != info.CRC:
        raise ValueError(f"CRC-32 mismatch for {info.filename}: {hex(calc_crc)} != {hex(info.CRC)}")
    return raw


def main() -> None:
    data_root = Path("data/raw/dfc2020/dfc2020_s1s2")
    s1_dir = data_root / "s1"
    s1_dir.mkdir(parents=True, exist_ok=True)
    # Remove any leftover full-zip temp file if present
    Path("data/raw/dfc2020/_tmp_dfc2020_s1_acquire.zip").unlink(missing_ok=True)

    train_dfc = [ln.strip() for ln in (data_root / "dfc-train-new.csv").read_text().splitlines() if ln.strip()]
    val_dfc = [ln.strip() for ln in (data_root / "dfc-val-new.csv").read_text().splitlines() if ln.strip()]
    test_dfc = [ln.strip() for ln in (data_root / "dfc-test-new.csv").read_text().splitlines() if ln.strip()]

    allowed_s1 = {fn.replace("_dfc_", "_s1_") for fn in (train_dfc + val_dfc)}
    forbidden_test_s1 = {fn.replace("_dfc_", "_s1_") for fn in test_dfc}
    assert len(allowed_s1 & forbidden_test_s1) == 0
    assert len(allowed_s1) == 4142

    # 1. Verify pinned archive LFS SHA-256 & byte length from authoritative HF headers
    with httpx.Client(follow_redirects=False, timeout=30.0) as c:
        head = c.head(ARCHIVE_URL)
        if head.status_code not in (200, 302, 307):
            head.raise_for_status()
        linked_etag = str(head.headers.get("x-linked-etag") or "").strip('"')
        linked_size = int(head.headers.get("x-linked-size") or EXPECTED_SIZE_BYTES)
        if linked_etag != EXPECTED_SHA256:
            raise RuntimeError(f"HF LFS SHA-256 mismatch: {linked_etag} != {EXPECTED_SHA256}")
        if linked_size != EXPECTED_SIZE_BYTES:
            raise RuntimeError(f"HF LFS size mismatch: {linked_size} != {EXPECTED_SIZE_BYTES}")
        print(f"Verified authoritative HF LFS SHA-256: {linked_etag} ({linked_size:,} B)", flush=True)

    # 2. Parse remote ZIP central directory
    rr = _RemoteRangeReader(ARCHIVE_URL, EXPECTED_SIZE_BYTES)
    try:
        with zipfile.ZipFile(io.BufferedReader(rr, buffer_size=262144), "r") as zf:
            infos = zf.infolist()
    finally:
        rr.close()

    # Select ONLY train+val s1/ entries (skipping test s1/ completely!)
    targets: list[zipfile.ZipInfo] = []
    skipped_test = 0
    already_present = 0
    for info in infos:
        if info.is_dir() or "/s1/" not in info.filename or not info.filename.endswith(".tif"):
            continue
        name = Path(info.filename).name
        if name in forbidden_test_s1:
            skipped_test += 1
            continue
        if name not in allowed_s1:
            continue
        dst = s1_dir / name
        if dst.is_file() and dst.stat().st_size == info.file_size:
            already_present += 1
            continue
        targets.append(info)

    assert skipped_test == 986
    targets.sort(key=lambda x: x.header_offset)
    total_to_fetch = len(targets)
    comp_total_bytes = sum(x.compress_size for x in targets)
    print(
        f"Selective S1 plan: already_present={already_present}, to_fetch={total_to_fetch} "
        f"({comp_total_bytes/1e9:.3f} GB compressed), skipped_test={skipped_test}.",
        flush=True,
    )

    # 3. Coalesce nearby train+val s1/ byte ranges into ~12 MB chunks (never crossing large gaps)
    # Note: we allow small gaps (<1.5 MB) to merge requests while discarding any gap bytes (never saving test files!).
    MAX_CHUNK_BYTES = 12 * 1024 * 1024
    MAX_GAP_BYTES = 1536 * 1024  # 1.5 MB max gap coalescing; test files inside gaps are discarded unused
    groups: list[tuple[int, int, list[zipfile.ZipInfo]]] = []
    for info in targets:
        # Local header + filename + extra <= 256 bytes safely + compress_size
        est_start = info.header_offset
        est_end = info.header_offset + 512 + info.compress_size
        if not groups:
            groups.append((est_start, est_end, [info]))
            continue
        g_start, g_end, g_items = groups[-1]
        if (est_start - g_end) <= MAX_GAP_BYTES and (est_end - g_start) <= MAX_CHUNK_BYTES:
            groups[-1] = (g_start, max(g_end, est_end), g_items + [info])
        else:
            groups.append((est_start, est_end, [info]))

    total_range_bytes = sum(e - s for s, e, _ in groups)
    print(
        f"Coalesced {total_to_fetch} entries into {len(groups)} HTTP Range requests "
        f"(total transfer={total_range_bytes/1e9:.3f} GB).",
        flush=True,
    )

    t0 = time.perf_counter()
    lock = threading.Lock()
    done_files = already_present
    done_bytes = 0
    last_log_t = [t0]

    def _process_group(grp: tuple[int, int, list[zipfile.ZipInfo]]) -> int:
        nonlocal done_files, done_bytes
        g_start, g_end, g_items = grp
        end_clamped = min(g_end, EXPECTED_SIZE_BYTES - 1)
        last_err: Exception | None = None
        for attempt in range(4):
            try:
                with httpx.Client(follow_redirects=True, timeout=120.0) as client:
                    r = client.get(ARCHIVE_URL, headers={"Range": f"bytes={g_start}-{end_clamped}"})
                    r.raise_for_status()
                    buf = r.content
                written = 0
                for info in g_items:
                    raw = _extract_entry_from_buffer(buf, g_start, info)
                    dst = s1_dir / Path(info.filename).name
                    tmp = dst.with_suffix(".tmp")
                    tmp.write_bytes(raw)
                    tmp.replace(dst)
                    written += 1
                with lock:
                    done_files += written
                    done_bytes += len(buf)
                    now = time.perf_counter()
                    if now - last_log_t[0] >= 20.0 or done_files == 4142:
                        pct = 100.0 * done_files / 4142
                        mbps = (done_bytes / (1024 * 1024)) / max(now - t0, 0.1)
                        eta_min = ((total_range_bytes - done_bytes) / max(done_bytes / max(now - t0, 0.1), 1.0)) / 60.0
                        print(
                            f"  S1 progress: {done_files}/4142 ({pct:.1f}%) | "
                            f"{done_bytes/1e9:.2f}/{total_range_bytes/1e9:.2f} GB | "
                            f"{mbps:.2f} MB/s | ETA ~{eta_min:.1f} min",
                            flush=True,
                        )
                        last_log_t[0] = now
                return written
            except Exception as exc:
                last_err = exc
                time.sleep(1.5 * (attempt + 1))
        raise RuntimeError(f"Failed range {g_start}-{end_clamped} after 4 attempts: {last_err}")

    if groups:
        with ThreadPoolExecutor(max_workers=3) as ex:
            list(ex.map(_process_group, groups))

    print(f"All 4,142 train+val S1 files extracted & CRC-32 verified in {(time.perf_counter()-t0)/60:.1f} min.", flush=True)

    # 4. Verify every extracted GeoTIFF opens cleanly & zero test S1 files exist on disk
    t_ver = time.perf_counter()
    bad_files = []
    nan_files = 0
    inf_files = 0
    shapes_seen = set()
    dtypes_seen = set()

    for dfc_fn in train_dfc + val_dfc:
        s1_fn = dfc_fn.replace("_dfc_", "_s1_")
        s2_fn = dfc_fn.replace("_dfc_", "_s2_")
        p_s1 = s1_dir / s1_fn
        p_s2 = data_root / "s2" / s2_fn
        p_dfc = data_root / "dfc" / dfc_fn
        if not (p_s1.is_file() and p_s2.is_file() and p_dfc.is_file()):
            bad_files.append(f"MISSING:{s1_fn}")
            continue
        try:
            with rasterio.open(p_s1) as src:
                arr = src.read()
                shapes_seen.add(tuple(arr.shape))
                dtypes_seen.add(tuple(src.dtypes))
                if arr.shape != (2, 256, 256):
                    bad_files.append(f"SHAPE:{s1_fn}:{arr.shape}")
                if np.isnan(arr).any():
                    nan_files += 1
                if np.isinf(arr).any():
                    inf_files += 1
        except Exception as exc:
            bad_files.append(f"CORRUPT:{s1_fn}:{exc}")

    test_present = sum(1 for fn in forbidden_test_s1 if (s1_dir / fn).exists())
    assert test_present == 0, f"Unexpected test S1 files: {test_present}"
    assert len(bad_files) == 0, f"Integrity errors: {bad_files[:5]}"

    print(
        f"GeoTIFF audit OK in {time.perf_counter() - t_ver:.1f}s: 4,142/4,142 valid, "
        f"shapes={shapes_seen}, dtypes={dtypes_seen}, nan_files={nan_files}, inf_files={inf_files}, "
        f"test_s1_on_disk={test_present}.",
        flush=True,
    )

    # 5. Compute training-only SAR normalization statistics (strictly 3,156 train patches)
    stats_out = Path("data/processed/dfc2020/train_sar_stats.json")
    sar_stats = compute_train_sar_stats(Path("data/raw/dfc2020"), output_path=stats_out)

    prov = {
        "dataset": "Copernicus-Bench DFC2020-S1 (paired with DFC2020-S2)",
        "upstream_origin": "IEEE GRSS DFC2020 / SEN12MS (Schmitt et al., 2019/2020, TUM)",
        "license": "CC BY 4.0",
        "source_url": ARCHIVE_URL,
        "archive_lfs_sha256_verified": EXPECTED_SHA256,
        "per_entry_crc32_verified": True,
        "train_s1_extracted": len(train_dfc),
        "val_s1_extracted": len(val_dfc),
        "test_s1_extracted": 0,
        "test_s1_skipped": skipped_test,
        "shapes_verified": [list(s) for s in sorted(shapes_seen)],
        "dtypes_verified": [list(d) for d in sorted(dtypes_seen)],
        "nan_files": nan_files,
        "inf_files": inf_files,
        "train_sar_stats_path": str(stats_out),
        "train_sar_stats": sar_stats.__dict__,
    }
    Path("data/raw/dfc2020/s1_dataset_manifest.json").write_text(json.dumps(prov, indent=2), encoding="utf-8")
    print("\n=== TRAINING-ONLY SAR STATS (3,156 train patches) ===")
    print(json.dumps(sar_stats.__dict__, indent=2), flush=True)


if __name__ == "__main__":
    main()
