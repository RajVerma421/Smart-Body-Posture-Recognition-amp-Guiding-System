"""Central configuration for the posture assistant.

Every setting can be overridden with an environment variable, which keeps the
application easy to run locally, in a virtual environment, or in tests.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent

DEFAULT_MODEL_URL = (
    "https://storage.googleapis.com/mediapipe-models/pose_landmarker/"
    "pose_landmarker_lite/float16/1/pose_landmarker_lite.task"
)


def _as_bool(value: str | None, default: bool) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _as_int(name: str, default: int, minimum: int = 0) -> int:
    try:
        return max(minimum, int(os.getenv(name, str(default))))
    except (TypeError, ValueError):
        return default


def _as_float(name: str, default: float, minimum: float = 0.0) -> float:
    try:
        return max(minimum, float(os.getenv(name, str(default))))
    except (TypeError, ValueError):
        return default


@dataclass(frozen=True)
class Config:
    """Runtime settings loaded from ``POSTURE_*`` environment variables."""

    camera_index: int
    camera_width: int
    camera_height: int
    target_fps: float
    jpeg_quality: int
    model_path: Path
    model_url: str
    force_demo: bool
    min_detection_confidence: float
    min_presence_confidence: float
    min_tracking_confidence: float
    host: str
    port: int

    @classmethod
    def from_env(cls) -> "Config":
        model_path = Path(
            os.getenv("POSTURE_MODEL_PATH", str(ROOT / "models" / "pose_landmarker.task"))
        ).expanduser()
        if not model_path.is_absolute():
            model_path = ROOT / model_path

        return cls(
            camera_index=_as_int("POSTURE_CAMERA_INDEX", 0),
            camera_width=_as_int("POSTURE_CAMERA_WIDTH", 960, 320),
            camera_height=_as_int("POSTURE_CAMERA_HEIGHT", 540, 240),
            target_fps=_as_float("POSTURE_FPS", 20.0, 1.0),
            jpeg_quality=_as_int("POSTURE_JPEG_QUALITY", 82, 10),
            model_path=model_path,
            model_url=os.getenv("POSTURE_MODEL_URL", DEFAULT_MODEL_URL),
            force_demo=_as_bool("POSTURE_USE_DEMO", False),
            min_detection_confidence=_as_float("POSTURE_MIN_DETECTION_CONFIDENCE", 0.6),
            min_presence_confidence=_as_float("POSTURE_MIN_PRESENCE_CONFIDENCE", 0.5),
            min_tracking_confidence=_as_float("POSTURE_MIN_TRACKING_CONFIDENCE", 0.6),
            host=os.getenv("POSTURE_HOST", "127.0.0.1"),
            port=_as_int("POSTURE_PORT", 5000, 1),
        )
