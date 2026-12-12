"""Automated unit tests for Milestone 2 ML preprocessing, U-Net, and metrics."""

from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

import numpy as np
import rasterio
from rasterio.transform import from_origin
import torch
import torch.nn as nn

from ml.configs.experiment_config import ExperimentConfig
from ml.datasets.dfc2020_dataset import DFC2020SegmentationDataset
from ml.datasets.dfc2020_spec import (
    DATASET_SUBDIR,
    IGNORE_INDEX,
    NUM_CLASSES,
    S2_BAND_NAMES,
    SPLIT_FILES,
)
from ml.datasets.preprocessing import (
    SynchronizedTransform,
    compute_train_band_stats,
    normalize_s2_image,
)
from ml.evaluation.metrics import SegmentationMetricAccumulator
from ml.models.unet import UNet
from ml.training.train import run_one_batch_smoke_test


def _write_tif(path: Path, arr: np.ndarray) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    c, h, w = arr.shape
    with rasterio.open(
        path,
        "w",
        driver="GTiff",
        height=h,
        width=w,
        count=c,
        dtype=arr.dtype,
        crs="EPSG:32632",
        transform=from_origin(500000.0, 5000000.0, 10.0, 10.0),
    ) as dst:
        dst.write(arr)


class TestPreprocessing(unittest.TestCase):
    def test_train_only_stats_and_b10_scaling(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ds_dir = root / DATASET_SUBDIR
            (ds_dir / SPLIT_FILES["train"]).parent.mkdir(parents=True, exist_ok=True)
            (ds_dir / SPLIT_FILES["train"]).write_text(
                "ROIs0000_test_dfc_0_p1.tif\n", encoding="utf-8"
            )
            (ds_dir / SPLIT_FILES["val"]).write_text(
                "ROIs0000_test_dfc_0_p2.tif\n", encoding="utf-8"
            )

            rng = np.random.default_rng(7)
            train_s2 = rng.integers(800, 2200, size=(13, 32, 32), dtype=np.uint16)
            # Realistic low B10 cirrus band (index 10)
            train_s2[10] = rng.integers(5, 25, size=(32, 32), dtype=np.uint16)
            train_dfc = np.ones((1, 32, 32), dtype=np.int32)

            # Extreme val sample that MUST NOT leak into train_stats
            val_s2 = np.full((13, 32, 32), 9999, dtype=np.uint16)
            val_dfc = np.full((1, 32, 32), 10, dtype=np.int32)

            _write_tif(ds_dir / "s2/ROIs0000_test_s2_0_p1.tif", train_s2)
            _write_tif(ds_dir / "dfc/ROIs0000_test_dfc_0_p1.tif", train_dfc)
            _write_tif(ds_dir / "s2/ROIs0000_test_s2_0_p2.tif", val_s2)
            _write_tif(ds_dir / "dfc/ROIs0000_test_dfc_0_p2.tif", val_dfc)

            stats_path = root / "train_stats.json"
            stats = compute_train_band_stats(root, clip_max_dn=10000.0, output_path=stats_path)
            self.assertEqual(stats.num_samples, 1)
            self.assertLess(stats.mean_dn[10], 30.0)  # B10 unaffected by val 9999

            mean, std = stats.select_mean_std(S2_BAND_NAMES)
            z_norm = normalize_s2_image(train_s2, norm_mode="zscore", mean_dn=mean, std_dn=std)
            s10k = normalize_s2_image(train_s2, norm_mode="scale_10k")

            # Z-score puts B10 on unit scale while scale_10k collapses B10 near 0.001
            self.assertAlmostEqual(float(z_norm[10].mean()), 0.0, places=4)
            self.assertAlmostEqual(float(z_norm[10].std()), 1.0, places=2)
            self.assertLess(float(s10k[10].std()), 0.002)

    def test_synchronized_transform_alignment(self) -> None:
        img = torch.zeros((3, 16, 16), dtype=torch.float32)
        mask = torch.zeros((16, 16), dtype=torch.long)
        # Mark a unique asymmetric corner pattern on both image and mask
        img[:, 0:3, 0:5] = 1.0
        mask[0:3, 0:5] = 4
        mask[15, 15] = IGNORE_INDEX

        tf = SynchronizedTransform(hflip_prob=1.0, vflip_prob=0.0, rot90=True, seed=123)
        for _ in range(5):
            img_t, mask_t = tf(img, mask)
            # Wherever mask == 4, image must be 1.0; elsewhere 0.0
            self.assertTrue(torch.all(img_t[0][mask_t == 4] == 1.0))
            self.assertTrue(torch.all(img_t[0][mask_t == 0] == 0.0))
            self.assertEqual(int((mask_t == IGNORE_INDEX).sum()), 1)


class TestUNetModel(unittest.TestCase):
    def test_forward_backward_rgb_and_ms13(self) -> None:
        for in_ch in (3, 13):
            for bilinear in (True, False):
                model = UNet(
                    in_channels=in_ch,
                    num_classes=NUM_CLASSES,
                    base_channels=16,
                    bilinear=bilinear,
                )
                x = torch.randn(2, in_ch, 64, 64)
                y = torch.randint(0, NUM_CLASSES, (2, 64, 64), dtype=torch.long)
                y[:, :8, :8] = IGNORE_INDEX

                logits = model(x)
                self.assertEqual(tuple(logits.shape), (2, NUM_CLASSES, 64, 64))

                loss = nn.CrossEntropyLoss(ignore_index=IGNORE_INDEX)(logits, y)
                self.assertTrue(torch.isfinite(loss))
                loss.backward()

                has_grad = any(
                    p.grad is not None and float(p.grad.abs().sum()) > 0.0
                    for p in model.parameters()
                )
                self.assertTrue(has_grad)


class TestMetrics(unittest.TestCase):
    def test_confusion_matrix_and_ignore_index(self) -> None:
        acc = SegmentationMetricAccumulator(num_classes=8, ignore_index=255)
        # 2x2 target: [0, 1; 255, 7], pred: [0, 0; 3, 7]
        target = np.array([[0, 1], [255, 7]], dtype=np.int64)
        pred = np.array([[0, 0], [3, 7]], dtype=np.int64)
        acc.update(pred, target)
        m = acc.compute()

        # Valid pixels = 3 (0->0 TP, 1->0 FP_0/FN_1, 7->7 TP). Ignored = 1.
        self.assertEqual(m["valid_pixels"], 3)
        self.assertEqual(m["ignored_pixels"], 1)
        self.assertAlmostEqual(m["overall_accuracy"], 2.0 / 3.0, places=5)
        # Class 0: TP=1, FP=1, FN=0 -> IoU=0.5, Prec=0.5, Rec=1.0
        self.assertAlmostEqual(m["per_class"]["Forest"]["iou"], 0.5, places=5)
        # Class 1: TP=0, FP=0, FN=1 -> IoU=0.0
        self.assertAlmostEqual(m["per_class"]["Shrubland"]["iou"], 0.0, places=5)
        # Class 7: TP=1, FP=0, FN=0 -> IoU=1.0
        self.assertAlmostEqual(m["per_class"]["Water"]["iou"], 1.0, places=5)
        # mIoU over classes with union > 0 (classes 0, 1, 7) = (0.5 + 0.0 + 1.0) / 3 = 0.5
        self.assertAlmostEqual(m["miou"], 0.5, places=5)


class TestEndToEndSyntheticSmoke(unittest.TestCase):
    def test_dataset_and_one_batch_smoke(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ds_dir = root / DATASET_SUBDIR
            (ds_dir / SPLIT_FILES["train"]).parent.mkdir(parents=True, exist_ok=True)
            (ds_dir / SPLIT_FILES["train"]).write_text(
                "ROIs0000_test_dfc_0_p1.tif\nROIs0000_test_dfc_0_p2.tif\n",
                encoding="utf-8",
            )
            (ds_dir / SPLIT_FILES["val"]).write_text(
                "ROIs0000_test_dfc_0_p3.tif\n", encoding="utf-8"
            )
            (ds_dir / SPLIT_FILES["test"]).write_text(
                "ROIs0000_test_dfc_0_p4.tif\n", encoding="utf-8"
            )

            rng = np.random.default_rng(11)
            for pid in ("p1", "p2", "p3", "p4"):
                s2 = rng.integers(100, 3000, size=(13, 64, 64), dtype=np.uint16)
                dfc = rng.choice([1, 4, 6, 7, 10], size=(1, 64, 64)).astype(np.int32)
                _write_tif(ds_dir / f"s2/ROIs0000_test_s2_0_{pid}.tif", s2)
                _write_tif(ds_dir / f"dfc/ROIs0000_test_dfc_0_{pid}.tif", dfc)

            stats_path = root / "stats.json"
            stats = compute_train_band_stats(root, output_path=stats_path)
            ds_rgb = DFC2020SegmentationDataset(
                root, split="train", band_preset="rgb", norm_mode="zscore", train_stats=stats
            )
            ds_ms = DFC2020SegmentationDataset(
                root, split="train", band_preset="ms13", norm_mode="zscore", train_stats=stats
            )
            self.assertEqual(tuple(ds_rgb[0]["image"].shape), (3, 64, 64))
            self.assertEqual(tuple(ds_ms[0]["image"].shape), (13, 64, 64))

            cfg = ExperimentConfig(
                run_name="synthetic_smoke",
                band_preset="ms13",
                data_dir=str(root),
                stats_path=str(stats_path),
                base_channels=16,
                batch_size=2,
                num_workers=0,
                use_amp=False,
            )
            res = run_one_batch_smoke_test(cfg)
            self.assertEqual(res["image_shape"], [2, 13, 64, 64])
            self.assertEqual(res["logits_shape"], [2, 8, 64, 64])


if __name__ == "__main__":
    unittest.main()
