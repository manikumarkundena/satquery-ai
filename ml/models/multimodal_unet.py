"""Controlled multimodal semantic segmentation architectures (E1–E4) for SatQuery AI Phase V.

All architectures reuse the exact DoubleConv / Down / Up blocks from ml/models/unet.py
so comparisons against E0 (locked 13-band optical U-Net) isolate modality & fusion design
rather than unrelated backbone changes, while staying comfortably within 6 GB VRAM.

Experiments:
- E0: Locked 13-band optical UNet (unmodified reference)
- E1: SARUNet (2-ch VV/VH or 3-ch VV/VH/VV-VH)
- E2: EarlyFusionUNet (concatenated 13 optical + 2/3 SAR = 15/16 channels)
- E3: DualEncoderFusionUNet (independent optical & SAR encoders + multi-scale 1x1 fusion)
- E4: GatedDualEncoderFusionUNet (validity-mask-aware gated fusion + modality dropout support)
"""

from __future__ import annotations

from typing import Literal

import torch
import torch.nn as nn
import torch.nn.functional as F

from ml.models.unet import DoubleConv, Down, UNet, Up

ExperimentArch = Literal["e0_optical", "e1_sar", "e2_early_fusion", "e3_dual_encoder", "e4_gated_dual"]


class _LightweightEncoder(nn.Module):
    """5-scale U-Net encoder returning multi-scale feature maps (x1..x5)."""

    def __init__(
        self,
        in_channels: int,
        base_channels: int = 32,
        bilinear: bool = True,
        dropout: float = 0.0,
    ) -> None:
        super().__init__()
        factor = 2 if bilinear else 1
        c1 = base_channels
        c2 = base_channels * 2
        c3 = base_channels * 4
        c4 = base_channels * 8
        c5 = (base_channels * 16) // factor
        self.channels = (c1, c2, c3, c4, c5)

        self.inc = DoubleConv(in_channels, c1)
        self.down1 = Down(c1, c2)
        self.down2 = Down(c2, c3)
        self.down3 = Down(c3, c4, dropout=dropout)
        self.down4 = Down(c4, c5, dropout=dropout)

    def forward(self, x: torch.Tensor) -> tuple[torch.Tensor, ...]:
        x1 = self.inc(x)
        x2 = self.down1(x1)
        x3 = self.down2(x2)
        x4 = self.down3(x3)
        x5 = self.down4(x4)
        return x1, x2, x3, x4, x5


class _LinearScaleFusion(nn.Module):
    """Simple multi-scale concatenation + 1x1 Conv-BN-ReLU projection (E3)."""

    def __init__(self, opt_ch: int, sar_ch: int, out_ch: int) -> None:
        super().__init__()
        self.proj = nn.Sequential(
            nn.Conv2d(opt_ch + sar_ch, out_ch, kernel_size=1, bias=False),
            nn.BatchNorm2d(out_ch),
            nn.ReLU(inplace=True),
        )

    def forward(self, f_opt: torch.Tensor, f_sar: torch.Tensor) -> torch.Tensor:
        return self.proj(torch.cat([f_opt, f_sar], dim=1))


class GatedModalFusion(nn.Module):
    """Validity-aware spatial+channel gated cross-modal fusion block (E4).

    Explicitly multiplies optical and SAR attention gates by per-pixel sensor validity masks
    so cloud-occluded or missing optical pixels contribute zero feature energy while SAR
    features seamlessly carry the representation into the shared decoder.
    """

    def __init__(self, opt_ch: int, sar_ch: int, out_ch: int) -> None:
        super().__init__()
        self.opt_align = nn.Sequential(
            nn.Conv2d(opt_ch, out_ch, kernel_size=1, bias=False),
            nn.BatchNorm2d(out_ch),
            nn.ReLU(inplace=True),
        )
        self.sar_align = nn.Sequential(
            nn.Conv2d(sar_ch, out_ch, kernel_size=1, bias=False),
            nn.BatchNorm2d(out_ch),
            nn.ReLU(inplace=True),
        )
        gate_hidden = max(16, out_ch // 2)
        self.gate_net = nn.Sequential(
            nn.Conv2d(out_ch * 2 + 2, gate_hidden, kernel_size=1, bias=False),
            nn.BatchNorm2d(gate_hidden),
            nn.ReLU(inplace=True),
            nn.Conv2d(gate_hidden, out_ch * 2, kernel_size=1, bias=True),
            nn.Sigmoid(),
        )
        self.fuse_out = nn.Sequential(
            nn.Conv2d(out_ch * 2, out_ch, kernel_size=1, bias=False),
            nn.BatchNorm2d(out_ch),
            nn.ReLU(inplace=True),
        )

    def forward(
        self,
        f_opt: torch.Tensor,
        f_sar: torch.Tensor,
        opt_valid: torch.Tensor,
        sar_valid: torch.Tensor,
    ) -> torch.Tensor:
        o = self.opt_align(f_opt) * opt_valid
        s = self.sar_align(f_sar) * sar_valid
        gates = self.gate_net(torch.cat([o, s, opt_valid, sar_valid], dim=1))
        g_opt, g_sar = torch.chunk(gates, 2, dim=1)
        # Hard sensor-validity masking guarantees zero contribution from missing/occluded modality
        g_opt = g_opt * opt_valid
        g_sar = g_sar * sar_valid
        return self.fuse_out(torch.cat([o * g_opt, s * g_sar], dim=1))


class SARUNet(nn.Module):
    """E1: SAR-only U-Net accepting VV, VH (and optional VV-VH ratio) channels."""

    def __init__(
        self,
        sar_channels: int = 3,
        num_classes: int = 8,
        base_channels: int = 32,
        bilinear: bool = True,
        dropout: float = 0.0,
    ) -> None:
        super().__init__()
        self.sar_channels = sar_channels
        self.unet = UNet(
            in_channels=sar_channels,
            num_classes=num_classes,
            base_channels=base_channels,
            bilinear=bilinear,
            dropout=dropout,
        )

    def forward(
        self,
        optical: torch.Tensor | None = None,
        sar: torch.Tensor | None = None,
        opt_valid: torch.Tensor | None = None,
        sar_valid: torch.Tensor | None = None,
    ) -> torch.Tensor:
        if sar is None:
            raise ValueError("SARUNet requires a non-None SAR tensor [B, C_sar, H, W].")
        return self.unet(sar)

    def count_parameters(self) -> int:
        return sum(p.numel() for p in self.parameters() if p.requires_grad)


class EarlyFusionUNet(nn.Module):
    """E2: Simple early-fusion U-Net concatenating optical (13) + SAR (2/3) channels at input."""

    def __init__(
        self,
        optical_channels: int = 13,
        sar_channels: int = 3,
        num_classes: int = 8,
        base_channels: int = 32,
        bilinear: bool = True,
        dropout: float = 0.0,
    ) -> None:
        super().__init__()
        self.optical_channels = optical_channels
        self.sar_channels = sar_channels
        self.unet = UNet(
            in_channels=optical_channels + sar_channels,
            num_classes=num_classes,
            base_channels=base_channels,
            bilinear=bilinear,
            dropout=dropout,
        )

    def forward(
        self,
        optical: torch.Tensor,
        sar: torch.Tensor,
        opt_valid: torch.Tensor | None = None,
        sar_valid: torch.Tensor | None = None,
    ) -> torch.Tensor:
        if opt_valid is not None:
            optical = optical * opt_valid
        if sar_valid is not None:
            sar = sar * sar_valid
        return self.unet(torch.cat([optical, sar], dim=1))

    def count_parameters(self) -> int:
        return sum(p.numel() for p in self.parameters() if p.requires_grad)


class DualEncoderFusionUNet(nn.Module):
    """E3: Lightweight dual-encoder U-Net with independent optical & SAR encoders + multi-scale fusion."""

    def __init__(
        self,
        optical_channels: int = 13,
        sar_channels: int = 3,
        num_classes: int = 8,
        base_channels: int = 32,
        sar_base_channels: int = 16,
        bilinear: bool = True,
        dropout: float = 0.0,
    ) -> None:
        super().__init__()
        self.optical_channels = optical_channels
        self.sar_channels = sar_channels
        self.opt_encoder = _LightweightEncoder(
            optical_channels, base_channels=base_channels, bilinear=bilinear, dropout=dropout
        )
        self.sar_encoder = _LightweightEncoder(
            sar_channels, base_channels=sar_base_channels, bilinear=bilinear, dropout=dropout
        )
        o_ch = self.opt_encoder.channels
        s_ch = self.sar_encoder.channels
        self.fusions = nn.ModuleList(
            [_LinearScaleFusion(o_ch[i], s_ch[i], o_ch[i]) for i in range(5)]
        )

        factor = 2 if bilinear else 1
        c1, c2, c3, c4, c5 = o_ch
        self.up1 = Up(c5, c4, c4 // factor, bilinear=bilinear, dropout=dropout)
        self.up2 = Up(c4 // factor, c3, c3 // factor, bilinear=bilinear)
        self.up3 = Up(c3 // factor, c2, c2 // factor, bilinear=bilinear)
        self.up4 = Up(c2 // factor, c1, c1, bilinear=bilinear)
        self.outc = nn.Conv2d(c1, num_classes, kernel_size=1)

    def forward(
        self,
        optical: torch.Tensor,
        sar: torch.Tensor,
        opt_valid: torch.Tensor | None = None,
        sar_valid: torch.Tensor | None = None,
    ) -> torch.Tensor:
        if opt_valid is not None:
            optical = optical * opt_valid
        if sar_valid is not None:
            sar = sar * sar_valid
        opt_feats = self.opt_encoder(optical)
        sar_feats = self.sar_encoder(sar)
        f1, f2, f3, f4, f5 = [
            fusion(opt_feats[i], sar_feats[i]) for i, fusion in enumerate(self.fusions)
        ]
        x = self.up1(f5, f4)
        x = self.up2(x, f3)
        x = self.up3(x, f2)
        x = self.up4(x, f1)
        return self.outc(x)

    def count_parameters(self) -> int:
        return sum(p.numel() for p in self.parameters() if p.requires_grad)


class GatedDualEncoderFusionUNet(nn.Module):
    """E4: Gated dual-encoder U-Net with per-pixel sensor validity masks & missing-modality resilience."""

    def __init__(
        self,
        optical_channels: int = 13,
        sar_channels: int = 3,
        num_classes: int = 8,
        base_channels: int = 32,
        sar_base_channels: int = 16,
        bilinear: bool = True,
        dropout: float = 0.0,
    ) -> None:
        super().__init__()
        self.optical_channels = optical_channels
        self.sar_channels = sar_channels
        self.opt_encoder = _LightweightEncoder(
            optical_channels, base_channels=base_channels, bilinear=bilinear, dropout=dropout
        )
        self.sar_encoder = _LightweightEncoder(
            sar_channels, base_channels=sar_base_channels, bilinear=bilinear, dropout=dropout
        )
        o_ch = self.opt_encoder.channels
        s_ch = self.sar_encoder.channels
        self.fusions = nn.ModuleList(
            [GatedModalFusion(o_ch[i], s_ch[i], o_ch[i]) for i in range(5)]
        )

        factor = 2 if bilinear else 1
        c1, c2, c3, c4, c5 = o_ch
        self.up1 = Up(c5, c4, c4 // factor, bilinear=bilinear, dropout=dropout)
        self.up2 = Up(c4 // factor, c3, c3 // factor, bilinear=bilinear)
        self.up3 = Up(c3 // factor, c2, c2 // factor, bilinear=bilinear)
        self.up4 = Up(c2 // factor, c1, c1, bilinear=bilinear)
        self.outc = nn.Conv2d(c1, num_classes, kernel_size=1)

    @staticmethod
    def _ensure_mask(
        mask: torch.Tensor | None, ref: torch.Tensor
    ) -> torch.Tensor:
        if mask is None:
            return torch.ones(
                (ref.size(0), 1, ref.size(2), ref.size(3)),
                dtype=ref.dtype,
                device=ref.device,
            )
        if mask.ndim == 3:
            mask = mask.unsqueeze(1)
        return mask.to(device=ref.device, dtype=ref.dtype)

    def forward(
        self,
        optical: torch.Tensor,
        sar: torch.Tensor,
        opt_valid: torch.Tensor | None = None,
        sar_valid: torch.Tensor | None = None,
    ) -> torch.Tensor:
        m_opt = self._ensure_mask(opt_valid, optical)
        m_sar = self._ensure_mask(sar_valid, sar)

        opt_feats = self.opt_encoder(optical * m_opt)
        sar_feats = self.sar_encoder(sar * m_sar)

        fused: list[torch.Tensor] = []
        for i, fusion in enumerate(self.fusions):
            h, w = opt_feats[i].shape[-2:]
            mo_i = F.interpolate(m_opt, size=(h, w), mode="area") if i > 0 else m_opt
            ms_i = F.interpolate(m_sar, size=(h, w), mode="area") if i > 0 else m_sar
            fused.append(fusion(opt_feats[i], sar_feats[i], mo_i, ms_i))

        f1, f2, f3, f4, f5 = fused
        x = self.up1(f5, f4)
        x = self.up2(x, f3)
        x = self.up3(x, f2)
        x = self.up4(x, f1)
        return self.outc(x)

    def count_parameters(self) -> int:
        return sum(p.numel() for p in self.parameters() if p.requires_grad)


def build_multimodal_model(
    arch: ExperimentArch,
    *,
    optical_channels: int = 13,
    sar_channels: int = 3,
    num_classes: int = 8,
    base_channels: int = 32,
    sar_base_channels: int = 16,
    bilinear: bool = True,
    dropout: float = 0.0,
) -> nn.Module:
    """Instantiate a controlled Phase V experiment architecture."""
    if arch == "e0_optical":
        return UNet(
            in_channels=optical_channels,
            num_classes=num_classes,
            base_channels=base_channels,
            bilinear=bilinear,
            dropout=dropout,
        )
    if arch == "e1_sar":
        return SARUNet(
            sar_channels=sar_channels,
            num_classes=num_classes,
            base_channels=base_channels,
            bilinear=bilinear,
            dropout=dropout,
        )
    if arch == "e2_early_fusion":
        return EarlyFusionUNet(
            optical_channels=optical_channels,
            sar_channels=sar_channels,
            num_classes=num_classes,
            base_channels=base_channels,
            bilinear=bilinear,
            dropout=dropout,
        )
    if arch == "e3_dual_encoder":
        return DualEncoderFusionUNet(
            optical_channels=optical_channels,
            sar_channels=sar_channels,
            num_classes=num_classes,
            base_channels=base_channels,
            sar_base_channels=sar_base_channels,
            bilinear=bilinear,
            dropout=dropout,
        )
    if arch == "e4_gated_dual":
        return GatedDualEncoderFusionUNet(
            optical_channels=optical_channels,
            sar_channels=sar_channels,
            num_classes=num_classes,
            base_channels=base_channels,
            sar_base_channels=sar_base_channels,
            bilinear=bilinear,
            dropout=dropout,
        )
    raise ValueError(f"Unsupported Phase V architecture: {arch}")
