import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Unit tests must never open a real webcam or download a model.
os.environ.setdefault("POSTURE_USE_DEMO", "1")
