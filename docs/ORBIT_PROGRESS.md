# SatQuery AI — Project ORBIT Progress Tracker

**Branch:** `feature/orbit-platform`  
**Preserved Baseline:** `main` @ `37427ba` (`tag: backup/pre-orbit-platform`)  
**Isolated ORBIT DB:** `data/satquery_orbit.db` (`data/satquery.db` & `data/satquery.db.pre-orbit.bak` preserved untouched)

| Milestone | Scope | Status | Commit SHA |
|---|---|---|---|
| **Phase 0** | Git safety, backup tag, `feature/orbit-platform` branch, checkpoint SHA-256 verification | **Done** | `37427ba` (base) |
| **Milestone A** | Safe foundation, isolated DB, antimeridian/AOI safety, unified Orbital design tokens | **Done** | `219060f` |
| **Milestone B** | Unified product navigation shell, Explorer/Studio continuity, landing polish | **Done** | `219060f` |
| **Milestone C** | Backend auth (Argon2id + HttpOnly sessions + CSRF), Personal Dashboard, Saved Regions | **Done** | `19910b7` |
| **Milestone D** | Guided Earth Intelligence Applications (Agri, Water, Urban, Env, Disaster, Research) | **Done** | `70fd2ac` |
| **Milestone E** | Monitor (observation timelines, change tracking) & Reproducible Reports (PDF/CSV/GeoJSON) | **Done** | `70fd2ac` |
| **Milestone F** | AI & Scientific Research (Gemini adapter hardening, E0–E5 comparative research view) | **Done** | `7d7ff21` |
| **Milestone G** | Production Engineering (PostGIS/Postgres, observability, product analytics, Docker/CI) | **Done** | `4888a52` |
| **Milestone H** | Final Regression Suites, Performance/Accessibility Audit, README, & Walkthrough | **Done** | pending commit |

## Scientific & Blockers Status
- **Locked Production Model (`E0`):** `checkpoints/unet_ms13_wce_dice_e10/best.pt` (`4,321,512` params, `58.01%` val mIoU, SHA-256 `c7125a078a9817c35929fc85657962a867191c53a36f872733cc7c7bd78bf8a7`).
- **Held-Out Test Split (`986` patches):** Sealed and untouched.
- **External Credentials Blocker:** `GEMINI_API_KEY` not yet provided (deterministic fallback active; mocked tests only until live key provided).
