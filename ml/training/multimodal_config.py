"""Reproducible experiment manifests for Phase V Multimodal Experiments (E1–E4)."""

from __future__ import annotations

from dataclasses import asdict, dataclass
import json
from pathlib import Path

from ml.models.multimodal_unet import ExperimentArch


@dataclass
class MultimodalExperimentConfig:
    """Controlled training configuration strictly matching E0 baseline hyperparameters."""

    exp_id: str  # "E1", "E2", "E3", "E4"
    run_name: str
    arch: ExperimentArch
    description: str
    data_dir: str = "data/raw/dfc2020"
    val_manifest_path: str = "data/processed/dfc2020/manifests/dfc-val-select-690.csv"
    optical_stats_path: str = "data/processed/dfc2020/train_band_stats.json"
    sar_stats_path: str = "data/processed/dfc2020/train_sar_stats.json"
    checkpoint_dir: str = "checkpoints/phase5"
    experiment_dir: str = "experiments/phase5"

    # Architecture & modality settings
    optical_channels: int = 13
    sar_channels: int = 3  # VV_dB, VH_dB, VV-VH_dB
    include_sar_ratio: bool = True
    num_classes: int = 8
    base_channels: int = 32
    sar_base_channels: int = 16
    bilinear: bool = True
    dropout: float = 0.0

    # Controlled optimization (matching locked E0 MS13 WCE+Dice champion)
    loss_type: str = "wce_dice"
    alpha_ce: float = 1.0
    beta_dice: float = 1.0
    dice_smooth: float = 1.0
    optimizer: str = "adamw"
    learning_rate: float = 1e-3
    weight_decay: float = 1e-4
    scheduler: str = "cosine"
    epochs: int = 10
    early_stopping_patience: int = 4
    grad_clip_norm: float = 1.0

    # RTX 3050 6 GB VRAM controls
    batch_size: int = 4
    grad_accum_steps: int = 1
    num_workers: int = 2
    use_amp: bool = True
    seed: int = 42

    # Augmentation & E4 modality dropout
    augment_train: bool = True
    use_modality_dropout: bool = False
    opt_drop_prob: float = 0.15
    sar_drop_prob: float = 0.10
    partial_cloud_prob: float = 0.25

    # Strict safety locks
    ignore_index: int = 255
    test_split_locked: bool = True

    def save(self, path: Path) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")
        return path

    @classmethod
    def load(cls, path: Path) -> "MultimodalExperimentConfig":
        return cls(**json.loads(path.read_text(encoding="utf-8")))


def generate_phase5_manifests(output_dir: Path) -> dict[str, Path]:
    """Write reproducible JSON experiment manifests for E1, E2, E3, and E4."""
    configs = [
        MultimodalExperimentConfig(
            exp_id="E1",
            run_name="phase5_e1_sar_unet_e10",
            arch="e1_sar",
            description="SAR-only U-Net (VV_dB, VH_dB, VV-VH_dB) trained with identical WCE+Dice loss and splits as E0.",
            batch_size=4,
            grad_accum_steps=1,
            use_modality_dropout=False,
        ),
        MultimodalExperimentConfig(
            exp_id="E2",
            run_name="phase5_e2_early_fusion_unet_e10",
            arch="e2_early_fusion",
            description="Early-fusion U-Net concatenating 13 Sentinel-2 L1C + 3 Sentinel-1 SAR channels at input (16 ch).",
            batch_size=4,
            grad_accum_steps=1,
            use_modality_dropout=False,
        ),
        MultimodalExperimentConfig(
            exp_id="E3",
            run_name="phase5_e3_dual_encoder_unet_e10",
            arch="e3_dual_encoder",
            description="Lightweight dual-encoder U-Net (32-base optical + 16-base SAR) with multi-scale 1x1 skip fusion.",
            batch_size=4,
            grad_accum_steps=1,
            use_modality_dropout=False,
        ),
        MultimodalExperimentConfig(
            exp_id="E4",
            run_name="phase5_e4_gated_dual_dropout_e10",
            arch="e4_gated_dual",
            description="Validity-mask-aware gated dual-encoder U-Net with modality dropout and simulated optical cloud occlusion.",
            batch_size=4,
            grad_accum_steps=1,
            use_modality_dropout=True,
            opt_drop_prob=0.15,
            sar_drop_prob=0.10,
            partial_cloud_prob=0.25,
        ),
    ]
    saved: dict[str, Path] = {}
    for cfg in configs:
        p = output_dir / f"{cfg.exp_id}_{cfg.arch}.json"
        cfg.save(p)
        saved[cfg.exp_id] = p
    return saved
