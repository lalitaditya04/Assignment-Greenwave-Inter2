from __future__ import annotations

import csv
import io
import json
import time
from datetime import datetime, timezone

from flask import Blueprint, Response, jsonify, request, stream_with_context, abort

from app.config import Settings
from app.database import MetricsStore



def create_api_blueprint(processor, store: MetricsStore, settings: Settings) -> Blueprint:
    bp = Blueprint("api", __name__, url_prefix="/api")

    @bp.get("/health")
    def health():
        return jsonify({"ok": True, "ts": time.time()})

    @bp.get("/status")
    def status():
        return jsonify(processor.get_status())

    @bp.get("/metrics/live")
    def metrics_live():
        return jsonify(processor.get_live_metrics())

    @bp.get("/metrics/history")
    def metrics_history():
        minutes = request.args.get("minutes", default=60, type=int)
        minutes = min(max(minutes, 1), 24 * 60)
        return jsonify(
            {
                "minutes": minutes,
                "points": store.get_history(minutes=minutes),
            }
        )

    @bp.get("/alerts")
    def alerts():
        limit = request.args.get("limit", default=50, type=int)
        return jsonify({"alerts": store.get_recent_alerts(limit=limit)})

    @bp.get("/stream")
    def stream():
        return Response(
            stream_with_context(processor.iter_mjpeg_frames()),
            mimetype="multipart/x-mixed-replace; boundary=frame",
        )

    @bp.get("/events")
    def events():
        def event_stream():
            while True:
                payload = processor.get_live_metrics()
                payload["server_time"] = datetime.now(timezone.utc).isoformat()
                yield f"event: metrics\ndata: {json.dumps(payload)}\n\n"
                time.sleep(settings.sse_interval_sec)

        return Response(
            stream_with_context(event_stream()),
            mimetype="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            },
        )

    @bp.get("/settings")
    def get_settings():
        return jsonify(
            {
                "confidence_threshold": processor.get_confidence_threshold(),
                "low_density_threshold": settings.low_density_threshold,
                "high_density_threshold": settings.high_density_threshold,
            }
        )

    @bp.post("/settings")
    def update_settings():
        data = request.get_json(silent=True) or {}
        if "confidence_threshold" in data:
            try:
                threshold = float(data["confidence_threshold"])
            except (TypeError, ValueError):
                abort(400, description="confidence_threshold must be a number")
            processor.set_confidence_threshold(threshold)
        return jsonify({"ok": True, "confidence_threshold": processor.get_confidence_threshold()})

    @bp.get("/metrics/export.csv")
    def export_csv():
        minutes = request.args.get("minutes", default=60, type=int)
        points = store.get_history(minutes=max(1, minutes))

        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(["ts", "flow_rate", "congestion_level", "density_avg", "peak_density"])
        for p in points:
            writer.writerow(
                [
                    p["ts"],
                    p["flow_rate"],
                    p["congestion_level"],
                    p["density_avg"],
                    p["peak_density"],
                ]
            )

        return Response(
            output.getvalue(),
            mimetype="text/csv",
            headers={
                "Content-Disposition": f"attachment; filename=metrics_{minutes}m.csv"
            },
        )

    return bp
