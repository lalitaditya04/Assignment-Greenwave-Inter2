import json

from app import create_app
from app.database import MetricsStore


class FakeProcessor:
    def __init__(self):
        self.started = False
        self.stopped = False

    def start(self):
        self.started = True

    def stop(self):
        self.stopped = True

    def get_status(self):
        return {
            "model_loaded": True,
            "fps": 12.3,
            "uptime_sec": 10.0,
            "frame_count": 100,
            "last_error": None,
        }

    def get_live_metrics(self):
        return {
            "ts": 1000.0,
            "density": 4,
            "flow_rate": 9,
            "congestion_level": "MEDIUM",
            "avg_confidence": 0.77,
            "detection_count": 4,
        }

    def iter_mjpeg_frames(self):
        frame = b"--frame\r\nContent-Type: image/jpeg\r\n\r\nabc\r\n"
        while True:
            yield frame



def test_health_endpoint(tmp_path):
    db = MetricsStore(tmp_path / "metrics.db")
    app = create_app(
        {
            "TESTING": True,
            "DB_INSTANCE": db,
            "PROCESSOR_INSTANCE": FakeProcessor(),
        }
    )

    client = app.test_client()
    res = client.get("/api/health")

    assert res.status_code == 200
    assert res.json["ok"] is True



def test_status_endpoint(tmp_path):
    db = MetricsStore(tmp_path / "metrics.db")
    app = create_app(
        {
            "TESTING": True,
            "DB_INSTANCE": db,
            "PROCESSOR_INSTANCE": FakeProcessor(),
        }
    )

    client = app.test_client()
    res = client.get("/api/status")

    assert res.status_code == 200
    assert res.json["model_loaded"] is True
    assert res.json["frame_count"] == 100



def test_live_metrics_endpoint(tmp_path):
    db = MetricsStore(tmp_path / "metrics.db")
    app = create_app(
        {
            "TESTING": True,
            "DB_INSTANCE": db,
            "PROCESSOR_INSTANCE": FakeProcessor(),
        }
    )
    client = app.test_client()

    res = client.get("/api/metrics/live")
    assert res.status_code == 200
    assert res.json["density"] == 4
    assert res.json["congestion_level"] == "MEDIUM"



def test_history_endpoint_returns_points(tmp_path):
    db = MetricsStore(tmp_path / "metrics.db")
    db.insert_minute_metric(
        ts=1000.0,
        flow_rate=7,
        congestion_level="LOW",
        density_avg=3.3,
        peak_density=5,
    )

    app = create_app(
        {
            "TESTING": True,
            "DB_INSTANCE": db,
            "PROCESSOR_INSTANCE": FakeProcessor(),
        }
    )
    client = app.test_client()

    res = client.get("/api/metrics/history?minutes=120")

    assert res.status_code == 200
    assert len(res.json["points"]) == 1
    assert res.json["points"][0]["flow_rate"] == 7



def test_alerts_endpoint_returns_latest(tmp_path):
    db = MetricsStore(tmp_path / "metrics.db")
    db.insert_alert(ts=1001.0, congestion_level="HIGH", peak_density=19)

    app = create_app(
        {
            "TESTING": True,
            "DB_INSTANCE": db,
            "PROCESSOR_INSTANCE": FakeProcessor(),
        }
    )
    client = app.test_client()

    res = client.get("/api/alerts")

    assert res.status_code == 200
    assert len(res.json["alerts"]) == 1
    assert res.json["alerts"][0]["congestion_level"] == "HIGH"



def test_sse_endpoint_streams_metrics(tmp_path):
    db = MetricsStore(tmp_path / "metrics.db")
    app = create_app(
        {
            "TESTING": True,
            "DB_INSTANCE": db,
            "PROCESSOR_INSTANCE": FakeProcessor(),
        }
    )
    client = app.test_client()

    res = client.get("/api/events", buffered=False)
    first_chunk = next(res.response).decode("utf-8")

    assert "event: metrics" in first_chunk
    payload = first_chunk.split("data: ", 1)[1].strip()
    parsed = json.loads(payload)
    assert parsed["density"] == 4



def test_stream_endpoint_mjpeg_content_type(tmp_path):
    db = MetricsStore(tmp_path / "metrics.db")
    app = create_app(
        {
            "TESTING": True,
            "DB_INSTANCE": db,
            "PROCESSOR_INSTANCE": FakeProcessor(),
        }
    )
    client = app.test_client()

    res = client.get("/api/stream")

    assert res.status_code == 200
    assert "multipart/x-mixed-replace" in res.headers.get("Content-Type", "")



def test_export_csv_endpoint(tmp_path):
    db = MetricsStore(tmp_path / "metrics.db")
    db.insert_minute_metric(
        ts=1200.0,
        flow_rate=12,
        congestion_level="MEDIUM",
        density_avg=8.5,
        peak_density=13,
    )

    app = create_app(
        {
            "TESTING": True,
            "DB_INSTANCE": db,
            "PROCESSOR_INSTANCE": FakeProcessor(),
        }
    )
    client = app.test_client()

    res = client.get("/api/metrics/export.csv?minutes=120")

    assert res.status_code == 200
    assert "text/csv" in res.headers.get("Content-Type", "")
    body = res.get_data(as_text=True)
    assert "flow_rate" in body
    assert "12" in body
