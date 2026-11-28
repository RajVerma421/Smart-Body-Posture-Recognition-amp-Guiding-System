"""Download the MediaPipe Pose landmark model used by the application.

The application also downloads this file automatically on first use.  This
script is useful when setting up an offline machine in advance::

    python scripts/download_model.py
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config import Config  # noqa: E402
from pose_engine import ensure_model  # noqa: E402


def main() -> None:
    config = Config.from_env()
    path = ensure_model(config.model_path, config.model_url)
    print(f"Pose model ready: {path} ({path.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
