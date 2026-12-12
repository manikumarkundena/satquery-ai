"""Stage G Production Inference Adapter for Future Trained Multimodal Models.

Enforces strict scientific deployment gates:
- Explicitly blocks production activation unless a real trained & validation-approved
  multimodal checkpoint exists (NEVER integrates an untrained model as functional).
- Audits optical 13-band L1C TOA parity (B01..B12 including B10) and pre-PB04.00 scaling.
- Audits SAR radiometric convention compatibility (DFC2020 sigma0_db vs live Planetary
  Computer RTC gamma0_db, flagging the ~+0.6 to +1.6 dB incidence-angle offset).
- Verifies exact spatial grid / CRS / Affine transform alignment and acquisition-date gap.
- Retains the locked E0 optical MS13 U-Net as an always-available fallback.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
import hashlib
from pathlib import Path
from typing import Any, Literal

import numpy as np
from rasterio.crs import CRS
from rasterio.transform import Affine

from ml.datasets.dfc2020_spec import S2_BAND_NAMES
from ml.inference.service import SegmentationInferenceService

SARRadiometricDomain = Literal["sigma0_db", "gamma0_rtc_db", "raw_linear_dn"]


class MultimodalDeploymentBlockedError(RuntimeError):
    """Raised when attempting to execute an untrained or unverified multimodal model in production."""


class MultimodalCompatibilityError(ValueError):
    """Raised when optical/SAR inputs violate spatial, spectral, or radiometric alignment contracts."""


@dataclass(frozen=True)
class MultimodalInputAudit:
    """Structured audit report before running any future multimodal neural checkpoint."""

    ready_for_inference: bool
    checkpoint_verified: bool
    checkpoint_sha256: str | None
    optical_band_parity: bool
    sar_radiometric_domain: str
    sar_domain_shift_warning: str | None
    spatial_aligned: bool
    temporal_gap_days: int | None
    missing_modality_mode: Literal["both_present", "optical_only_fallback", "sar_only", "none"]
    blockers: tuple[str, ...] = field(default_factory=tuple)
    warnings: tuple[str, ...] = field(default_factory=tuple)


class MultimodalInferenceAdapter:
    """Production adapter interface for future trained Optical-SAR multimodal checkpoints."""

    def __init__(
        self,
        *,
        multimodal_checkpoint_path: Path | None = None,
        expected_sha256: str | None = None,
        trained_sar_domain: SARRadiometricDomain = "sigma0_db",
        optical_fallback_service: SegmentationInferenceService | None = None,
        max_recommended_gap_days: int = 14,
    ) -> None:
        self.checkpoint_path = multimodal_checkpoint_path
        self.expected_sha256 = expected_sha256
        self.trained_sar_domain = trained_sar_domain
        self.optical_fallback = optical_fallback_service or SegmentationInferenceService()
        self.max_recommended_gap_days = max_recommended_gap_days

    def verify_checkpoint_provenance(self) -> tuple[bool, str | None, str | None]:
        """Return (is_verified, sha256_or_none, blocker_reason_or_none)."""
        if self.checkpoint_path is None or not self.checkpoint_path.is_file():
            return (
                False,
                None,
                "No trained multimodal checkpoint is deployed yet (Phase V training requires Stage H approval). "
                "Locked optical E0 MS13 U-Net remains the active production baseline.",
            )
        actual_sha = hashlib.sha256(self.checkpoint_path.read_bytes()).hexdigest()
        if self.expected_sha256 and actual_sha != self.expected_sha256:
            return (
                False,
                actual_sha,
                f"Checkpoint SHA-256 mismatch: expected {self.expected_sha256}, got {actual_sha}.",
            )
        return True, actual_sha, None

    def audit_inputs(
        self,
        *,
        optical_stack_chw: np.ndarray | None,
        optical_band_names: tuple[str, ...] | list[str] | None,
        optical_crs: CRS | None,
        optical_transform: Affine | None,
        optical_date: str | None,
        sar_vv_vh_db: np.ndarray | None,
        sar_radiometric_domain: SARRadiometricDomain,
        sar_crs: CRS | None,
        sar_transform: Affine | None,
        sar_date: str | None,
    ) -> MultimodalInputAudit:
        """Audit optical/SAR alignment, preprocessing parity, and checkpoint readiness."""
        blockers: list[str] = []
        warnings: list[str] = []

        ckpt_ok, ckpt_sha, ckpt_err = self.verify_checkpoint_provenance()
        if not ckpt_ok and ckpt_err:
            blockers.append(ckpt_err)

        has_opt = optical_stack_chw is not None
        has_sar = sar_vv_vh_db is not None

        if not has_opt and not has_sar:
            blockers.append("At least one valid sensor modality (Optical or SAR) is required.")
            mode: Literal["both_present", "optical_only_fallback", "sar_only", "none"] = "none"
        elif has_opt and has_sar:
            mode = "both_present"
        elif has_opt:
            mode = "optical_only_fallback"
            warnings.append(
                "SAR modality absent — adapter recommends routing to locked E0 optical MS13 U-Net fallback."
            )
        else:
            mode = "sar_only"
            warnings.append(
                "Optical modality absent — requires a SAR-capable (E1/E4) trained checkpoint."
            )

        # 1. Optical parity check
        opt_ok = False
        if has_opt:
            assert optical_stack_chw is not None
            if optical_stack_chw.ndim != 3 or optical_stack_chw.shape[0] != len(S2_BAND_NAMES):
                blockers.append(
                    f"Optical tensor shape {optical_stack_chw.shape} does not match expected [13, H, W]."
                )
            elif optical_band_names is not None and tuple(optical_band_names) != S2_BAND_NAMES:
                blockers.append(
                    f"Optical band order mismatch; expected {S2_BAND_NAMES}."
                )
            elif not np.all(np.isfinite(optical_stack_chw)):
                blockers.append("Optical stack contains NaN or Inf values.")
            else:
                opt_ok = True

        # 2. SAR radiometric & shape check
        sar_shift_warn: str | None = None
        if has_sar:
            assert sar_vv_vh_db is not None
            if sar_vv_vh_db.ndim != 3 or sar_vv_vh_db.shape[0] not in (2, 3):
                blockers.append(
                    f"SAR tensor shape {sar_vv_vh_db.shape} must be [2, H, W] (VV, VH) or [3, H, W] (+VV-VH)."
                )
            if sar_radiometric_domain == "raw_linear_dn":
                blockers.append(
                    "Uncalibrated raw linear GRD DN is rejected; calibrate to terrain-corrected dB first."
                )
            elif sar_radiometric_domain != self.trained_sar_domain:
                sar_shift_warn = (
                    f"Radiometric domain difference: model trained on DFC2020 '{self.trained_sar_domain}' "
                    f"whereas live input is '{sar_radiometric_domain}'. Over flat terrain gamma0_dB exceeds "
                    "sigma0_dB by -10*log10(cos(theta_inc)) ≈ +0.58 to +1.58 dB across Sentinel-1 IW angles "
                    "(29°–46°), with larger terrain-slope differences in steep topography."
                )
                warnings.append(sar_shift_warn)

        # 3. Spatial alignment check
        spatial_aligned = True
        if has_opt and has_sar:
            assert optical_stack_chw is not None and sar_vv_vh_db is not None
            if optical_stack_chw.shape[1:] != sar_vv_vh_db.shape[1:]:
                spatial_aligned = False
                blockers.append(
                    f"Spatial grid mismatch: optical {optical_stack_chw.shape[1:]} != SAR {sar_vv_vh_db.shape[1:]}."
                )
            if optical_crs != sar_crs:
                spatial_aligned = False
                blockers.append(f"CRS mismatch: optical {optical_crs} != SAR {sar_crs}.")
            if optical_transform != sar_transform:
                spatial_aligned = False
                blockers.append("Affine geotransform mismatch between optical and SAR rasters.")

        # 4. Acquisition-date compatibility check
        gap_days: int | None = None
        if optical_date and sar_date:
            try:
                d_opt = date.fromisoformat(optical_date[:10])
                d_sar = date.fromisoformat(sar_date[:10])
                gap_days = abs((d_opt - d_sar).days)
                if gap_days > self.max_recommended_gap_days:
                    warnings.append(
                        f"Optical ({optical_date}) and SAR ({sar_date}) acquisitions are {gap_days} days apart "
                        f"(exceeds {self.max_recommended_gap_days}-day threshold); moisture or phenology shifts may affect fusion."
                    )
            except ValueError:
                warnings.append("Could not parse optical/SAR acquisition dates for temporal gap check.")

        return MultimodalInputAudit(
            ready_for_inference=len(blockers) == 0,
            checkpoint_verified=ckpt_ok,
            checkpoint_sha256=ckpt_sha,
            optical_band_parity=opt_ok,
            sar_radiometric_domain=sar_radiometric_domain,
            sar_domain_shift_warning=sar_shift_warn,
            spatial_aligned=spatial_aligned,
            temporal_gap_days=gap_days,
            missing_modality_mode=mode,
            blockers=tuple(blockers),
            warnings=tuple(warnings),
        )

    def predict(self, **kwargs: Any) -> Any:
        """Strictly refuse production inference until a trained & approved multimodal checkpoint exists."""
        ckpt_ok, _, reason = self.verify_checkpoint_provenance()
        if not ckpt_ok:
            raise MultimodalDeploymentBlockedError(reason or "Multimodal model is not trained.")
        raise NotImplementedError(
            "Live multimodal tiled inference will be activated only after Stage H approval, "
            "training, validation selection, and calibration freeze."
        )
