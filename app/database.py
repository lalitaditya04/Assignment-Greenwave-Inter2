from __future__ import annotations

import sqlite3
import threading
import time
from pathlib import Path
from typing import Any


class MetricsStore:
    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock:
            self._conn.executescript(
                """
                PRAGMA journal_mode=WAL;

                CREATE TABLE IF NOT EXISTS frame_metrics (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts REAL NOT NULL,
                    density INTEGER NOT NULL,
                    avg_confidence REAL NOT NULL,
                    detection_count INTEGER NOT NULL
                );

                CREATE TABLE IF NOT EXISTS minute_metrics (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts REAL NOT NULL UNIQUE,
                    flow_rate INTEGER NOT NULL,
                    congestion_level TEXT NOT NULL,
                    density_avg REAL NOT NULL,
                    peak_density INTEGER NOT NULL
                );

                CREATE TABLE IF NOT EXISTS alerts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts REAL NOT NULL,
                    congestion_level TEXT NOT NULL,
                    peak_density INTEGER NOT NULL,
                    acknowledged INTEGER NOT NULL DEFAULT 0
                );

                CREATE INDEX IF NOT EXISTS idx_frame_metrics_ts ON frame_metrics(ts);
                CREATE INDEX IF NOT EXISTS idx_minute_metrics_ts ON minute_metrics(ts);
                CREATE INDEX IF NOT EXISTS idx_alerts_ts ON alerts(ts);
                """
            )
            self._conn.commit()

    def insert_frame_metric(
        self,
        ts: float,
        density: int,
        avg_confidence: float,
        detection_count: int,
    ) -> None:
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO frame_metrics (ts, density, avg_confidence, detection_count)
                VALUES (?, ?, ?, ?)
                """,
                (ts, density, avg_confidence, detection_count),
            )
            self._conn.commit()

    def insert_minute_metric(
        self,
        ts: float,
        flow_rate: int,
        congestion_level: str,
        density_avg: float,
        peak_density: int,
    ) -> None:
        with self._lock:
            self._conn.execute(
                """
                INSERT OR REPLACE INTO minute_metrics
                    (ts, flow_rate, congestion_level, density_avg, peak_density)
                VALUES (?, ?, ?, ?, ?)
                """,
                (ts, flow_rate, congestion_level, density_avg, peak_density),
            )
            self._conn.commit()

    def insert_alert(self, ts: float, congestion_level: str, peak_density: int) -> None:
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO alerts (ts, congestion_level, peak_density)
                VALUES (?, ?, ?)
                """,
                (ts, congestion_level, peak_density),
            )
            self._conn.commit()

    def get_history(self, minutes: int = 60) -> list[dict[str, Any]]:
        cutoff = time.time() - (minutes * 60)
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT ts, flow_rate, congestion_level, density_avg, peak_density
                FROM minute_metrics
                WHERE ts >= ?
                ORDER BY ts ASC
                """,
                (cutoff,),
            ).fetchall()
        return [dict(row) for row in rows]

    def get_recent_alerts(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT id, ts, congestion_level, peak_density, acknowledged
                FROM alerts
                ORDER BY ts DESC
                LIMIT ?
                """,
                (max(1, limit),),
            ).fetchall()
        return [dict(row) for row in rows]

    def close(self) -> None:
        with self._lock:
            self._conn.close()
