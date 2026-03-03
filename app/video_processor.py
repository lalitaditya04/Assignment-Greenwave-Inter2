from __future__ import annotations

import base64
import threading
import time
from typing import Any

from app.analytics import AnalyticsEngine
from app.config import Settings
from app.database import MetricsStore

try:
    import cv2  # type: ignore
except Exception:
    cv2 = None

try:
    from ultralytics import YOLO  # type: ignore
except Exception:
    YOLO = None


_b64 = (
    b"/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsL"
    b"DBkSEw8UHRofHh0aHBwgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/2wBDAQkJ"
    b"CQwLDBgNDRgyIRwhMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIy"
    b"MjIyMjIyMjIyMjL/wAARCAAQABADASIAAhEBAxEB/8QAFQABAQAAAAAAAAAAAAAAAAAA"
    b"Af/xAAXAQEBAQEAAAAAAAAAAAAAAAABAAID/9oADAMBAAIQAxAAAAGmQ//EABQQAQAA"
    b"AAAAAAAAAAAAAAAAABD/2gAIAQEAAQUCcf/EABQRAQAAAAAAAAAAAAAAAAAAABD/2gAI"
    b"AQMBAT8BJ//EABQRAQAAAAAAAAAAAAAAAAAAABD/2gAIAQIBAT8BJ//Z"
)
_PLACEHOLDER_JPEG = base64.b64decode(_b64 + b"=" * (-len(_b64) % 4))


class VideoProcessor:
    VEHICLE_CLASSES = {
        "car",
        "motorcycle",
        "bus",
        "truck",
        "bicycle",
    }

    def __init__(
        self,
        settings: Settings,
        analytics: AnalyticsEngine,
        store: MetricsStore,
    ):
        self.settings = settings
        self.analytics = analytics
        self.store = store

        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

        self._model = None
        self._model_loaded = False
        self._last_error: str | None = None

        self._start_ts = time.time()
        self._frame_count = 0
        self._fps = 0.0
        self._last_frame_ts = self._start_ts

        self._latest_jpeg = _PLACEHOLDER_JPEG
        self._latest_metric = self.analytics.get_live_metric()
        self._confidence_threshold = settings.confidence_threshold

    def _load_model(self) -> None:
        if YOLO is None:
            self._last_error = "ultralytics not installed; running without detections"
            return

        try:
            self._model = YOLO(self.settings.model_name)
            self._model_loaded = True
        except Exception as exc:
            self._last_error = f"model_load_failed: {exc}"
            self._model_loaded = False

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return

        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2)

    def _read_and_process_open_cv(self) -> None:
        if cv2 is None:
            while not self._stop_event.is_set():
                now = time.time()
                live_metric, minute_metric, alert = self.analytics.process_frame([], now)
                self.store.insert_frame_metric(
                    ts=live_metric["ts"],
                    density=live_metric["density"],
                    avg_confidence=live_metric["avg_confidence"],
                    detection_count=live_metric["detection_count"],
                )
                if minute_metric:
                    self.store.insert_minute_metric(**minute_metric)
                if alert:
                    self.store.insert_alert(**alert)
                with self._lock:
                    self._latest_metric = live_metric
                time.sleep(1.0)
            return

        cap = cv2.VideoCapture(self.settings.video_source_parsed)
        if not cap.isOpened():
            self._last_error = f"unable to open source: {self.settings.video_source}"

        frame_index = 0
        while not self._stop_event.is_set():
            if not cap.isOpened():
                time.sleep(1.0)
                cap = cv2.VideoCapture(self.settings.video_source_parsed)
                continue

            ok, frame = cap.read()
            if not ok:
                if isinstance(self.settings.video_source_parsed, int):
                    time.sleep(0.2)
                    continue
                cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                continue

            frame_index += 1
            if frame_index % self.settings.process_every_n_frames != 0:
                continue

            detections = self._detect_vehicles(frame)
            annotated = self._annotate_frame(frame, detections)

            now = time.time()
            live_metric, minute_metric, alert = self.analytics.process_frame(detections, now)
            self.store.insert_frame_metric(
                ts=live_metric["ts"],
                density=live_metric["density"],
                avg_confidence=live_metric["avg_confidence"],
                detection_count=live_metric["detection_count"],
            )
            if minute_metric:
                self.store.insert_minute_metric(**minute_metric)
            if alert:
                self.store.insert_alert(**alert)

            ok, encoded = cv2.imencode(
                ".jpg",
                annotated,
                [int(cv2.IMWRITE_JPEG_QUALITY), self.settings.stream_jpeg_quality],
            )
            if ok:
                jpeg_bytes = encoded.tobytes()
            else:
                jpeg_bytes = _PLACEHOLDER_JPEG

            dt = now - self._last_frame_ts
            if dt > 0:
                instant_fps = 1.0 / dt
                self._fps = (0.85 * self._fps) + (0.15 * instant_fps) if self._fps else instant_fps
            self._last_frame_ts = now
            self._frame_count += 1

            with self._lock:
                self._latest_jpeg = jpeg_bytes
                self._latest_metric = live_metric

        cap.release()

    def _run_loop(self) -> None:
        self._load_model()
        try:
            self._read_and_process_open_cv()
        except Exception as exc:
            self._last_error = f"processing_error: {exc}"

    def get_confidence_threshold(self) -> float:
        with self._lock:
            return self._confidence_threshold

    def set_confidence_threshold(self, threshold: float) -> None:
        with self._lock:
            self._confidence_threshold = max(0.05, min(0.95, float(threshold)))

    def _detect_vehicles(self, frame) -> list[dict[str, Any]]:
        if not self._model_loaded or self._model is None:
            return []

        with self._lock:
            conf = self._confidence_threshold

        results = self._model(
            frame,
            conf=conf,
            verbose=False,
        )
        if not results:
            return []

        result = results[0]
        detections: list[dict[str, Any]] = []

        names = getattr(result, "names", {})
        for box in result.boxes:
            cls_idx = int(box.cls.item())
            conf = float(box.conf.item())
            class_name = names.get(cls_idx, str(cls_idx)).lower()
            if class_name not in self.VEHICLE_CLASSES:
                continue
            x1, y1, x2, y2 = [int(v) for v in box.xyxy[0].tolist()]
            detections.append(
                {
                    "bbox": (x1, y1, x2, y2),
                    "confidence": conf,
                    "class_name": class_name,
                }
            )

        return detections

    def _annotate_frame(self, frame, detections: list[dict[str, Any]]):
        if cv2 is None:
            return frame

        for det in detections:
            x1, y1, x2, y2 = det["bbox"]
            conf = det["confidence"]
            class_name = det["class_name"]
            label = f"{class_name} {conf:.2f}"
            cv2.rectangle(frame, (x1, y1), (x2, y2), (60, 180, 75), 2)
            cv2.putText(
                frame,
                label,
                (x1, max(y1 - 8, 12)),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.5,
                (50, 220, 50),
                1,
                cv2.LINE_AA,
            )
        return frame

    def get_status(self) -> dict[str, Any]:
        with self._lock:
            return {
                "model_loaded": self._model_loaded,
                "fps": round(self._fps, 2),
                "uptime_sec": round(time.time() - self._start_ts, 2),
                "frame_count": self._frame_count,
                "last_error": self._last_error,
            }

    def get_live_metrics(self) -> dict[str, Any]:
        with self._lock:
            return dict(self._latest_metric)

    def get_latest_jpeg(self) -> bytes:
        with self._lock:
            return self._latest_jpeg

    def iter_mjpeg_frames(self):
        while not self._stop_event.is_set():
            frame = self.get_latest_jpeg()
            yield (
                b"--frame\r\n"
                b"Content-Type: image/jpeg\r\n\r\n" + frame + b"\r\n"
            )
            time.sleep(0.08)
