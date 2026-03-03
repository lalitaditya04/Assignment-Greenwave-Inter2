from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    project_root: Path
    frontend_dist: Path
    db_path: Path
    video_source: str
    model_name: str
    confidence_threshold: float
    low_density_threshold: int
    high_density_threshold: int
    track_distance_px: float
    track_ttl_sec: float
    sse_interval_sec: float
    process_every_n_frames: int
    stream_jpeg_quality: int

    @property
    def video_source_parsed(self):
        if self.video_source.isdigit():
            return int(self.video_source)
        return self.video_source



def _env_float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, str(default)))
    except ValueError:
        return default



def _env_int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except ValueError:
        return default



def load_settings() -> Settings:
    project_root = Path(__file__).resolve().parent.parent
    frontend_dist = project_root / "frontend" / "dist"

    db_default = project_root / "data" / "traffic_metrics.db"
    db_path = Path(os.getenv("DB_PATH", str(db_default))).expanduser().resolve()
    db_path.parent.mkdir(parents=True, exist_ok=True)

    return Settings(
        project_root=project_root,
        frontend_dist=frontend_dist,
        db_path=db_path,
        video_source=os.getenv("VIDEO_SOURCE", "0"),
        model_name=os.getenv("MODEL_NAME", "yolov8n.pt"),
        confidence_threshold=_env_float("CONFIDENCE_THRESHOLD", 0.4),
        low_density_threshold=_env_int("LOW_DENSITY_THRESHOLD", 8),
        high_density_threshold=_env_int("HIGH_DENSITY_THRESHOLD", 18),
        track_distance_px=_env_float("TRACK_DISTANCE_PX", 60.0),
        track_ttl_sec=_env_float("TRACK_TTL_SEC", 10.0),
        sse_interval_sec=_env_float("SSE_INTERVAL_SEC", 2.0),
        process_every_n_frames=max(1, _env_int("PROCESS_EVERY_N_FRAMES", 1)),
        stream_jpeg_quality=max(20, min(100, _env_int("STREAM_JPEG_QUALITY", 75))),
    )
