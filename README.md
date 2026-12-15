# SatQuery AI

**Evidence-grounded geospatial intelligence platform** combining live **Sentinel-2 L1C** optical imagery, **Sentinel-1 RTC** radar observations, a custom-trained **13-band MS13 U-Net** segmentation model, deterministic spectral/temporal analysis tools, and environment-configurable **Gemini LLM/VLM** orchestration inside an interactive **3D MapLibre Globe** workspace.

---

## System Architecture

```text
Browser (Next.js 15 + React 19 + Three.js Living Universe + MapLibre GL v5 3D Globe)
   │  Explore Mode (beginner-friendly 4-stage progressive UI)
   │  Advanced Mode (full STAC filters, optical/SAR/fusion, calibration, traces)
   ▼
FastAPI Backend (backend/main.py — CORS + SlidingWindowRateLimiter + /health + /ready)
   ├─► STAC Discovery & Windowed Acquisition
   │     ├─ Element84 Earth Search v1 (Sentinel-2 L1C, 13 bands B01–B12, PB04.00+ offset)
   │     └─ Microsoft Planetary Computer (Sentinel-1 RTC VV/VH, anonymous SAS signing)
   ├─► Persistent AOI Raster Cache (data/raster_cache, bounded 512 MB + single-flight)
   ├─► Locked ML Inference Service (ml/inference/service.py — 13-band MS13 U-Net, CPU/CUDA)
   ├─► Deterministic Geospatial Tools (NDVI, NDWI, NDBI, Temporal Change, Evidence Fusion)
   ├─► Gemini LLM/VLM Orchestrator (structured tool planning + VQA + numeric/semantic grounding)
   └─► Persistence & Async Jobs (SQLAlchemy + Alembic → PostgreSQL 16 or SQLite)
```

---

## ML Architecture & Verified Evaluation Results

- **Production Validation Champion (`E0`):** `checkpoints/unet_ms13_wce_dice_e10/best.pt`
  - **Architecture:** `UNet` (`in_channels=13`, `num_classes=8`, `base_channels=32`, `32→64→128→256→512`, `bilinear=True`)
  - **Parameters:** `4,321,512` total/trainable (`16.50 MB` FP32 weights; `49.55 MB` full checkpoint; SHA-256 `c7125a078a9817c35929fc85657962a867191c53a36f872733cc7c7bd78bf8a7`)
  - **Dataset:** Copernicus-Bench `DFC2020` (`3,156` train / `986` val / `986` held-out test, `256×256` @ 10 m, `CC BY 4.0`)

| Model / Experiment | Inputs | Split | mIoU | Macro F1 | OA | Water IoU | Wetlands IoU | Barren IoU |
|---|---|---|---:|---:|---:|---:|---:|---:|
| `unet_rgb_full_e10` | 3 ch RGB (B04, B03, B02) | `val` (`986`) | 45.29% | 55.01% | 77.97% | — | 0.00% | — |
| `unet_ms13_full_e10` | 13 ch S2 L1C (CE) | `val` (`986`) | 53.46% | 64.29% | **82.88%** | — | 16.82% | 8.71% |
| `unet_ms13_ce_dice_e10` | 13 ch S2 L1C (CE+Dice) | `val` (`986`) | 56.43% | 68.39% | 82.85% | — | — | — |
| **`E0` Locked Baseline** (`unet_ms13_wce_dice_e10`) | 13 ch S2 L1C (WCE+Dice) | `val` (`986`) | **58.01%** | **70.33%** | 82.65% | **98.27%** | **28.22%** | **26.14%** |
| **`E0` Locked Baseline** | 13 ch S2 L1C (WCE+Dice) | `val_select` (`690`) | 57.72% | 69.88% | 82.58% | 98.38% | 26.34% | 24.31% |
| **Phase V `E1` SAR-only** (`phase5_e1_sar_unet_e10`) | 3 ch S1 (VV, VH, VV−VH dB) | `val_select` (`690`) | 43.85% | 54.06% | 75.58% | 97.02% | 5.35% | 5.50% |
| **Phase V `E2` Early Fusion** (`phase5_e2_early_fusion_unet_e10`) | 16 ch (S2 + S1 concat) | `val_select` (`690`) | 61.48% | 73.23% | 85.22% | 98.54% | 30.88% | 27.92% |
| **Phase V `E3` Dual Encoder** (`phase5_e3_dual_encoder_unet_e10`) | 13 ch S2 + 3 ch S1 | `val_select` (`690`) | **62.79%** | **74.61%** | **85.56%** | **98.74%** | **35.79%** | **30.70%** |
| **Phase V `E4` Gated Dual + Dropout** (`phase5_e4_gated_dual_dropout_e10`) | 13 ch S2 + 3 ch S1 + masks | `val_select` (`690`) | 60.75% | 72.69% | 84.40% | 98.58% | 33.29% | 26.09% |

*Under 60% simulated optical cloud occlusion on `val_select`, `E4` retains `50.90%` mIoU vs `E3` (`35.75%`) and `E0` (`32.02%`), and under `E5` out-of-fold calibration (`val_cal`, 296 patches), `E3` `ECE_15bin` improves from `0.01226` to `0.00394`. All Phase V multimodal checkpoints remain deployment-locked; the `986`-patch held-out test partition (`dfc-test-new.csv`) remains sealed and untouched.*

### Scientific Safeguards & Clear Distinctions
- **Custom-trained segmentation models** (`E0` optical U-Net) are strictly gated to 13-band Sentinel-2 L1C inputs; 12-band L2A inputs are explicitly rejected rather than fabricating `B10`.
- **Evidence-level optical–SAR fusion** intersects independent S2 and S1 masks on a common metric UTM grid; **neural multimodal fusion** (`E2–E4`) remains in Phase V research evaluation and deployment-locked.
- **Deterministic geospatial analysis** (`NDVI`, `NDWI`, `NDBI`, metric `km²`, temporal corroboration) is the sole source of quantitative measurements; **external LLM/VLM** planners/synthesizers cannot invent areas, dates, or scene IDs (`verify_numeric_grounding` + `verify_semantic_grounding`).
- **Basemap vs. Scientific Data:** Esri World Imagery is strictly a visual navigation basemap; all analyses run on real Sentinel-2 L1C and Sentinel-1 RTC rasters.

---

## Local Installation & Startup

### 1. Python Environment
```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements-ml.txt   # or requirements-runtime.txt for inference-only
cp .env.example .env
```

Verify the locked checkpoint SHA-256 (`c7125a078a9817c35929fc85657962a867191c53a36f872733cc7c7bd78bf8a7`):
```bash
sha256sum checkpoints/unet_ms13_wce_dice_e10/best.pt
```

### 2. Run Database Migrations & Backend
```bash
.venv/bin/alembic upgrade head
.venv/bin/uvicorn backend.main:app --host 127.0.0.1 --port 8000
```
Health & readiness probes: `http://127.0.0.1:8000/api/v1/health`, `http://127.0.0.1:8000/api/v1/ready`, Swagger API docs: `http://127.0.0.1:8000/docs`.

### 3. Run Frontend
```bash
cd frontend
npm ci
npm run build && npm run start
```
Open `http://localhost:3000` (Landing), `http://localhost:3000/workspace` (Explorer / Studio 3D Globe), `http://localhost:3000/dashboard` (Saved Regions & Personal Hub), `http://localhost:3000/monitor` (Observation Timelines), `http://localhost:3000/reports` (CSV/GeoJSON/JSON/GeoTIFF/PDF Reports), `http://localhost:3000/research` (`E0–E5` Benchmarks), or `http://localhost:3000/auth` (Argon2id Auth).

---

## Docker Production Stack (CPU-Only PyTorch + PostgreSQL 16)

```bash
cp .env.example .env
docker compose up --build -d
```
- `Dockerfile.backend` uses CPU-only PyTorch (`0.19 s` load, `0.086 s` per `256×256` tile on CPU) and packages only the locked `E0` checkpoint (`49.55 MB`) and normalization statistics — excluding the `14 GB` raw training dataset.
- `docker-compose.yml` provisions `postgres:16-alpine`, `backend`, and `frontend` with healthchecks, persistent volumes, and memory limits.

---

## Testing

```bash
.venv/bin/pytest -v
cd frontend && npm run typecheck && npm run build
```

---

## Known Limitations & Attribution

- **Dataset Split Limitation:** `DFC2020` splits (`3,156 / 986 / 986`) are patch-disjoint subsets of the original DFC2020 test ROIs without geolocation metadata; geographically independent generalization is not claimed.
- **Class Uncertainty & Calibration:** `Wetlands` (`28.22%` IoU) and `Barren` (`26.14%` IoU) carry higher uncertainty; production softmax confidence scores are uncalibrated.
- **AOI Cap:** Live inference is capped at `100 km²` per request (`SATQUERY_INFERENCE_MAX_AREA_KM2`) for latency and memory safety.
- **Attribution:** `DFC2020` (`CC BY 4.0`), Copernicus Sentinel-1/2 (ESA), Element84 Earth Search, Microsoft Planetary Computer, NASA Visible Earth (`Public Domain`), Esri World Imagery, OpenStreetMap (`© OpenStreetMap contributors`). See `docs/MODEL_AND_DATA.md` for full citations.
