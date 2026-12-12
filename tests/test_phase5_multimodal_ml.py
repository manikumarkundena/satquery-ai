"""Unit & CUDA smoke tests for SatQuery AI Phase V Multimodal ML Infrastructure (E1–E5, Stage G)."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
from rasterio.crs import CRS
from rasterio.transform import from_origin
import torch

from ml.datasets.dfc2020_spec import IGNORE_INDEX, NUM_CLASSES, S2_BAND_NAMES
from ml.datasets.multimodal_dataset import (
    DFC2020MultimodalDataset,
    ModalityDropoutTransform,
    MultimodalSynchronizedTransform,
    generate_synthetic_cloud_mask,
    preprocess_sar_db_patch,
)
from ml.datasets.preprocessing import TrainBandStats
from ml.evaluation.calibration import (
    ClassWiseVectorCalibrator,
    ScalarTemperatureScaler,
    compute_calibration_report,
)
from ml.inference.multimodal_adapter import (
    MultimodalDeploymentBlockedError,
    MultimodalInferenceAdapter,
)
from ml.models.multimodal_unet import build_multimodal_model
from ml.training.losses import DFC2020_INV_SQRT_CLASS_WEIGHTS, CompoundLoss
from ml.training.multimodal_config import generate_phase5_manifests


class TestPhase5ArchitecturesAndModalityDropout:
    """Verify E1–E4 forward/backward finite gradients and E4 missing-modality resilience."""

    @pytest.mark.parametrize("arch", ["e1_sar", "e2_early_fusion", "e3_dual_encoder", "e4_gated_dual"])
    def test_forward_backward_and_finite_gradients(self, arch: str) -> None:
        device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        model = build_multimodal_model(arch, optical_channels=13, sar_channels=3, num_classes=NUM_CLASSES).to(device)
        criterion = CompoundLoss(
            num_classes=NUM_CLASSES,
            ignore_index=IGNORE_INDEX,
            ce_weights=DFC2020_INV_SQRT_CLASS_WEIGHTS,
        ).to(device)

        opt = torch.randn(2, 13, 64, 64, device=device)
        sar = torch.randn(2, 3, 64, 64, device=device)
        ov = torch.ones(2, 1, 64, 64, device=device)
        sv = torch.ones(2, 1, 64, 64, device=device)
        mask = torch.randint(0, NUM_CLASSES, (2, 64, 64), device=device)
        mask[0, :8, :8] = IGNORE_INDEX

        with torch.amp.autocast(device_type=device.type, enabled=device.type == "cuda"):
            logits = model(optical=opt, sar=sar, opt_valid=ov, sar_valid=sv)
            loss, loss_dict = criterion(logits, mask)

        assert logits.shape == (2, NUM_CLASSES, 64, 64)
        assert torch.isfinite(logits).all()
        assert torch.isfinite(loss)
        assert "loss_ce" in loss_dict and "loss_dice" in loss_dict

        loss.backward()
        grad_norms = [p.grad.norm().item() for p in model.parameters() if p.grad is not None]
        assert len(grad_norms) > 0
        assert all(np.isfinite(g) for g in grad_norms)

    def test_e4_missing_modality_and_simulated_cloud_occlusion_resilience(self) -> None:
        model = build_multimodal_model("e4_gated_dual", optical_channels=13, sar_channels=3).eval()
        opt = torch.randn(1, 13, 64, 64)
        sar = torch.randn(1, 3, 64, 64)

        with torch.no_grad():
            # Optical-only (SAR masked to 0)
            out_opt_only = model(opt, torch.zeros_like(sar), torch.ones(1, 1, 64, 64), torch.zeros(1, 1, 64, 64))
            # SAR-only (Optical masked to 0)
            out_sar_only = model(torch.zeros_like(opt), sar, torch.zeros(1, 1, 64, 64), torch.ones(1, 1, 64, 64))
            # Partial simulated cloud occlusion over optical
            cloud = generate_synthetic_cloud_mask(64, 64, coverage_fraction=0.50, rng=np.random.default_rng(7))
            keep = torch.from_numpy((~cloud).astype(np.float32)).view(1, 1, 64, 64)
            out_cloudy = model(opt * keep, sar, keep, torch.ones(1, 1, 64, 64))

        for out in (out_opt_only, out_sar_only, out_cloudy):
            assert out.shape == (1, NUM_CLASSES, 64, 64)
            assert torch.isfinite(out).all()


class TestPhase5DatasetSafeguardsAndPreprocessing:
    """Verify SAR preprocessing, synchronized transforms, and untouched test-split lock."""

    def test_sar_db_preprocessing_and_ratio_channel(self) -> None:
        raw = np.zeros((2, 16, 16), dtype=np.float64)
        raw[0] = -8.0  # VV dB
        raw[1] = -15.0  # VH dB
        raw[0, 0, 0] = np.nan  # invalid pixel
        raw[0, 1, 1] = 28.0  # bright urban corner reflector clipped to +15 dB

        out, valid = preprocess_sar_db_patch(raw, include_ratio=True)
        assert out.shape == (3, 16, 16)
        assert valid.shape == (1, 16, 16)
        assert valid[0, 0, 0] == 0.0
        assert valid[0, 2, 2] == 1.0
        assert np.isclose(out[0, 1, 1], 15.0)
        assert np.isclose(out[2, 2, 2], 7.0)  # VV - VH = -8 - (-15) = +7 dB

    def test_synchronized_multimodal_transform_preserves_pixel_alignment(self) -> None:
        opt = torch.zeros(13, 32, 32)
        sar = torch.zeros(3, 32, 32)
        ov = torch.ones(1, 32, 32)
        sv = torch.ones(1, 32, 32)
        mask = torch.zeros(32, 32, dtype=torch.long)
        # Mark unique corner pixel (0, 3) across all tensors
        opt[:, 0, 3] = 9.0
        sar[:, 0, 3] = 9.0
        ov[:, 0, 3] = 0.0
        sv[:, 0, 3] = 0.0
        mask[0, 3] = 7

        tf = MultimodalSynchronizedTransform(hflip_prob=1.0, vflip_prob=0.0, rot90=True)
        o2, s2, ov2, sv2, m2 = tf(opt, sar, ov, sv, mask)
        pos_m = (m2 == 7).nonzero(as_tuple=False)[0]
        r, c = int(pos_m[0]), int(pos_m[1])
        assert float(o2[0, r, c]) == 9.0
        assert float(s2[0, r, c]) == 9.0
        assert float(ov2[0, r, c]) == 0.0
        assert float(sv2[0, r, c]) == 0.0

    def test_dataset_strictly_blocks_untouched_test_split(self) -> None:
        stats = TrainBandStats.load(Path("data/processed/dfc2020/train_band_stats.json"))
        with pytest.raises(PermissionError, match="strictly locked"):
            DFC2020MultimodalDataset(
                data_dir="data/raw/dfc2020",
                split="test",
                optical_stats=stats,
                allow_test_split=False,
            )


class TestPhase5CalibrationAndStageGAdapter:
    """Verify E5 class-wise calibration metrics and Stage G untrained-model deployment lock."""

    def test_classwise_vector_calibration_reduces_asymmetric_overconfidence(self) -> None:
        torch.manual_seed(42)
        n = 4000
        targets = torch.randint(0, NUM_CLASSES, (n,))
        # Synthetic logits with class-dependent overconfidence bias (class 3 inflated like Wetlands)
        logits = torch.randn(n, NUM_CLASSES) * 0.8
        logits[torch.arange(n), targets] += 2.2
        logits[:, 3] += 1.6  # overconfident minority bias

        raw_rep = compute_calibration_report(logits, targets, method="raw")
        scaler = ScalarTemperatureScaler()
        scaler.fit(logits, targets)
        vec = ClassWiseVectorCalibrator(num_classes=NUM_CLASSES, fit_bias=True)
        vec.fit(logits, targets)

        with torch.no_grad():
            vec_rep = compute_calibration_report(vec(logits), targets, method="vector_calibrated")

        assert vec_rep.nll < raw_rep.nll
        assert vec_rep.ece_15bin < raw_rep.ece_15bin
        assert len(vec_rep.risk_coverage_curve) == 7
        assert len(vec_rep.per_class_calibration) == NUM_CLASSES

    def test_stage_g_adapter_blocks_untrained_model_and_flags_sar_domain_shift(self, tmp_path: Path) -> None:
        adapter = MultimodalInferenceAdapter(multimodal_checkpoint_path=None)
        crs = CRS.from_epsg(32632)
        tf = from_origin(690000.0, 5335000.0, 10.0, 10.0)

        audit = adapter.audit_inputs(
            optical_stack_chw=np.ones((13, 32, 32), dtype=np.float32),
            optical_band_names=S2_BAND_NAMES,
            optical_crs=crs,
            optical_transform=tf,
            optical_date="2026-09-29",
            sar_vv_vh_db=np.full((2, 32, 32), -10.0, dtype=np.float32),
            sar_radiometric_domain="gamma0_rtc_db",
            sar_crs=crs,
            sar_transform=tf,
            sar_date="2026-10-15",
        )
        assert audit.ready_for_inference is False
        assert audit.checkpoint_verified is False
        assert audit.optical_band_parity is True
        assert audit.spatial_aligned is True
        assert audit.temporal_gap_days == 16
        assert audit.sar_domain_shift_warning is not None
        assert "gamma0_dB" in audit.sar_domain_shift_warning

        with pytest.raises(MultimodalDeploymentBlockedError):
            adapter.predict()

    def test_manifest_generation(self, tmp_path: Path) -> None:
        saved = generate_phase5_manifests(tmp_path)
        assert set(saved.keys()) == {"E1", "E2", "E3", "E4"}
        for p in saved.values():
            assert p.is_file()
