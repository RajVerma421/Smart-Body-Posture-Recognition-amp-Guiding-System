import json
import time
from pathlib import Path

import pytest

from app import create_app
from camera_worker import DEMO_PATTERNS
from config import Config


@pytest.fixture()
def app_client():
    app = create_app(Config.from_env())
    app.config.update(TESTING=True)
    worker = app.extensions["worker"]
    with app.test_client() as client:
        yield client, worker
    worker.close()


def wait_for(predicate, timeout=4.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.05)
    return False


def test_health_endpoint(app_client):
    client, _ = app_client
    response = client.get("/health")
    assert response.status_code == 200
    assert response.get_json()["ok"] is True


def test_demo_covers_four_head_and_shoulder_examples():
    names = {pattern["name"] for pattern in DEMO_PATTERNS}
    assert names == {
        "Good posture", "Head to one side", "Slouching", "Uneven shoulders"
    }


def test_index_page_serves_dashboard(app_client):
    client, _ = app_client
    response = client.get("/")
    assert response.status_code == 200
    assert b"PostureGuide" in response.data
    assert b"/video_feed" in response.data
    assert b"WHAT&#39;S HAPPENING RIGHT NOW" in response.data or b"WHAT'S HAPPENING RIGHT NOW" in response.data
    assert b"BEGINNER GUIDE" in response.data
    assert b"Focus mode" in response.data
    assert b"LAPTOP-CAMERA POSTURE POSTERS" not in response.data
    assert b"COLLEGE MAJOR PROJECT" not in response.data
    assert b'<base href="/">' in response.data
    assert b'href="static/style.css"' in response.data
    assert b'src="static/script.js"' in response.data
    assert b'src="static/browser_engine.js"' in response.data
    assert b'id="camera-video"' in response.data
    assert b'id="overlay-canvas"' in response.data
    assert b"{{" not in response.data


def test_shared_browser_assets_are_served(app_client):
    client, _ = app_client
    for path in (
        "/static/style.css",
        "/static/analyzer.js",
        "/static/browser_engine.js",
        "/static/script.js",
    ):
        assert client.get(path).status_code == 200


def test_vercel_config_serves_index_as_static_site():
    root = Path(__file__).parents[1]
    config = json.loads((root / "vercel.json").read_text(encoding="utf-8"))
    assert {"source": "/", "destination": "/templates/index.html"} in config["rewrites"]
    assert config["framework"] is None
    assert config["installCommand"] == ""
    ignore = (root / ".vercelignore").read_text(encoding="utf-8")
    assert "app.py" in ignore or "*.py" in ignore
    assert json.loads((root / "health").read_text(encoding="utf-8"))["ok"] is False


def test_status_endpoint_has_expected_shape(app_client):
    client, _ = app_client
    data = client.get("/api/status").get_json()
    for key in (
        "status", "message", "score", "mode", "state", "fps", "metrics",
        "updated_at", "detected", "landmarks", "scenario", "checked",
        "confidence", "thresholds",
    ):
        assert key in data
    assert 0 <= data["score"] <= 100


def test_camera_actions_and_validation(app_client):
    client, worker = app_client
    assert client.post("/api/camera", json={"action": "demo"}).get_json()["ok"] is True
    assert wait_for(lambda: worker.status()["mode"] == "demo")
    assert wait_for(lambda: worker.status()["detected"] is True)
    assert worker.status()["landmarks"] == 33
    assert worker.status()["checked"] is True
    assert client.get("/api/camera").get_json()["mode"] == "demo"
    assert client.post("/api/camera", json={"action": "stop"}).get_json()["state"] == "stopped"
    invalid = client.post("/api/camera", json={"action": "explode"})
    assert invalid.status_code == 400
    assert invalid.get_json()["ok"] is False


def test_demo_stream_emits_jpeg_frames(app_client):
    client, worker = app_client
    worker.start("demo")
    assert wait_for(lambda: worker.snapshot()[0] is not None)

    response = client.get("/video_feed", buffered=False)
    assert response.status_code == 200
    assert response.mimetype == "multipart/x-mixed-replace"
    chunk = next(response.response)
    assert b"--frame" in chunk
    assert b"\xff\xd8\xff" in chunk
    response.close()
