"""Smart Body Posture Recognition & Guiding System.

Run locally with::

    python app.py

Then open http://127.0.0.1:5000 in a browser.
"""
from __future__ import annotations

import atexit
import logging

from flask import Flask, Response, jsonify, render_template, request

from camera_worker import CameraWorker
from config import Config

logger = logging.getLogger(__name__)
VERSION = "1.0.0"


def create_app(config: Config | None = None) -> Flask:
    """Application factory; keeps tests and production setup separate."""
    config = config or Config.from_env()
    # index.html lives at the repository root so the same file is served
    # directly by Vercel and by Flask locally.
    app = Flask(__name__, template_folder=".")
    app.config["POSTURE_CONFIG"] = config

    worker = CameraWorker(config)
    app.extensions["worker"] = worker

    @app.route("/")
    def index():
        return render_template("index.html")

    @app.route("/video_feed")
    def video_feed():
        worker.ensure_running()

        def generate():
            while True:
                frame = worker.wait_for_frame()
                if frame is None or not frame:
                    frame = worker.placeholder
                yield (
                    b"--frame\r\n"
                    b"Content-Type: image/jpeg\r\n"
                    b"Cache-Control: no-store\r\n\r\n"
                    + frame
                    + b"\r\n"
                )

        return Response(
            generate(),
            mimetype="multipart/x-mixed-replace; boundary=frame",
            headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
        )

    @app.route("/api/status")
    def api_status():
        return jsonify(worker.status())

    @app.route("/api/camera", methods=["GET", "POST"])
    def api_camera():
        if request.method == "GET":
            state = worker.status()
            return jsonify(
                {
                    "ok": True,
                    "state": state["state"],
                    "mode": state["mode"],
                    "camera": state["camera"],
                }
            )

        payload = request.get_json(silent=True) or {}
        action = str(payload.get("action", "")).lower()
        if action in {"start", "live"}:
            state = worker.start("live")
        elif action in {"stop", "off"}:
            state = worker.stop()
        elif action == "demo":
            state = worker.start("demo")
        else:
            return jsonify(
                {"ok": False, "error": "Unknown action. Use 'start', 'stop' or 'demo'."}
            ), 400

        return jsonify(
            {
                "ok": True,
                "action": action,
                "state": state["state"],
                "mode": state["mode"],
                "message": state["message"],
            }
        )

    @app.route("/health")
    def health():
        state = worker.status()
        return jsonify(
            {
                "ok": True,
                "service": "Smart Body Posture Recognition & Guiding System",
                "version": VERSION,
                "state": state["state"],
                "mode": state["mode"],
            }
        )

    return app


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)-7s | %(message)s",
    )
    config = Config.from_env()
    flask_app = create_app(config)
    worker = flask_app.extensions["worker"]
    atexit.register(worker.close)

    # The camera starts only when the user presses Start / Demo in the page.
    if config.force_demo:
        logger.info("Demo mode will be used when the stream starts (POSTURE_USE_DEMO=1).")

    logger.info(
        "Open http://%s:%s in your browser and press 'Start live guidance' (Ctrl+C to stop).",
        config.host, config.port,
    )
    try:
        flask_app.run(
            host=config.host,
            port=config.port,
            debug=False,
            threaded=True,
            use_reloader=False,
        )
    except KeyboardInterrupt:
        logger.info("Shutting down.")


if __name__ == "__main__":
    main()
