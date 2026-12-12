"""Reproducible experiment configuration for DFC2020 segmentation."""

from __future__ import annotations

from dataclasses import asdict, dataclass
import json
from pathlib import Path
from typing import Literal

BandPreset = Literal["rgb", "ms13"]
NormMode = Literal["zscore", "scale_10k"]
LossType = Literal["ce", "ce_dice", "wce_dice"]


@dataclass
class ExperimentConfig:
    """Configuration for dataset loading, model, optimization, and logging."""

    run_name: str = "unet_rgb_smoke"
    band_preset: BandPreset = "rgb"
    norm_mode: NormMode = "zscore"
    clip_max_dn: float = 10000.0
    z_clip: float | None = 10.0

    # Data paths
    data_dir: str = "data/raw/dfc2020"
    stats_path: str = "data/processed/dfc2020/train_band_stats.json"
    strict_full_splits: bool = False
    max_train_samples: int | None = None
    max_val_samples: int | None = None

    # Model
    model_name: str = "unet"
    base_channels: int = 32
    bilinear: bool = True
    dropout: float = 0.0
    num_classes: int = 8
    ignore_index: int = 255

    # Training
    seed: int = 42
    epochs: int = 5
    batch_size: int = 4
    num_workers: int = 2
    learning_rate: float = 1e-3
    weight_decay: float = 1e-4
    grad_clip_norm: float = 1.0
    use_amp: bool = True
    augment_train: bool = True

    # Loss
    loss_type: LossType = "ce"
    alpha_ce: float = 1.0
    beta_dice: float = 1.0
    dice_smooth: float = 1.0

    # Outputs
    checkpoint_dir: str = "checkpoints"
    experiment_dir: str = "experiments"

    @property
    def in_channels(self) -> int:
        return 3 if self.band_preset == "rgb" else 13

    def to_dict(self) -> dict:
        d = asdict(self)
        d["in_channels"] = self.in_channels
        return d

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.to_dict(), indent=2) + "\n", encoding="utf-8")

    @classmethod
    def load(cls, path: Path) -> "ExperimentConfig":
        raw = json.loads(path.read_text(encoding="utf-8"))
        raw.pop("in_channels", None)
        return cls(**raw)

