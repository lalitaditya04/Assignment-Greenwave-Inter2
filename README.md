# Real-Time Traffic Flow Analytics

End-to-end system that ingests a live video feed, detects vehicles with YOLOv8, computes
traffic metrics, and streams everything to a Vue 3 operator dashboard.

---

## Architecture

```
Video source (webcam / file)
        │
        ▼
  VideoProcessor          ← OpenCV frame capture + YOLOv8 inference + frame annotation
        │  detections (bbox, conf, class)
        ▼
  AnalyticsEngine         ← centroid tracking, density, flow rate, congestion, alerts
        │  live_metric / minute_metric / alert
        ▼
  MetricsStore (SQLite)   ← frame_metrics + minute_metrics + alerts tables
        │
        ▼
  Flask API               ← REST + MJPEG stream + Server-Sent Events
        │
        ▼
  Vue 3 Dashboard         ← Live feed / metrics / chart / alerts + confidence slider
```

### Key Components

| File | Responsibility |
|---|---|
| `app/video_processor.py` | Frame capture loop, YOLO inference, bounding-box annotation, MJPEG encoding |
| `app/analytics.py` | Centroid-based vehicle tracking, rolling-60s flow window, per-minute aggregation, congestion classification |
| `app/database.py` | SQLite WAL-mode time-series storage with indexed `ts` columns |
| `app/api.py` | 9 Flask endpoints: REST + MJPEG + SSE + CSV export + settings |
| `app/config.py` | Frozen `Settings` dataclass loaded entirely from environment variables |
| `frontend/src/App.vue` | Vue 3 SPA: live feed, live metrics, 60-min chart, alert feed, confidence slider |

---

## Design Decisions

### Object Detection
**YOLOv8n (Ultralytics)** — smallest YOLOv8 variant, CPU-capable, detects all COCO vehicle
classes. Weights download automatically via Ultralytics on first run; `.pt` files are `.gitignore`d.

### Vehicle Tracking
Simple **centroid-based matching** (no Kalman filter): each detection's centroid is matched to
the nearest existing track within `TRACK_DISTANCE_PX` pixels. New matches increment the
flow-rate counter. Tracks expire after `TRACK_TTL_SEC` seconds of inactivity. This keeps the
analytics layer dependency-free.

### Flow Rate Definition
"Vehicles in the last 60 seconds" counts **new track entries** in a rolling deque, not raw
detections. A vehicle sitting stationary for 10 s counts as one entry, not 10.

### Congestion Classification
```
density < LOW_DENSITY_THRESHOLD   → LOW
density < HIGH_DENSITY_THRESHOLD  → MEDIUM
density ≥ HIGH_DENSITY_THRESHOLD  → HIGH
```
Both thresholds are env-configurable at runtime.

### SQLite Schema
- `frame_metrics` — one row per processed frame (density, avg_confidence). Index on `ts`.
- `minute_metrics` — `UNIQUE` on `ts` so `INSERT OR REPLACE` is idempotent. Index on `ts`.
- `alerts` — one row per HIGH congestion minute. Index on `ts`.
- WAL journal mode for concurrent reads from the API while the writer runs.

### Real-Time Transport
- **MJPEG** (`multipart/x-mixed-replace`) for the annotated video stream — works in any `<img>` tag with no JS.
- **Server-Sent Events** for metric updates — one-way, auto-reconnecting, no WebSocket overhead.

### Confidence Threshold Slider
The confidence threshold is mutable at runtime via `POST /api/settings`. The Vue slider calls
this endpoint on every `change` event, immediately affecting the next YOLO inference call
without restarting the server.

---

## Project Layout

```
.
├── app/
│   ├── __init__.py        # Flask app factory
│   ├── analytics.py       # AnalyticsEngine
│   ├── api.py             # Blueprint with all endpoints
│   ├── config.py          # Settings dataclass + env loader
│   ├── database.py        # MetricsStore (SQLite)
│   └── video_processor.py # VideoProcessor + YOLO
├── frontend/
│   ├── src/
│   │   ├── App.vue        # Single-page dashboard
│   │   ├── main.js
│   │   └── style.css
│   ├── index.html
│   ├── package.json
│   └── vite.config.js
├── tests/
│   ├── conftest.py
│   ├── test_analytics.py  # 8 analytics unit tests
│   └── test_api.py        # 10 API endpoint tests
├── .env.example
├── docker-compose.yml
├── Dockerfile
├── requirements.txt
└── run.py
```

---

## Quick Start — Local

### Prerequisites
- Python 3.11+ and `pip`
- Node.js 18+ and `npm`

### 1. Create virtual environment and install dependencies

```bash
python3 -m venv .venv
source .venv/bin/activate        # macOS/Linux
# .venv\Scripts\activate         # Windows
pip install -r requirements.txt
```

### 2. Configure environment

```bash
cp .env.example .env
```

Edit `.env` to set your video source:

```env
VIDEO_SOURCE=0          # 0 = default webcam
# VIDEO_SOURCE=/path/to/traffic.mp4   # or a video file
```

> **macOS camera permissions**: Terminal (or iTerm) must have camera access.
> Go to **System Settings → Privacy & Security → Camera** and enable your terminal app.
> Alternatively, point `VIDEO_SOURCE` to a local `.mp4` file to bypass the webcam entirely.

### 3. Build the Vue frontend

```bash
cd frontend
npm install
npm run build
cd ..
```

### 4. Run the backend

```bash
python run.py
```

Open **http://localhost:8000** — the full dashboard loads.

---

## Quick Start — Docker (recommended, single command)

```bash
cp .env.example .env
# edit VIDEO_SOURCE in .env if needed
docker compose up --build
```

The Dockerfile builds the Vue app and serves everything from one container on port 8000.

> For webcam passthrough inside Docker on macOS, use a video file instead:
> `VIDEO_SOURCE=/assets/traffic.mp4` and mount the file via `docker-compose.yml`.

---

## API Reference

| Endpoint | Method | Description |
|---|---|---|
| `/api/health` | GET | `{"ok": true, "ts": ...}` — liveness check |
| `/api/status` | GET | Model loaded, FPS, uptime, frame count |
| `/api/metrics/live` | GET | Current density, flow rate, congestion, avg confidence |
| `/api/metrics/history?minutes=N` | GET | Minute-level history for last N minutes (default 60, max 1440) |
| `/api/alerts?limit=N` | GET | Most recent HIGH congestion events (default 50) |
| `/api/stream` | GET | MJPEG video stream with bounding-box overlays |
| `/api/events` | GET | SSE stream — emits `metrics` event every 2 s |
| `/api/metrics/export.csv?minutes=N` | GET | CSV download of minute metrics |
| `/api/settings` | GET | Current confidence threshold + density thresholds |
| `/api/settings` | POST | Update confidence threshold at runtime `{"confidence_threshold": 0.5}` |

---

## Configuration (`.env`)

```env
PORT=8000
VIDEO_SOURCE=0                  # webcam index or file path
MODEL_NAME=yolov8n.pt           # any Ultralytics model name
CONFIDENCE_THRESHOLD=0.4        # initial detection confidence (also adjustable via UI)
LOW_DENSITY_THRESHOLD=8         # density below this → LOW
HIGH_DENSITY_THRESHOLD=18       # density at/above this → HIGH
TRACK_DISTANCE_PX=60            # centroid match radius in pixels
TRACK_TTL_SEC=2.5               # seconds before a track expires
SSE_INTERVAL_SEC=2.0            # how often SSE pushes metric updates
PROCESS_EVERY_N_FRAMES=1        # skip frames to reduce CPU load (1 = process all)
STREAM_JPEG_QUALITY=75          # MJPEG compression quality (20–100)
DB_PATH=data/traffic_metrics.db
```

---

## Running Tests

```bash
pytest -v
```

**18 tests** covering:
- Analytics: density, congestion thresholds, flow rate, minute aggregation, alerts, track TTL
- API: all 10 endpoints including settings GET/POST

---

## Deliverables Checklist

| # | Deliverable | Status |
|---|---|---|
| 1 | Video processor (frames → YOLO → annotated output) | ✅ |
| 2 | Analytics engine (density, flow rate, congestion, alerts) | ✅ |
| 3 | SQLite time-series storage | ✅ |
| 4 | Flask API — 9 endpoints + MJPEG + SSE | ✅ |
| 5 | Vue dashboard — 4 panels + confidence slider | ✅ |
| 6 | Docker deployment (single `docker compose up --build`) | ✅ |
| 7 | Test suite — 18 tests | ✅ |
| 8 | README with architecture, setup, design decisions | ✅ |
| Nice-to-have | CSV export endpoint | ✅ |
| Nice-to-have | Frontend confidence threshold slider | ✅ |
