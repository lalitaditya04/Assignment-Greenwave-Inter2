from __future__ import annotations

import atexit
from pathlib import Path

from flask import Flask, jsonify, send_from_directory

from app.analytics import AnalyticsEngine
from app.api import create_api_blueprint
from app.config import load_settings
from app.database import MetricsStore
from app.video_processor import VideoProcessor

try:
    from flask_cors import CORS
except Exception:
    CORS = None



def create_app(test_config: dict | None = None) -> Flask:
    settings = load_settings()

    app = Flask(__name__)
    app.config["SETTINGS"] = settings
    app.config["TESTING"] = False

    if test_config:
        app.config.update(test_config)

    db_instance = app.config.get("DB_INSTANCE")
    store = db_instance if db_instance is not None else MetricsStore(settings.db_path)

    analytics_instance = app.config.get("ANALYTICS_INSTANCE")
    analytics = analytics_instance if analytics_instance is not None else AnalyticsEngine(
        low_density_threshold=settings.low_density_threshold,
        high_density_threshold=settings.high_density_threshold,
        track_distance_px=settings.track_distance_px,
        track_ttl_sec=settings.track_ttl_sec,
    )

    processor_instance = app.config.get("PROCESSOR_INSTANCE")
    processor = processor_instance if processor_instance is not None else VideoProcessor(
        settings=settings,
        analytics=analytics,
        store=store,
    )

    app.extensions["metrics_store"] = store
    app.extensions["analytics"] = analytics
    app.extensions["processor"] = processor

    if CORS is not None:
        CORS(app)

    app.register_blueprint(create_api_blueprint(processor=processor, store=store, settings=settings))

    @app.get("/")
    def index():
        index_file = settings.frontend_dist / "index.html"
        if index_file.exists():
            return send_from_directory(settings.frontend_dist, "index.html")
        return jsonify(
            {
                "message": "Frontend dist not found. Build Vue app in /frontend first.",
                "api": "/api/health",
            }
        )

    @app.get("/<path:path>")
    def static_proxy(path: str):
        api_prefix = "api/"
        if path.startswith(api_prefix):
            return jsonify({"error": "not found"}), 404

        file_path = settings.frontend_dist / path
        if file_path.exists() and file_path.is_file():
            return send_from_directory(settings.frontend_dist, path)

        # SPA fallback
        index_file = settings.frontend_dist / "index.html"
        if index_file.exists():
            return send_from_directory(settings.frontend_dist, "index.html")
        return jsonify({"error": "not found"}), 404

    if not app.config.get("TESTING", False):
        processor.start()

    def _shutdown() -> None:
        try:
            processor.stop()
        except Exception:
            pass
        try:
            store.close()
        except Exception:
            pass

    atexit.register(_shutdown)

    return app
