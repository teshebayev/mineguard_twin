# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

MineGuard Twin is a hackathon-style **digital twin of an open-pit mine** that fuses a truck-fleet dispatch simulation with computer-vision safety monitoring (slope/rockfall detection + driver fatigue). The UI is in Russian; jury demo steps live in `README.md`. All commands below run from the repository root (`mineguard_twin/`), which is the git repo — the parent directory is not.

## Commands

```bash
# Full stack via Docker (recommended) — UI on :8501, API + Swagger on :8000/docs
docker-compose up --build

# --- Manual local run (needs Python 3.9+, ideally a venv) ---
pip install -r requirements.txt
python backend/database.py                              # create + seed data/mineguard.db
uvicorn backend.api:app --host 0.0.0.0 --port 8000     # backend
streamlit run app/main.py                               # frontend (separate terminal)

# Standalone driver-CV webcam demo (no backend needed; downloads the MediaPipe model)
python cv_driver/webcam_demo.py
```

There is **no test suite** (pytest is in `requirements.txt` but no test files exist) and **no linter config**. Do not invent test commands.

## Architecture

Three tiers: **Streamlit UI (:8501) → FastAPI (:8000) → SQLite (`data/mineguard.db`)**. The frontend never touches the DB or simulation directly — it only calls the REST API over `BACKEND_URL` (env var, defaults to `http://localhost:8000`).

### SQLite is the message bus, not just storage
`backend/database.py` defines five tables — `events`, `equipment_state`, `routes`, `simulation_kpi`, `slope_history` — and seeds `ROUTE-01..04` and `TRUCK-01..05` on first init. Every layer coordinates *through this shared DB*: CV endpoints and event side-effects write risk levels / route blocks, and the simulation loop reads them back each tick to react. There is no in-memory event bus. When tracing a behavior, follow the DB writes. `slope_history` is the per-section risk time series behind the trend forecast (`GET /api/slope/history` computes least-squares hours-to-critical; `POST /api/slope/history/demo_seed` writes a synthetic 72h demo series marked `source='demo'`).

### The simulation is pre-computed, then replayed with a live overlay
This is the least obvious part. `simulation/openmines_adapter.py::MineSimulation.__init__` runs the **entire** OpenMines SimPy simulation to completion synchronously (`_run_openmines` → `mine.start(total_time=120)`), producing 120 fixed ticks up front. `MineSimulation.step()` then replays one pre-computed tick at a time, and on each tick re-reads `routes` + `equipment_state` from SQLite to overlay live state: a truck at `risk_level='critical'` is force-stopped (speed 0, frozen position), route blocks reroute, etc. So "real-time reactivity" is a projection layer painted over a frozen simulation — editing dispatch logic mid-run has no effect on the underlying truck paths.

`backend/api.py::SimulationRunner` (global singleton `runner`) drives `step()` from a background **daemon thread**, one tick per `1/speed_rate` seconds, persisting truck state to the DB; the frontend polls `GET /api/simulation/state`. The module-level `sim_state` dict is legacy/mirrored — `runner` is the source of truth. (Note: a separate global `sim_state` at the top is only used to shuttle values into the state response.)

### OpenMines adapter translates config and names
The project's `simulation/configs/demo_mine.json` is converted into OpenMines' matrix-based road format inside `_translate_config`. OpenMines truck names (`OfficalTruck1`, `CLTruck1`, …) map to DB IDs (`TRUCK-01`…) via `self.truck_mapping`. **Scenarios** (disabled truck, blocked route, reduced speed, increased shovel load) are applied here by mutating inputs — e.g. a blocked route's distance is set to `999.0`. Scenario runs (`/api/scenario/run`) construct a throwaway `MineSimulation` and deliberately **skip DB writes** (`if not self.scenario:` guards).

### Dispatchers = the Baseline vs Optimized comparison
`"NaiveDispatcher"` is Baseline. `"SmartDispatcher"` is Optimized but actually **proxies to OpenMines' `NearestDispatcher`** (see `_run_openmines`). `simulation/smart_dispatcher.py` is a stubbed-out scaffold with empty methods — not wired in.

### CV modules
- **Driver fatigue, live path**: browser JS (embedded in `app/pages/04_driver_cv.py`) grabs webcam frames, POSTs base64 to `POST /api/driver/stream_frame`. The backend runs MediaPipe **FaceLandmarker**, computes EAR / PERCLOS / MAR + head-pose gaze **+ blink rate (per-min) + a microsleep timer (eyes closed ≥ 1.5 s → `driver_microsleep` critical event, truck force-stopped)**, and runs the **YOLO violation detector** (`cv_driver/violation_detector.py`, weights `cv_driver/models/driver_dms.pt`, classes: eyes/cigarette/phone/seatbelt) on every frame — debounced violations become `driver_phone` / `driver_smoking` / `driver_no_belt` events. Returns an annotated frame and auto-inserts events when thresholds trip (PERCLOS ≥ 25 → critical). Model `cv_driver/models/face_landmarker.task` auto-downloads from Google if absent; the YOLO detector silently disables itself if `driver_dms.pt` is missing.
- **Driver fatigue, manual path**: `POST /api/driver/analyze` takes a fatigue score directly (used by the simulator toggle and `cv_driver/fatigue_detector.py`, which uses the older Face **Mesh** solutions API).
- **Slope CV**: `POST /api/slope/analyze` takes a base64 frame and runs the deterministic classic-CV analyzer in `cv_slope/detect_slope.py` (crack/rockfall contours, road-line Hough, SSIM change detection vs per-section reference frames in `data/reference_frames/`). The 7-component weighted risk formula lives in `cv_slope/risk_score.py`; `traffic_exposure` is fed from the DB (trucks on the section's route). The Streamlit page 03 runs the same analyzer locally. Section→route mapping: `SECTION_ROUTES` in `detect_slope.py`.

### Event side-effects (`backend/api.py::create_event`)
Creating an event is not inert. A `driver_fatigue` event updates the truck's `equipment_state.risk_level`; a `slope_anomaly` at high/critical **auto-blocks** its route; in-cabin violation events map through `DRIVER_VIOLATION_RISK` (`driver_phone`/`driver_no_belt` → high, `driver_smoking` → medium, `driver_microsleep` → critical). Those DB changes are exactly what the next simulation tick reads — this closes the CV → dispatch loop.

### Energy layer (Кейс 11)
`MineSimulation.step()` accumulates fuel **per production stage** (`stage_fuel`: loading/haul/empty/unload/idle/stopped), **per truck** (`truck_fuel`) and **per tick** (`fuel_timeline`). `GET /api/energy/summary` derives kWh/CO₂, idle share, peak ticks (mean + 1.5σ) and over-consumption anomalies (truck > 115% of fleet mean); `app/pages/07_energy.py` renders it. These live only on `runner.sim` — no simulation started means `available: false`.

## Gotchas

- `GET /api/recommendations` is **defined twice** in `backend/api.py` (~line 453 and ~line 863). FastAPI keeps the last registration, so the first (event-based) version is dead code; the live one is the truck-telemetry version.
- `data/mineguard.db` persists state between runs. Use `POST /api/simulation/reset` (or delete the file) to clear risk levels and route blocks; stale critical risk will keep trucks stopped across restarts.
- Browser-side webcam JS hardcodes `http://localhost:8000` (not `BACKEND_URL`) because the browser can't resolve Docker's internal `http://backend:8000` hostname.
- `temp_docker.txt` is a UTF-16 dump of an old driver-CV page — not used; ignore it.
- Both YOLO models are **trained and live**: `cv_driver/models/driver_dms.pt` (mAP50 0.91; notebook `cv_driver/training/train_dms.ipynb`, dataset `data/datasets/`) and `cv_slope/models/slope_yolo.pt` (notebook `cv_slope/training/train_slope.ipynb`, merged dataset builder `cv_slope/training/prepare_slope_data.py`). Backend/Streamlit cache models per process — restart after replacing weights.
- New CV-writing code should insert into `events` with `event_type` values the simulation understands (`driver_fatigue`, `slope_anomaly`, `driver_distraction`) and set `equipment_state` / `routes` accordingly, or the digital-twin loop won't react.
