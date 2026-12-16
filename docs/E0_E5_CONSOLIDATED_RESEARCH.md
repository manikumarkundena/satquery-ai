# SatQuery AI — Consolidated Phase V Research (`E0–E5`) & Frozen Test Protocol

## 1. Locked Production Model (`E0`) Verification
- **Checkpoint:** `checkpoints/unet_ms13_wce_dice_e10/best.pt`
- **SHA-256:** `c7125a078a9817c35929fc85657962a867191c53a36f872733cc7c7bd78bf8a7`
- **Architecture:** `UNet(in_channels=13, num_classes=8, base_channels=32, bilinear=True)`
- **Verified Parameters:** `4,321,512` total/trainable parameters (`4,325,946` state-dict elements including BatchNorm buffers). *(Reconciles earlier `17.27M` estimate which assumed `base_channels=64`.)*
- **Full Validation (`986` patches):** mIoU `58.01%` | Macro F1 `70.33%` | Overall Accuracy `82.65%`

## 2. Controlled `val_select` (`690` patches) Comparison (`E0–E4`)
Source: `experiments/phase5/robustness_matrix.json`

| Exp | Model & Modalities | Clear mIoU | Macro F1 | OA | 60% Sim Cloud mIoU | SAR-Only mIoU | Deployment Status |
|---|---|---:|---:|---:|---:|---:|---|
| **E0** | Locked 13-band Optical U-Net | 57.72% | 69.88% | 82.58% | 32.02% | — | **Active Production** |
| **E1** | SAR-Only U-Net (`VV`, `VH`, `VV-VH`) | — | — | — | — | 43.85% | Deployment-Locked |
| **E2** | Early-Fusion U-Net (`13+3` ch) | 61.48% | 73.23% | 85.22% | 33.08% | 5.28% | Deployment-Locked |
| **E3** | Dual-Encoder Fusion U-Net | **62.79%** | **74.61%** | **85.56%** | 35.75% | 7.60% | Deployment-Locked |
| **E4** | Gated Dual-Encoder + Modality Dropout | 60.75% | 72.69% | 84.40% | **50.90%** | **37.65%** | Deployment-Locked |

## 3. E5 Out-of-Fold Post-Hoc Calibration (`val_cal`, `296` patches, 5-fold OOF)
Source: `experiments/phase5/E5_calibration_e4.json`

| Method | OOF NLL | OOF Overall Accuracy |
|---|---:|---:|
| Uncalibrated `E4` | `0.42524` | `84.53%` |
| Scalar Temperature Scaling | `0.42074` | `84.53%` |
| Vector Scaling (No Bias) | `0.40947` | `85.56%` |
| Vector Scaling (With Bias) | **`0.40335`** | **`85.64%`** |

## 4. Scientific Limitations & Frozen Final Held-Out Test Protocol
1. **Patch-disjoint, not geographically independent:** All `3,156` train, `986` val, and `986` test patches derive from the original DFC2020 test partition without geolocation metadata.
2. **SAR domain shift:** DFC2020 SAR uses sigma-nought representation whereas live Planetary Computer SAR uses RTC gamma-nought; `E1–E4` remain deployment-locked.
3. **Frozen Held-Out Test Protocol (`986` patches, untouched):**
   - **Preconditions:** Explicit user approval required before accessing `dfc-test-new.csv`.
   - **Single-pass evaluation:** Evaluate frozen `E0` (and approved research candidates `E1–E4` + `E5` calibrators) **once** on all `986` test patches with `IGNORE_INDEX=255` excluded.
   - **No post-test tuning:** Record mIoU, per-class IoU, Macro F1, OA, confusion matrix, ECE/NLL, and checkpoint SHA-256 without modifying weights or hyperparameters afterward.
