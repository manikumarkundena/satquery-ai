# SatQuery AI

Public, browser-based geospatial intelligence platform for Sentinel-2 imagery discovery and AI-powered land-cover segmentation.

## Project Structure

- `ml/` — PyTorch 13-band Sentinel-2 U-Net training, evaluation, preprocessing, and inference interface
  - `ml/inference/service.py` — Clean read-only inference facade & band compatibility gate for the locked validation champion
- `backend/` — FastAPI backend separating API routes, AOI validation, real Element84 Earth Search v1 STAC integration, asset handling, raster preprocessing contracts, geospatial output guards, and job management
- `frontend/` — Next.js + TypeScript + Tailwind CSS + MapLibre GL + Terra Draw map-first workspace
- `checkpoints/` — Trained checkpoints (gitignored). Locked validation champion: `checkpoints/unet_ms13_wce_dice_e10/best.pt`
- `experiments/` — Reproducible experiment configs, histories, and validation summaries
- `docs/` — Dataset documentation (`dfc2020_dataset.md`) and Phase 3 real imagery compatibility design (`phase3_real_imagery_compatibility.md`)
- `tests/` — Automated ML regression tests and backend API / STAC / AOI / Phase 3 guard tests

## Locked ML Baseline

- **Checkpoint:** `checkpoints/unet_ms13_wce_dice_e10/best.pt`
- **Validation Metrics (986 DFC2020 validation patches; test split untouched):**
  - mIoU: `58.01%`
  - Macro F1: `70.33%`
  - Overall Accuracy: `82.65%`
- **Expected Input:** 13 Sentinel-2 L1C TOA bands in exact order:
  `B01, B02, B03, B04, B05, B06, B07, B08, B8A, B09, B10, B11, B12`
- **Output Classes (8):** `0 Forest`, `1 Shrubland`, `2 Grassland`, `3 Wetlands`, `4 Croplands`, `5 Urban/Built-up`, `6 Barren`, `7 Water`
- **Real-Scene Inference Gate:** Public Sentinel-2 L2A COGs omit `B10` (Cirrus) and apply BOA reflectance with ESA PB04.00+ (`+1000` DN) offsets. Real-scene segmentation is explicitly gated until Phase 3 preprocessing/L2A alignment is validated. See `docs/phase3_real_imagery_compatibility.md`.

## Local Startup Commands

### 1. Start the FastAPI Backend (port 8000)

```bash
cd /home/manikumarkundena/projects/satquery-ai
.venv/bin/uvicorn backend.main:app --host 127.0.0.1 --port 8000 --reload
```

Verify health: `http://127.0.0.1:8000/api/v1/health`

### 2. Start the Next.js Frontend (port 3000)

```bash
cd /home/manikumarkundena/projects/satquery-ai/frontend
npm run dev
```

Open: `http://localhost:3000`

### 3. Run All Automated Tests

```bash
cd /home/manikumarkundena/projects/satquery-ai
.venv/bin/pytest -v
```
