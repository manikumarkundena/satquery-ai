# SatQuery AI — Phase 3 Investigation: Real Sentinel-2 Imagery Compatibility & Preprocessing Design

**Status:** Investigation & Engineering Contract Complete (Live Inference Intentionally Gated)  
**Locked ML Baseline:** `checkpoints/unet_ms13_wce_dice_e10/best.pt`  
**Validation Metrics:** mIoU `58.01%` | Macro F1 `70.33%` | Overall Accuracy `82.65%` (986 validation patches; test split untouched)

---

## 1. The Core Compatibility Gap

The locked validation champion (`unet_ms13_wce_dice_e10/best.pt`) was trained on the reprocessed **Copernicus-Bench DFC2020-S2** dataset, whose inputs are:
- **Product Level:** Sentinel-2 **Level-1C** Top-of-Atmosphere (TOA) reflectance (acquired 2016–2017, prior to ESA Processing Baseline 04.00).
- **Band Stack (13 channels, exact order):** `B01, B02, B03, B04, B05, B06, B07, B08, B8A, B09, B10, B11, B12`.
- **Spatial Format:** $256 \times 256$ patches resampled to 10 m GSD, with stripped georeferencing (identity geotransform in the reprocessed archive).
- **Normalization:** Clip `[0, 10000]` DN, followed by per-band Z-score using training-only statistics in `data/processed/dfc2020/train_band_stats.json`, clipped to `[-10, 10]`.

By contrast, standard public **Sentinel-2 Level-2A (BOA)** Cloud-Optimized GeoTIFFs (e.g., Element84 Earth Search `sentinel-2-l2a` and `sentinel-2-c1-l2a`) **do not contain Band 10 (Cirrus, 1373.5 nm)** because atmospheric correction (Sen2Cor) strips B10 — it measures upper-atmosphere cirrus/water vapor rather than surface reflectance.

**Hard Engineering Rule:** SatQuery AI **must never** fabricate, zero-fill, or substitute `B10` values, nor silently permute band order. Passing L2A imagery into the 13-band L1C model without resolving this mismatch would produce scientifically invalid predictions.

---

## 2. Empirical STAC Catalog Audit (Verified December 2026)

| STAC Catalog & Collection | Product Level | All 13 Bands (incl. B10)? | Asset Format & Access | Public HTTPS Preview? | Radiometric Offset (PB $\ge$ 04.00) |
|---|---|---|---|---|---|
| **Element84 Earth Search v1** `sentinel-2-l2a` | L2A (BOA) | **No** (12 bands; B10 absent) | Public HTTPS COGs (`HTTP 200`, no auth) | Yes (`preview.jpg`, `HTTP 200`) | Yes (`scale=0.0001, offset=-0.1`, i.e., `+1000` DN) |
| **Element84 Earth Search v1** `sentinel-2-c1-l2a` | L2A Collection 1 (BOA) | **No** (12 bands; B10 absent) | Public HTTPS COGs (`HTTP 200`, no auth) | Yes (`L2A_PVI.jpg`, `HTTP 200`) | Yes (`scale=0.0001, offset=-0.1`, i.e., `+1000` DN) |
| **Element84 Earth Search v1** `sentinel-2-l1c` | L1C (TOA) | **Yes** (`cirrus` = `B10.jp2`) | `s3://sentinel-s2-l1c/...` (AWS **Requester Pays** JP2) | No public JPEG thumbnail | Yes (`scale=0.0001, offset=-0.1`, i.e., `+1000` DN) |
| **CDSE STAC v1** `sentinel-2-l1c` | L1C (TOA) | **Yes** (`B10` = `..._B10.jp2`) | `s3://eodata/...` JP2 (free-tier CDSE S3 credentials) & OData SAFE zip (free CDSE OAuth) | Yes (OData asset URL) | Yes (ESA PB `05.12`, `+1000` `RADIO_ADD_OFFSET`) |
| **Microsoft Planetary Computer** `sentinel-2-l2a` | L2A (BOA) | **No** (12 bands; B10 absent) | SAS-signed HTTPS COGs | Yes | Yes (`+1000` DN) |

---

## 3. Answers to the Eight Phase 3 Technical Questions

### Q1. Is a compatible 13-band source available?
**Yes**, two real STAC sources provide all 13 Sentinel-2 bands including `B10`:
1. **Copernicus Data Space Ecosystem (CDSE) STAC v1 (`sentinel-2-l1c`)** — provides free-tier access to all 13 L1C JP2 bands (`B01`..`B12`, `B8A`, `B10`) via free CDSE S3 credentials (`s3://eodata/...`) or OData downloads, with no paid AWS egress.
2. **Element84 Earth Search v1 (`sentinel-2-l1c`)** — indexes all 13 L1C bands including `cirrus` (`B10.jp2`), but its `s3://sentinel-s2-l1c` bucket is AWS Requester Pays and lacks public HTTP thumbnails, making it unsuitable for a zero-cost public MVP download path.

### Q2. Is Sentinel-2 L1C a defensible alternative?
**Yes, with clear caveats:**
- **Strengths:** L1C matches both the **13-band channel schema** (including `B10`) and the **TOA radiometric domain** of the DFC2020 training data, enabling direct compatibility with the locked `unet_ms13_wce_dice_e10` checkpoint once ESA PB04.00+ offset correction is applied.
- **Caveats:**
  - L1C lacks the Scene Classification Layer (`SCL`) provided by L2A, so cloud/shadow masking must rely on L1C cloud probability masks, paired L2A `SCL` from the same MGRS granule/timestamp, or dedicated cloud detection (`s2cloudless`).
  - L1C is delivered as JPEG2000 (`.jp2`) rather than COGs on CDSE, increasing partial-window read latency compared to COGs.
  - TOA reflectance varies more with atmospheric aerosols and solar zenith angle than BOA L2A reflectance.

### Q3. Is a separate 12-band (or 10-band) L2A model needed?
**Yes — strongly recommended for the production COG pipeline.**
- For a fast, public, zero-credential web platform powered by Element84 `sentinel-2-c1-l2a` COGs (with windowed HTTP Range reads and native `SCL` cloud masks), a dedicated **12-band L2A** (excluding `B10`) or **10-band L2A** (`B02, B03, B04, B05, B06, B07, B08, B8A, B11, B12`) model trained or fine-tuned on BOA imagery is the cleanest long-term architecture.
- Importantly, dropping `B10` from the DFC2020 training script alone still leaves an **L1C TOA $\to$ L2A BOA domain gap** (atmospheric path radiance is notably higher in `B01`/`B02`/`B03` in L1C than in L2A). Therefore, either:
  - **Path A (Fastest scientifically faithful path with current checkpoint):** Connect CDSE free-tier `sentinel-2-l1c` (13 bands) + PB04.00 `-1000` DN offset correction + paired L2A `SCL` cloud mask.
  - **Path B (Best long-term public COG path):** Train a dedicated L2A 10- or 12-band model on BOA imagery (e.g., Sen12MS/BigEarthNet/DynamicWorld/L2A-harmonized dataset) and evaluate on real L2A validation tiles.

### Q4. How to match radiometric scaling and normalization?
1. **ESA Processing Baseline Harmonization (Critical):**
   - For scenes with `s2:processing_baseline >= 04.00` (or `raster:bands[].offset == -0.1`), Sentinel-2 stores shifted digital numbers:
     $$\text{DN}_{\text{harmonized}} = \max(0,\; \text{DN}_{\text{raw}} - 1000)$$
     for all valid pixels (`DN_raw > 0`; `DN_raw == 0` remains nodata).
   - Pre-PB04.00 scenes (`offset == 0.0`) use $\text{DN}_{\text{harmonized}} = \text{DN}_{\text{raw}}$.
2. **Exact Training Normalization (`ml/datasets/preprocessing.py`):**
   - Clip each band to `[0.0, 10000.0]`.
   - Apply per-band Z-score using the exact locked `mean_dn` and `std_dn` from `data/processed/dfc2020/train_band_stats.json` (e.g., `B10` has `mean_dn = 11.2766`, `std_dn = 7.1293`, vastly smaller than `B08` with `mean_dn = 1884.4286`, `std_dn = 1124.4517`).
   - Clip Z-scores to `[-10.0, 10.0]`.

### Q5. How to resample 10 m, 20 m, and 60 m bands?
- Define a single canonical **target grid** in the scene's native UTM CRS (`proj:epsg`, e.g. `EPSG:32632`) at **10.0 m pixel spacing**, snapped to exact 10 m pixel boundaries covering the reprojected AOI bounding box.
- Band native resolutions:
  - **10 m native:** `B02, B03, B04, B08` — windowed read directly on the target grid.
  - **20 m native:** `B05, B06, B07, B8A, B11, B12` (and `SCL`) — reproject onto the 10 m target grid.
  - **60 m native:** `B01, B09, B10` — reproject onto the 10 m target grid.
- **Resampling kernels:**
  - Continuous reflectance bands: `Resampling.bilinear` (avoids ringing/overshoot near sharp water-land boundaries while preserving smooth spectral gradients).
  - Categorical quality masks (`SCL`): `Resampling.nearest` strictly (never interpolate class IDs).

### Q6. How to handle clouds, invalid pixels, and nodata?
- **Nodata (`0` in Sentinel-2 uint16):** Build a boolean `valid_mask` where all required spectral bands are `> 0` and finite. Pixels outside the AOI polygon or with `DN == 0` are marked invalid.
- **Cloud & Shadow Masking:**
  - For L2A (or paired L2A `SCL` on the same MGRS granule/date): mask `SCL` classes `0` (No Data), `1` (Saturated/Defective), `3` (Cloud Shadows), `8` (Cloud Medium Prob), `9` (Cloud High Prob), `10` (Thin Cirrus), and optionally flag `11` (Snow/Ice — `IGNORE_INDEX` in DFC2020).
  - For standalone L1C: run `s2cloudless` or QA60 cirrus/opaque cloud bitmasks.
- **Output Handling:** Masked/invalid pixels receive `IGNORE_INDEX = 255` in the output GeoTIFF (`nodata=255`) and are excluded from per-class land-cover area percentages (reported separately as `cloud_or_nodata_area_km2`).

### Q7. How to maintain georeferencing?
- Never strip CRS or affine transforms.
- Reproject the user's WGS84 (`EPSG:4326`) AOI polygon into the scene's native projected UTM CRS (`proj:epsg`) using `pyproj.Transformer(..., always_xy=True)` for exact metric pixel alignment.
- Preserve the exact windowed `rasterio.Affine` transform and `CRS` from the 10 m reference band (`B04`/`B02`) through tiling, inference, stitching, and GeoTIFF export.
- Compute physical per-class area strictly in an **equal-area or validated metric projected CRS** (`pixel_count * abs(transform.a * transform.e)` in meters squared, verified non-identity and non-geographic). **Refuse physical area computation if the raster has an identity transform or missing CRS** (as in reprocessed DFC2020 benchmark files).

### Q8. How to create $256 \times 256$ model patches from actual scenes?
- **Sliding-Window Overlapping Tiling:**
  - Tile size: `256 x 256` pixels (2.56 km $\times$ 2.56 km at 10 m GSD).
  - Recommended overlap: `64` pixels (`stride = 192`), or minimum `32` pixels (`stride = 224`).
  - Edge padding: reflection padding (`np.pad(..., mode="reflect")`) when the AOI crop is smaller than 256 px or not an integer multiple of stride.
- **Seam-Free Stitching:**
  - Accumulate **FP32 softmax probabilities** (or logits) per tile weighted by a 2D separable Hann/cosine taper window so tile borders do not introduce checkerboard discontinuities.
  - Take `argmax` across the 8 classes after dividing by the accumulated weight map, crop back to the exact AOI raster bounds, rasterize the AOI polygon mask so out-of-AOI pixels become `nodata=255`, and write a compressed, tiled GeoTIFF (`COMPRESS=DEFLATE`, `TILED=YES`, `dtype=uint8`, `nodata=255`).

---

## 4. Architecture Readiness Gate

In this milestone, `ml/inference/service.py`, `backend/services/asset_handler.py`, `backend/services/raster_preprocessing.py`, and `backend/services/geospatial_output.py` enforce all guards above cleanly:
- The `/api/v1/model/baseline` and `/api/v1/model/check-compatibility` endpoints surface live, honest compatibility diagnostics for every STAC scene returned in the UI.
- Real inference jobs remain explicitly gated until Milestone 4 approves and validates either **Path A (CDSE L1C 13-band + PB04.00 harmonization)** or **Path B (dedicated L2A 12-band model)**.
