# Real-Time Traffic Flow Analytics

End-to-end candidate assignment implementation with:
- Python backend (Flask + YOLO/OpenCV)
- SQLite analytics persistence
- REST + MJPEG + SSE APIs
- Vue 3 dashboard (live feed, metrics, chart, alerts)
- Docker deployment
- Backend test suite (10+ tests)

## Architecture

1. `VideoProcessor` reads frames, runs detection, annotates output, and emits live metrics.
2. `AnalyticsEngine` computes:
- `density` = vehicles in current frame
- `flow_rate` = new tracked vehicle entries in rolling 60s window
- `congestion_level` = LOW/MEDIUM/HIGH by density thresholds
- `avg_confidence` = average detector confidence for frame
3. `MetricsStore` persists frame-level and minute-level metrics into SQLite.
4. Flask API exposes live, historical, alerts, MJPEG stream, SSE events, and CSV export.
5. Vue dashboard subscribes to live SSE, renders MJPEG stream, charts historical metrics, and shows alerts.

## Project Layout

- `app/` backend modules
- `frontend/` Vue dashboard
- `tests/` pytest suite
- `Dockerfile`, `docker-compose.yml`

## Quick Start (Local)

1. Create environment and install dependencies:
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

2. Configure environment:
```bash
cp .env.example .env
# optionally edit VIDEO_SOURCE, thresholds, and DB_PATH
```

3. Build frontend:
```bash
cd frontend
npm install
npm run build
cd ..
```

4. Run backend:
```bash
python run.py
```

5. Open:
- Dashboard: `http://localhost:8000/`
- Health: `http://localhost:8000/api/health`

## Quick Start (Docker)

```bash
cp .env.example .env
docker compose up --build
```

App runs at `http://localhost:8000`.

## API Summary

- `GET /api/health`
- `GET /api/status`
- `GET /api/metrics/live`
- `GET /api/metrics/history?minutes=N`
- `GET /api/alerts`
- `GET /api/stream` (MJPEG)
- `GET /api/events` (SSE)
- `GET /api/metrics/export.csv?minutes=N`

## Testing

Run:
```bash
pytest -q
```

Tests cover analytics logic and API contracts.

## Notes

- YOLO model weights are downloaded automatically by Ultralytics at first run.
- `.pt` files are intentionally ignored by git.
- If OpenCV/Ultralytics is unavailable, backend still boots and exposes APIs, but detections stay empty.
