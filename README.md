# Real-Time Traffic Flow Analytics

A system that ingests a live video feed, detects vehicles with YOLOv8, computes traffic metrics, and streams everything to a Vue 3 dashboard.

## Stack

- **Backend**: Flask, YOLOv8 (Ultralytics), OpenCV, SQLite
- **Frontend**: Vue 3, Chart.js, Vite
- **Transport**: MJPEG stream, Server-Sent Events

## Quick Start — Local

**Prerequisites**: Python 3.11+, Node.js 18+

```bash
# 1. Install Python dependencies
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# 2. Configure environment
cp .env.example .env
# Edit VIDEO_SOURCE in .env (0 = webcam, or path to a .mp4 file)

# 3. Build the frontend
cd frontend && npm install && npm run build && cd ..

# 4. Run
python run.py
```

Open **http://localhost:8000**.

## Quick Start — Docker

```bash
cp .env.example .env
docker compose up --build
```

## API Endpoints

| Endpoint | Method | Description |
|---|---|---|
| `/api/health` | GET | Liveness check |
| `/api/status` | GET | Model loaded, FPS, uptime, frame count |
| `/api/metrics/live` | GET | Current density, flow rate, congestion |
| `/api/metrics/history?minutes=N` | GET | Minute-level history (default 60) |
| `/api/alerts?limit=N` | GET | Recent HIGH congestion events |
| `/api/stream` | GET | MJPEG video stream with bounding boxes |
| `/api/events` | GET | SSE stream — `metrics` event every 2 s |
| `/api/metrics/export.csv?minutes=N` | GET | CSV export of minute metrics |
| `/api/settings` | GET/POST | Read or update confidence threshold |

## Configuration

Key variables in `.env`:

```env
VIDEO_SOURCE=0                  # webcam index or file path
MODEL_NAME=yolov8n.pt
CONFIDENCE_THRESHOLD=0.4
LOW_DENSITY_THRESHOLD=8
HIGH_DENSITY_THRESHOLD=18
TRACK_TTL_SEC=10.0
SSE_INTERVAL_SEC=2.0
```

See `.env.example` for all options.

## Tests

```bash
pytest -v
```


