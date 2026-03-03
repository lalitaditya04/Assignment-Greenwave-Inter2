from __future__ import annotations

import math
import threading
import time
from collections import deque
from dataclasses import dataclass
from typing import Any


@dataclass
class Track:
    track_id: int
    centroid: tuple[float, float]
    last_seen: float


class AnalyticsEngine:
    def __init__(
        self,
        low_density_threshold: int = 8,
        high_density_threshold: int = 18,
        track_distance_px: float = 60.0,
        track_ttl_sec: float = 2.5,
    ):
        self.low_density_threshold = low_density_threshold
        self.high_density_threshold = high_density_threshold
        self.track_distance_px = track_distance_px
        self.track_ttl_sec = track_ttl_sec

        self._lock = threading.Lock()
        self._tracks: dict[int, Track] = {}
        self._next_track_id = 1
        self._vehicle_entry_events: deque[float] = deque()

        self._active_minute: int | None = None
        self._active_minute_densities: list[int] = []
        self._active_minute_peak_density = 0

        self._latest_live: dict[str, Any] = {
            "ts": time.time(),
            "density": 0,
            "flow_rate": 0,
            "congestion_level": "LOW",
            "avg_confidence": 0.0,
            "detection_count": 0,
        }

    def _congestion_from_density(self, density: int) -> str:
        if density >= self.high_density_threshold:
            return "HIGH"
        if density >= self.low_density_threshold:
            return "MEDIUM"
        return "LOW"

    def _cleanup_tracks(self, now_ts: float) -> None:
        stale_ids = [
            tid
            for tid, track in self._tracks.items()
            if (now_ts - track.last_seen) > self.track_ttl_sec
        ]
        for tid in stale_ids:
            self._tracks.pop(tid, None)

    @staticmethod
    def _centroid(bbox: tuple[int, int, int, int]) -> tuple[float, float]:
        x1, y1, x2, y2 = bbox
        return (x1 + x2) / 2.0, (y1 + y2) / 2.0

    @staticmethod
    def _distance(a: tuple[float, float], b: tuple[float, float]) -> float:
        return math.hypot(a[0] - b[0], a[1] - b[1])

    def _assign_tracks(
        self, detections: list[dict[str, Any]], now_ts: float
    ) -> tuple[list[dict[str, Any]], int]:
        used_tracks: set[int] = set()
        new_tracks = 0

        for det in detections:
            centroid = self._centroid(det["bbox"])
            best_track_id = None
            best_distance = float("inf")

            for tid, track in self._tracks.items():
                if tid in used_tracks:
                    continue
                dist = self._distance(centroid, track.centroid)
                if dist < best_distance and dist <= self.track_distance_px:
                    best_distance = dist
                    best_track_id = tid

            if best_track_id is None:
                best_track_id = self._next_track_id
                self._next_track_id += 1
                self._vehicle_entry_events.append(now_ts)
                new_tracks += 1
                self._tracks[best_track_id] = Track(
                    track_id=best_track_id, centroid=centroid, last_seen=now_ts
                )
            else:
                self._tracks[best_track_id].centroid = centroid
                self._tracks[best_track_id].last_seen = now_ts

            used_tracks.add(best_track_id)
            det["track_id"] = best_track_id

        return detections, new_tracks

    def _trim_flow_window(self, now_ts: float) -> None:
        cutoff = now_ts - 60.0
        while self._vehicle_entry_events and self._vehicle_entry_events[0] < cutoff:
            self._vehicle_entry_events.popleft()

    def _finalize_minute(self, minute_key: int) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
        if self._active_minute is None or minute_key == self._active_minute:
            return None, None

        prev_minute_start = self._active_minute * 60
        prev_minute_end = prev_minute_start + 60

        flow_for_minute = sum(
            1
            for ts in self._vehicle_entry_events
            if prev_minute_start <= ts < prev_minute_end
        )

        density_avg = (
            sum(self._active_minute_densities) / len(self._active_minute_densities)
            if self._active_minute_densities
            else 0.0
        )
        peak_density = self._active_minute_peak_density
        congestion_level = self._congestion_from_density(peak_density)

        minute_metric = {
            "ts": float(prev_minute_start),
            "flow_rate": int(flow_for_minute),
            "congestion_level": congestion_level,
            "density_avg": float(round(density_avg, 3)),
            "peak_density": int(peak_density),
        }

        alert = None
        if congestion_level == "HIGH":
            alert = {
                "ts": float(prev_minute_end),
                "congestion_level": "HIGH",
                "peak_density": int(peak_density),
            }

        self._active_minute = minute_key
        self._active_minute_densities = []
        self._active_minute_peak_density = 0

        return minute_metric, alert

    def process_frame(
        self,
        detections: list[dict[str, Any]],
        now_ts: float | None = None,
    ) -> tuple[dict[str, Any], dict[str, Any] | None, dict[str, Any] | None]:
        now_ts = now_ts if now_ts is not None else time.time()

        with self._lock:
            self._cleanup_tracks(now_ts)
            detections, _ = self._assign_tracks(detections, now_ts)
            self._trim_flow_window(now_ts)

            density = len(detections)
            avg_confidence = (
                sum(float(d.get("confidence", 0.0)) for d in detections) / density
                if density
                else 0.0
            )
            flow_rate = len(self._vehicle_entry_events)
            congestion_level = self._congestion_from_density(density)

            minute_key = int(now_ts // 60)
            if self._active_minute is None:
                self._active_minute = minute_key

            minute_metric, alert = self._finalize_minute(minute_key)

            self._active_minute_densities.append(density)
            self._active_minute_peak_density = max(
                self._active_minute_peak_density, density
            )

            live_metric = {
                "ts": now_ts,
                "density": density,
                "flow_rate": flow_rate,
                "congestion_level": congestion_level,
                "avg_confidence": round(avg_confidence, 4),
                "detection_count": density,
            }
            self._latest_live = live_metric

            return live_metric, minute_metric, alert

    def get_live_metric(self) -> dict[str, Any]:
        with self._lock:
            return dict(self._latest_live)
