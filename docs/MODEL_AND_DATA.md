# SatQuery AI — Model Verification, Checksums & Asset Attribution

## 1. Locked Production Model Verification (`E0`: `unet_ms13_wce_dice_e10`)

Earlier Phase II notes referenced ~17.27M parameters (which corresponds to a `base_channels=64` U-Net). Direct inspection of the instantiated model and locked checkpoint `checkpoints/unet_ms13_wce_dice_e10/best.pt` confirms:

- **Architecture:** `UNet` (`ml/models/unet.py`)
- **Input Channels:** `13` (`B01, B02, B03, B04, B05, B06, B07, B08, B8A, B09, B10, B11, B12` — Sentinel-2 L1C TOA)
- **Output Classes:** `8` (`0 Forest`, `1 Shrubland`, `2 Grassland`, `3 Wetlands`, `4 Croplands`, `5 Urban/Built-up`, `6 Barren`, `7 Water`)
- **Encoder / Decoder Configuration:** `base_channels=32`, 4 downsampling stages (`32 → 64 → 128 → 256 → 512`), `bilinear=True` upsampling, `dropout=0.0`
- **Total & Trainable Parameters:** **`4,321,512`** (`4.32M`)
- **State Dictionary Tensors:** `110` tensors, `4,325,946` elements (includes `4,434` BatchNorm buffer elements), raw FP32 weight size **`16.50 MB`** (`17,303,856` bytes)
- **Checkpoint File Size:** `49.55 MB` (`51,951,807` bytes; includes `epoch`, `model_state_dict`, `optimizer_state_dict`, `config`, `val_metrics`)
- **Checkpoint SHA-256:** `c7125a078a9817c35929fc85657962a867191c53a36f872733cc7c7bd78bf8a7`
- **Training Configuration (`experiments/unet_ms13_wce_dice_e10/config.json`):** 10 epochs, `batch_size=4`, `AdamW (lr=1e-3, weight_decay=1e-4)`, `AMP=True`, `seed=42`, Weighted Cross-Entropy + Multiclass Soft Dice (`alpha=1.0, beta=1.0`), training-only z-score normalization (`data/processed/dfc2020/train_band_stats.json`)
- **Authoritative Validation Metrics (`986` DFC2020 val patches; `986`-patch test split untouched):**
  - **Validation mIoU:** `58.01%` (`0.580124`)
  - **Macro F1:** `70.33%` (`0.703295`)
  - **Overall Accuracy:** `82.65%` (`0.826505`)
  - **Training Time / Peak VRAM:** `842.51 s` on RTX 3050 6 GB (`526.03 MB` peak VRAM)

### Checksum Verification Command

```bash
sha256sum checkpoints/unet_ms13_wce_dice_e10/best.pt
# Expected: c7125a078a9817c35929fc85657962a867191c53a36f872733cc7c7bd78bf8a7
```

## 2. Dataset Provenance & Licensing

- **Benchmark:** Copernicus-Bench `DFC2020` (`3,156` train / `986` val / `986` test patches, `256×256` at 10 m GSD), derived from the 2020 IEEE GRSS Data Fusion Contest (`ROIs0000_test`).
- **License:** **CC BY 4.0**.
- **Limitation:** Splits are patch-disjoint within the original test ROIs without retained geolocation or acquisition timestamps; geographically independent generalization cannot be claimed.

## 3. Third-Party Asset & Data Attribution

- **Earth Surface & Cloud Textures (`frontend/public/textures/earth/`):** NASA Visible Earth Blue Marble Next Generation & Black Marble 2016 (Public Domain, via `three-globe` MIT / `three.js` MIT — see `ASSET_PROVENANCE.json`).
- **Optical Satellite STAC:** Element84 Earth Search v1 (`sentinel-2-l1c`, Copernicus Sentinel data).
- **SAR Satellite STAC:** Microsoft Planetary Computer (`sentinel-1-rtc`, Copernicus Sentinel data).
- **Basemaps & Geocoding:** Esri World Imagery / Canvas (`Esri, Maxar, Earthstar Geographics, GIS User Community`), OpenStreetMap Nominatim & standard tile fallback (`© OpenStreetMap contributors`).
