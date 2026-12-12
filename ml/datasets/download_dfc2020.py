"""Reproducible downloader for the Copernicus-Bench DFC2020-S2 dataset.

Supports two modes:
1. `sample`: Streams only the official split manifests and a deterministic subset
   of Sentinel-2 + DFC label GeoTIFF pairs via HTTP Range requests (fast, low disk/RAM).
2. `full`: Downloads the full archive, verifies its SHA-256 checksum, and extracts
   the Sentinel-2 imagery, DFC labels, and official split CSVs.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import io
import json
import logging
from pathlib import Path
import shutil
import subprocess
import sys
import time
import zipfile

# Allow direct execution as `python ml/datasets/download_dfc2020.py`
_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from ml.datasets.dfc2020_spec import (  # noqa: E402
    COPERNICUS_BENCH_DFC2020_SHA256,
    COPERNICUS_BENCH_DFC2020_SIZE_BYTES,
    COPERNICUS_BENCH_DFC2020_URL,
    DATASET_SUBDIR,
    SPLIT_FILES,
)

logger = logging.getLogger("satquery.download_dfc2020")


class BufferedHTTPRangeFile(io.RawIOBase):
    """Seekable read-only file-like object backed by HTTP Range requests via curl."""

    def __init__(
        self,
        url: str,
        total_size: int,
        chunk_size: int = 1024 * 1024,
        max_retries: int = 5,
    ) -> None:
        self.url = url
        self.total_size = total_size
        self.chunk_size = chunk_size
        self.max_retries = max_retries
        self._pos = 0
        self._chunk_cache: dict[int, bytes] = {}
        self._cache_order: list[int] = []
        self._max_cached_chunks = 16

    def readable(self) -> bool:
        return True

    def seekable(self) -> bool:
        return True

    def seek(self, offset: int, whence: int = io.SEEK_SET) -> int:
        if whence == io.SEEK_SET:
            new_pos = offset
        elif whence == io.SEEK_CUR:
            new_pos = self._pos + offset
        elif whence == io.SEEK_END:
            new_pos = self.total_size + offset
        else:
            raise ValueError(f"Unsupported whence: {whence}")
        if new_pos < 0:
            raise ValueError("Cannot seek before start of stream")
        self._pos = new_pos
        return self._pos

    def tell(self) -> int:
        return self._pos

    def _fetch_range(self, start: int, end: int) -> bytes:
        last_err: Exception | None = None
        for attempt in range(self.max_retries):
            try:
                return subprocess.check_output(
                    [
                        "curl",
                        "-fsSL",
                        "--retry",
                        "3",
                        "--retry-delay",
                        "1",
                        "-r",
                        f"{start}-{end}",
                        self.url,
                    ],
                    stderr=subprocess.PIPE,
                )
            except subprocess.CalledProcessError as exc:
                last_err = exc
                wait_s = min(10.0, 1.5 * (attempt + 1))
                logger.warning(
                    "HTTP range %d-%d failed (attempt %d/%d); retrying in %.1fs",
                    start,
                    end,
                    attempt + 1,
                    self.max_retries,
                    wait_s,
                )
                time.sleep(wait_s)
        raise RuntimeError(
            f"Failed to fetch bytes {start}-{end} from {self.url}"
        ) from last_err

    def readinto(self, buffer: bytearray | memoryview) -> int:
        n = len(buffer)
        if self._pos >= self.total_size or n == 0:
            return 0

        if n <= self.chunk_size:
            chunk_id = self._pos // self.chunk_size
            if chunk_id not in self._chunk_cache:
                cstart = chunk_id * self.chunk_size
                cend = min(self.total_size - 1, cstart + self.chunk_size - 1)
                self._chunk_cache[chunk_id] = self._fetch_range(cstart, cend)
                self._cache_order.append(chunk_id)
                if len(self._cache_order) > self._max_cached_chunks:
                    evict = self._cache_order.pop(0)
                    self._chunk_cache.pop(evict, None)

            offset = self._pos - chunk_id * self.chunk_size
            chunk = self._chunk_cache[chunk_id]
            data = chunk[offset : offset + n]
            if data:
                buffer[: len(data)] = data
                self._pos += len(data)
                return len(data)

        end = min(self.total_size - 1, self._pos + n - 1)
        data = self._fetch_range(self._pos, end)
        buffer[: len(data)] = data
        self._pos += len(data)
        return len(data)


def _select_evenly_spaced(items: list[str], count: int) -> list[str]:
    """Select `count` deterministic evenly-spaced items without changing order."""
    if count <= 0:
        return []
    if count >= len(items):
        return list(items)
    step = len(items) / count
    indices = sorted({int(i * step) for i in range(count)})
    return [items[i] for i in indices]


def _write_manifest(
    root: Path,
    mode: str,
    selected_by_split: dict[str, list[str]],
    include_s1: bool,
) -> Path:
    manifest = {
        "dataset": "Copernicus-Bench DFC2020-S2",
        "source_url": COPERNICUS_BENCH_DFC2020_URL,
        "archive_sha256": COPERNICUS_BENCH_DFC2020_SHA256,
        "archive_size_bytes": COPERNICUS_BENCH_DFC2020_SIZE_BYTES,
        "mode": mode,
        "include_s1": include_s1,
        "downloaded_at_utc": datetime.now(timezone.utc).isoformat(),
        "splits": {
            split: {
                "csv_file": SPLIT_FILES[split],
                "downloaded_count": len(files),
                "sample_files": files[:10],
            }
            for split, files in selected_by_split.items()
        },
    }
    manifest_path = root / "dataset_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest_path


def download_sample(
    root: Path,
    train_count: int = 24,
    val_count: int = 12,
    test_count: int = 12,
    url: str = COPERNICUS_BENCH_DFC2020_URL,
    total_size: int = COPERNICUS_BENCH_DFC2020_SIZE_BYTES,
    overwrite: bool = False,
) -> Path:
    """Download official split CSVs and a deterministic sample of S2 + DFC pairs."""
    dataset_dir = root / DATASET_SUBDIR
    (dataset_dir / "s2").mkdir(parents=True, exist_ok=True)
    (dataset_dir / "dfc").mkdir(parents=True, exist_ok=True)

    counts = {"train": train_count, "val": val_count, "test": test_count}
    selected_by_split: dict[str, list[str]] = {}

    logger.info("Connecting to remote DFC2020 archive via HTTP Range...")
    remote_file = BufferedHTTPRangeFile(url=url, total_size=total_size)

    with zipfile.ZipFile(remote_file) as zf:
        # 1. Always preserve official split CSVs verbatim
        for split, csv_name in SPLIT_FILES.items():
            zip_csv_path = f"{DATASET_SUBDIR}/{csv_name}"
            local_csv_path = dataset_dir / csv_name
            raw_csv = zf.read(zip_csv_path)
            local_csv_path.write_bytes(raw_csv)

            all_lines = [
                line.strip()
                for line in raw_csv.decode("utf-8").splitlines()
                if line.strip()
            ]
            selected = _select_evenly_spaced(all_lines, counts[split])
            selected_by_split[split] = selected
            logger.info(
                "Split '%s': official=%d patches, selected=%d sample patches",
                split,
                len(all_lines),
                len(selected),
            )

        # 2. Extract selected S2 + DFC GeoTIFF pairs
        total_to_fetch = sum(len(v) for v in selected_by_split.values())
        fetched = 0
        for split, fnames in selected_by_split.items():
            for fname in fnames:
                s2_fname = fname.replace("dfc", "s2")
                s2_out = dataset_dir / "s2" / s2_fname
                dfc_out = dataset_dir / "dfc" / fname

                if overwrite or not s2_out.exists():
                    s2_out.write_bytes(zf.read(f"{DATASET_SUBDIR}/s2/{s2_fname}"))
                if overwrite or not dfc_out.exists():
                    dfc_out.write_bytes(zf.read(f"{DATASET_SUBDIR}/dfc/{fname}"))

                fetched += 1
                if fetched % 10 == 0 or fetched == total_to_fetch:
                    logger.info("Fetched %d/%d sample pairs", fetched, total_to_fetch)

    manifest_path = _write_manifest(
        root=root,
        mode="sample",
        selected_by_split=selected_by_split,
        include_s1=False,
    )
    logger.info("Sample download complete. Manifest: %s", manifest_path)
    return manifest_path


def _verify_sha256(path: Path, expected_sha256: str) -> None:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(8 * 1024 * 1024):
            h.update(chunk)
    actual = h.hexdigest()
    if actual != expected_sha256:
        raise ValueError(
            f"SHA-256 mismatch for {path}: expected {expected_sha256}, got {actual}"
        )


def _curl_download_byte_range(
    url: str,
    dest_path: Path,
    start_byte: int,
    end_byte: int,
    max_retries: int = 12,
) -> None:
    """Resumably download [start_byte, end_byte] inclusive into dest_path using HTTP/1.1."""
    expected_len = end_byte - start_byte + 1
    dest_path.parent.mkdir(parents=True, exist_ok=True)

    for attempt in range(max_retries):
        existing = dest_path.stat().st_size if dest_path.exists() else 0
        if existing >= expected_len:
            if existing > expected_len:
                with dest_path.open("r+b") as f:
                    f.truncate(expected_len)
            return

        cur_start = start_byte + existing
        tmp_chunk = dest_path.with_suffix(dest_path.suffix + ".part")
        if tmp_chunk.exists():
            tmp_chunk.unlink()

        cmd = [
            "curl",
            "-fL",
            "--http1.1",
            "--speed-limit",
            "20000",
            "--speed-time",
            "30",
            "-r",
            f"{cur_start}-{end_byte}",
            "-o",
            str(tmp_chunk),
            url,
        ]
        rc = subprocess.run(cmd, check=False).returncode
        if tmp_chunk.exists() and tmp_chunk.stat().st_size > 0:
            with dest_path.open("ab") as dst, tmp_chunk.open("rb") as src:
                shutil.copyfileobj(src, dst, length=1024 * 1024)
            tmp_chunk.unlink()

        new_size = dest_path.stat().st_size if dest_path.exists() else 0
        if new_size >= expected_len:
            if new_size > expected_len:
                with dest_path.open("r+b") as f:
                    f.truncate(expected_len)
            return

        wait_s = min(15.0, 2.0 * (attempt + 1))
        logger.warning(
            "Range %d-%d paused at %d/%d bytes (rc=%d, attempt %d/%d); retrying in %.0fs...",
            start_byte,
            end_byte,
            new_size,
            expected_len,
            rc,
            attempt + 1,
            max_retries,
            wait_s,
        )
        time.sleep(wait_s)

    raise RuntimeError(f"Failed to download byte range {start_byte}-{end_byte}")


class SplitArchiveFile(io.RawIOBase):
    """Virtual seekable archive backed by [head_path (0..head_end), tail_path (tail_start..size-1)]."""

    def __init__(
        self,
        total_size: int,
        head_path: Path,
        head_len: int,
        tail_path: Path,
        tail_start: int,
    ) -> None:
        self.total_size = total_size
        self.head_f = head_path.open("rb")
        self.head_len = head_len
        self.tail_f = tail_path.open("rb")
        self.tail_start = tail_start
        self._pos = 0

    def readable(self) -> bool:
        return True

    def seekable(self) -> bool:
        return True

    def seek(self, offset: int, whence: int = io.SEEK_SET) -> int:
        if whence == io.SEEK_SET:
            self._pos = offset
        elif whence == io.SEEK_CUR:
            self._pos += offset
        elif whence == io.SEEK_END:
            self._pos = self.total_size + offset
        else:
            raise ValueError(f"Unsupported whence: {whence}")
        if self._pos < 0:
            raise ValueError("Cannot seek before start")
        return self._pos

    def tell(self) -> int:
        return self._pos

    def readinto(self, buffer: bytearray | memoryview) -> int:
        n = len(buffer)
        if self._pos >= self.total_size or n == 0:
            return 0
        if self._pos < self.head_len:
            to_read = min(n, self.head_len - self._pos)
            self.head_f.seek(self._pos)
            data = self.head_f.read(to_read)
        elif self._pos >= self.tail_start:
            to_read = min(n, self.total_size - self._pos)
            self.tail_f.seek(self._pos - self.tail_start)
            data = self.tail_f.read(to_read)
        else:
            raise OSError(f"Attempted read in skipped s1 gap at offset {self._pos}")
        buffer[: len(data)] = data
        self._pos += len(data)
        return len(data)

    def close(self) -> None:
        self.head_f.close()
        self.tail_f.close()
        super().close()


def download_s2_only(
    root: Path,
    keep_slices: bool = False,
    url: str = COPERNICUS_BENCH_DFC2020_URL,
    total_size: int = COPERNICUS_BENCH_DFC2020_SIZE_BYTES,
) -> Path:
    """Download all 5,128 S2 + DFC pairs + official CSVs, skipping unused 4.96 GB S1 SAR."""
    root.mkdir(parents=True, exist_ok=True)
    logger.info("Reading remote zip layout to isolate S2 + DFC + CSV byte ranges...")
    remote_file = BufferedHTTPRangeFile(url=url, total_size=total_size)
    with zipfile.ZipFile(remote_file) as zf:
        s1_offsets = [
            info.header_offset
            for info in zf.infolist()
            if not info.is_dir() and f"{DATASET_SUBDIR}/s1/" in info.filename
        ]
        dfc_offsets = [
            info.header_offset
            for info in zf.infolist()
            if not info.is_dir()
            and (
                f"{DATASET_SUBDIR}/dfc/" in info.filename
                or info.filename.endswith("dfc-test-new.csv")
            )
        ]

    # Head slice covers bytes 0 .. just before s1/ starts; tail covers dfc-test-new.csv + dfc/ + EOCD
    head_end = min(s1_offsets) - 1
    head_len = head_end + 1
    tail_start = min(dfc_offsets)

    head_path = root / "dfc2020.zip"  # Reuses any partial dfc2020.zip already downloaded
    tail_path = root / "dfc2020_tail.bin"

    logger.info(
        "Downloading S2+CSV head slice (%.2f GB) and DFC+EOCD tail slice (%.2f MB)...",
        head_len / 1e9,
        (total_size - tail_start) / 1e6,
    )
    _curl_download_byte_range(url, head_path, 0, head_end)
    _curl_download_byte_range(url, tail_path, tail_start, total_size - 1)

    logger.info("Extracting and CRC-verifying all S2, DFC, and CSV entries...")
    with SplitArchiveFile(total_size, head_path, head_len, tail_path, tail_start) as sf:
        with zipfile.ZipFile(sf, "r") as zf:
            members = [
                m
                for m in zf.infolist()
                if not m.is_dir() and f"{DATASET_SUBDIR}/s1/" not in m.filename
            ]
            for idx, member in enumerate(members, start=1):
                target = root / member.filename
                target.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(member) as src, target.open("wb") as dst:
                    shutil.copyfileobj(src, dst, length=1024 * 1024)
                if idx % 2000 == 0 or idx == len(members):
                    logger.info("Extracted %d/%d files", idx, len(members))

    if not keep_slices:
        head_path.unlink(missing_ok=True)
        tail_path.unlink(missing_ok=True)

    dataset_dir = root / DATASET_SUBDIR
    selected_by_split: dict[str, list[str]] = {}
    for split, csv_name in SPLIT_FILES.items():
        csv_path = dataset_dir / csv_name
        selected_by_split[split] = [
            line.strip()
            for line in csv_path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]

    manifest_path = _write_manifest(
        root=root,
        mode="s2-only",
        selected_by_split=selected_by_split,
        include_s1=False,
    )
    logger.info("Full S2+DFC dataset ready. Manifest: %s", manifest_path)
    return manifest_path


def download_full(
    root: Path,
    include_s1: bool = False,
    keep_zip: bool = False,
    url: str = COPERNICUS_BENCH_DFC2020_URL,
    expected_sha256: str = COPERNICUS_BENCH_DFC2020_SHA256,
) -> Path:
    """Download the full DFC2020 archive, verify SHA-256, and extract selected modalities."""
    root.mkdir(parents=True, exist_ok=True)
    zip_path = root / "dfc2020.zip"

    logger.info("Downloading full archive to %s (8.75 GB)...", zip_path)
    subprocess.check_call(["curl", "-fL", "-C", "-", "-o", str(zip_path), url])

    logger.info("Verifying SHA-256 checksum...")
    _verify_sha256(zip_path, expected_sha256)

    logger.info("Extracting archive to %s (include_s1=%s)...", root, include_s1)
    selected_by_split: dict[str, list[str]] = {}
    with zipfile.ZipFile(zip_path, "r") as zf:
        for member in zf.infolist():
            if member.is_dir():
                continue
            if not include_s1 and f"{DATASET_SUBDIR}/s1/" in member.filename:
                continue
            target = root / member.filename
            target.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(member) as src, target.open("wb") as dst:
                shutil.copyfileobj(src, dst, length=1024 * 1024)

    dataset_dir = root / DATASET_SUBDIR
    for split, csv_name in SPLIT_FILES.items():
        csv_path = dataset_dir / csv_name
        selected_by_split[split] = [
            line.strip()
            for line in csv_path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]

    if not keep_zip:
        zip_path.unlink()

    manifest_path = _write_manifest(
        root=root,
        mode="full",
        selected_by_split=selected_by_split,
        include_s1=include_s1,
    )
    logger.info("Full download complete. Manifest: %s", manifest_path)
    return manifest_path


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Download Copernicus-Bench DFC2020-S2")
    parser.add_argument(
        "--root",
        type=Path,
        default=Path("data/raw/dfc2020"),
        help="Destination root directory (default: data/raw/dfc2020)",
    )
    parser.add_argument(
        "--mode",
        choices=("sample", "s2-only", "full"),
        default="sample",
        help="Download sample subset, full S2+DFC (skipping S1), or full 8.75 GB archive",
    )
    parser.add_argument("--train-count", type=int, default=24)
    parser.add_argument("--val-count", type=int, default=12)
    parser.add_argument("--test-count", type=int, default=12)
    parser.add_argument("--include-s1", action="store_true")
    parser.add_argument("--keep-zip", action="store_true")
    parser.add_argument("--overwrite", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    args = parse_args(argv)
    if args.mode == "sample":
        download_sample(
            root=args.root,
            train_count=args.train_count,
            val_count=args.val_count,
            test_count=args.test_count,
            overwrite=args.overwrite,
        )
    elif args.mode == "s2-only":
        download_s2_only(
            root=args.root,
            keep_slices=args.keep_zip,
        )
    else:
        download_full(
            root=args.root,
            include_s1=args.include_s1,
            keep_zip=args.keep_zip,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

