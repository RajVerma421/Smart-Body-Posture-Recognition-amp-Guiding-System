"""Rule-based posture analysis from normalized pose landmarks.

This module is intentionally independent of OpenCV, Flask and MediaPipe so the
logic can be unit-tested with simple landmark objects.  It is an educational
guidance aid, not a medical diagnostic tool.

Accuracy notes for the laptop-camera use case:

* The head centre is estimated from the nose, eyes and ears, weighted by
  landmark visibility.  Hair or glasses can hide the ears, so they no longer
  decide the result on their own.
* Shoulder width uses the true point-to-point distance, which stays correct
  when one shoulder is higher or the person is slightly rotated.
* The hip/back check is only used when the hips are visible and plausible.  A
  laptop camera often crops the hips, so guessing from them caused false
  "sit upright" warnings; in that case the bar shows "—" instead.
* Readings are smoothed over several frames before they reach the dashboard.
"""
from __future__ import annotations

import math
from collections import deque
from typing import Any, Iterable

# MediaPipe Pose landmark indices used by the rules.
NOSE = 0
LEFT_EYE, RIGHT_EYE = 2, 5
LEFT_EAR, RIGHT_EAR = 7, 8
LEFT_SHOULDER, RIGHT_SHOULDER = 11, 12
LEFT_HIP, RIGHT_HIP = 23, 24
REQUIRED_LANDMARKS = (NOSE, LEFT_SHOULDER, RIGHT_SHOULDER)

# Visibility is advisory: MediaPipe can report low values even for clearly
# visible points. It lowers confidence and adds a hint, but it never blocks a
# usable alignment check.
MIN_VISIBILITY = 0.35
LOW_VISIBILITY = 0.25
MIN_SHOULDER_WIDTH = 0.03

# Ratios are relative to shoulder width, so the rules work at any distance.
THRESHOLDS = {"head_offset": 0.20, "shoulder_tilt": 0.14, "torso_lean": 0.26}
PENALTY_SPANS = {"head_offset": 0.28, "shoulder_tilt": 0.22, "torso_lean": 0.34}
PENALTY_MAX = {"head_offset": 45, "shoulder_tilt": 25, "torso_lean": 25}
ANALYSIS_STATUSES = {"Good posture", "Posture needs attention"}

ADJUST_RESULT = {
    "status": "Adjust position",
    "message": "Keep your head and shoulders visible to the laptop camera.",
    "score": 0,
    "checked": False,
}


def _get(points: list[Any], index: int) -> Any | None:
    return points[index] if 0 <= index < len(points) else None


def _visibility(point: Any) -> float:
    try:
        value = float(getattr(point, "visibility", 1.0))
    except (TypeError, ValueError):
        return 1.0
    if not math.isfinite(value):
        return 1.0
    return max(0.0, min(1.0, value))


def _xy(point: Any) -> tuple[float, float]:
    return float(point.x), float(point.y)


def _mid(a: tuple[float, float], b: tuple[float, float]) -> tuple[float, float]:
    return ((a[0] + b[0]) / 2.0, (a[1] + b[1]) / 2.0)


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _angle(a: tuple[float, float], b: tuple[float, float], c: tuple[float, float]) -> float:
    """Return angle ABC in degrees (kept as a utility for extensions)."""
    ba = (a[0] - b[0], a[1] - b[1])
    bc = (c[0] - b[0], c[1] - b[1])
    denom = math.hypot(*ba) * math.hypot(*bc)
    if denom == 0:
        return 0.0
    cosine = max(-1.0, min(1.0, (ba[0] * bc[0] + ba[1] * bc[1]) / denom))
    return math.degrees(math.acos(cosine))


def _penalty(value: float, name: str) -> float:
    """Gentle penalty that grows only after a threshold is exceeded."""
    threshold = THRESHOLDS[name]
    span = PENALTY_SPANS[name]
    maximum = PENALTY_MAX[name]
    excess = max(0.0, value - threshold)
    return min(maximum, (excess / span) * maximum)


def score_from_metrics(metrics: dict[str, Any]) -> int:
    """Convert alignment ratios into a 0–100 guidance score."""
    penalty = 0.0
    for name, value in metrics.items():
        if name in THRESHOLDS and _is_number(value) and math.isfinite(float(value)):
            penalty += _penalty(float(value), name)
    return max(0, min(100, round(100.0 - penalty)))


def _head_center(points: list[Any]) -> tuple[tuple[float, float] | None, float]:
    """Weight nose, eye and ear positions into one stable head centre.

    Returns ``((x, y), confidence)``.  Weights are multiplied by visibility so
    a hidden ear cannot pull the centre away from a clearly visible nose.
    """
    candidates: list[tuple[tuple[float, float], float]] = []
    confidences: list[float] = []

    nose = _get(points, NOSE)
    if nose is not None:
        confidence = _visibility(nose)
        candidates.append((_xy(nose), 1.2 * max(confidence, 0.05)))
        confidences.append(confidence)

    for first, second, weight in (
        (LEFT_EYE, RIGHT_EYE, 1.0),
        (LEFT_EAR, RIGHT_EAR, 0.7),
    ):
        left, right = _get(points, first), _get(points, second)
        if left is None or right is None:
            continue
        visibility = min(_visibility(left), _visibility(right))
        candidates.append((_mid(_xy(left), _xy(right)), weight * max(visibility, 0.05)))
        confidences.extend((_visibility(left), _visibility(right)))

    if not candidates:
        return None, 0.0

    total = sum(weight for _, weight in candidates)
    x = sum(point[0] * weight for point, weight in candidates) / total
    y = sum(point[1] * weight for point, weight in candidates) / total
    return (x, y), max(confidences)


def _visible_hip_mid(
    points: list[Any], shoulder_mid: tuple[float, float], shoulder_width: float
) -> tuple[tuple[float, float], float] | None:
    """Return a trustworthy hip midpoint, or None when hips are out of view."""
    left, right = _get(points, LEFT_HIP), _get(points, RIGHT_HIP)
    if left is None or right is None:
        return None
    visibility = min(_visibility(left), _visibility(right))
    if visibility < LOW_VISIBILITY:
        return None

    left_xy, right_xy = _xy(left), _xy(right)
    hip_width = math.hypot(right_xy[0] - left_xy[0], right_xy[1] - left_xy[1])
    hip_mid = _mid(left_xy, right_xy)
    plausible_width = 0.4 * shoulder_width <= hip_width <= 2.5 * shoulder_width
    below_shoulders = hip_mid[1] > shoulder_mid[1]
    if not plausible_width or not below_shoulders:
        return None
    return hip_mid, visibility


def _higher_screen_side(
    left: tuple[float, float], right: tuple[float, float]
) -> str:
    """Name the side of the *screen* whose shoulder is higher."""
    left_is_screen_left = left[0] <= right[0]
    if left[1] < right[1]:
        return "left" if left_is_screen_left else "right"
    return "right" if left_is_screen_left else "left"


def _adjust_result(include_metrics: bool) -> dict[str, Any]:
    result = dict(ADJUST_RESULT)
    if include_metrics:
        result.update(metrics={}, thresholds=dict(THRESHOLDS), confidence=0.0)
    return result


def analyze_landmarks(
    landmarks: Iterable[Any],
    frame_width: int = 1,
    frame_height: int = 1,
    include_metrics: bool = False,
) -> dict[str, Any]:
    """Classify upper-body alignment from normalized MediaPipe landmarks.

    Returns a dictionary with ``status``, ``message``, ``score`` and a
    ``checked`` flag (true when a real alignment check was possible).  When
    ``include_metrics`` is true the raw ratios, comfort thresholds and a
    confidence value are included as well, which the dashboard uses for its
    detail bars.
    """
    points = list(landmarks)
    if len(points) <= max(REQUIRED_LANDMARKS):
        return _adjust_result(include_metrics)

    left_shoulder_point = _get(points, LEFT_SHOULDER)
    right_shoulder_point = _get(points, RIGHT_SHOULDER)
    if left_shoulder_point is None or right_shoulder_point is None:
        return _adjust_result(include_metrics)

    head_center, head_confidence = _head_center(points)
    if head_center is None:
        return _adjust_result(include_metrics)

    left_shoulder, right_shoulder = _xy(left_shoulder_point), _xy(right_shoulder_point)
    shoulder_mid = _mid(left_shoulder, right_shoulder)
    # True point distance stays correct when one shoulder is higher.
    shoulder_width = math.hypot(
        right_shoulder[0] - left_shoulder[0], right_shoulder[1] - left_shoulder[1]
    )
    if shoulder_width < MIN_SHOULDER_WIDTH:
        return _adjust_result(include_metrics)

    shoulder_confidence = min(
        _visibility(left_shoulder_point), _visibility(right_shoulder_point)
    )

    metrics: dict[str, Any] = {
        "head_offset": abs(head_center[0] - shoulder_mid[0]) / shoulder_width,
        "shoulder_tilt": abs(left_shoulder[1] - right_shoulder[1]) / shoulder_width,
        "torso_lean": None,
    }

    hip = _visible_hip_mid(points, shoulder_mid, shoulder_width)
    if hip is not None:
        hip_mid, hip_confidence = hip
        metrics["torso_lean"] = abs(shoulder_mid[0] - hip_mid[0]) / shoulder_width
        confidence = min(head_confidence, shoulder_confidence, hip_confidence)
    else:
        confidence = min(head_confidence, shoulder_confidence)

    issues: list[str] = []
    head_dx = head_center[0] - shoulder_mid[0]
    if metrics["head_offset"] > THRESHOLDS["head_offset"]:
        side = "right" if head_dx > 0 else "left"
        issues.append(f"Centre your head — it appears to the {side} of your shoulders.")
    if metrics["shoulder_tilt"] > THRESHOLDS["shoulder_tilt"]:
        higher = _higher_screen_side(left_shoulder, right_shoulder)
        issues.append(f"Level your shoulders — the {higher} side sits higher.")
    if metrics["torso_lean"] is not None and metrics["torso_lean"] > THRESHOLDS["torso_lean"]:
        issues.append("Sit tall and bring your upper body back over your hips.")

    score = score_from_metrics(metrics)
    if issues:
        result: dict[str, Any] = {
            "status": "Posture needs attention",
            "message": " • ".join(issues),
            "score": score,
        }
    else:
        result = {
            "status": "Good posture",
            "message": "Nice! Keep your shoulders relaxed and take regular movement breaks.",
            "score": score,
        }

    if include_metrics:
        result["metrics"] = {
            name: round(value, 3) if _is_number(value) else None
            for name, value in metrics.items()
        }
        result["thresholds"] = dict(THRESHOLDS)
        result["confidence"] = round(confidence, 2)
    if confidence < MIN_VISIBILITY:
        result["message"] += " Some points are hard to see — move into better light."
    result["checked"] = True
    return result


class StatusSmoother:
    """Average metrics and require confirmation before changing status.

    Pose estimates naturally jitter by a few pixels.  The dashboard uses
    multi-frame averages for both the score and the three detail bars, and a
    short confirmation window before it changes the displayed status.
    """

    def __init__(
        self,
        score_window: int = 8,
        confirm_frames: int = 3,
        metric_window: int = 6,
    ) -> None:
        self._scores: deque[int] = deque(maxlen=max(1, score_window))
        self._metric_window = max(1, metric_window)
        self._metrics: dict[str, deque[float]] = {}
        self._confirm_frames = max(1, confirm_frames)
        self._status = "Waiting"
        self._message = "Start the camera to begin posture guidance."
        self._candidate = ""
        self._candidate_count = 0
        self._seen = False

    def _averaged_metrics(self) -> dict[str, float]:
        return {
            name: round(sum(values) / len(values), 3)
            for name, values in self._metrics.items()
            if values
        }

    def update(self, result: dict[str, Any]) -> dict[str, Any]:
        status = str(result.get("status", "Waiting"))
        raw_score = result.get("score", 0)
        try:
            score = int(raw_score)
        except (TypeError, ValueError):
            score = 0

        # ``checked`` defaults to True so simple legacy result dictionaries
        # (used in tests/extensions) keep working.
        checked = bool(result.get("checked", True))
        usable = checked and status in ANALYSIS_STATUSES

        if not usable:
            # Never let an old score or old bars linger after the person is
            # lost or the camera stops.
            self._scores.clear()
            self._metrics.clear()
            average_score = score
        else:
            self._scores.append(score)
            raw_metrics = result.get("metrics")
            if isinstance(raw_metrics, dict):
                for name, value in raw_metrics.items():
                    if _is_number(value) and math.isfinite(float(value)):
                        self._metrics.setdefault(
                            name, deque(maxlen=self._metric_window)
                        ).append(float(value))
            averaged = self._averaged_metrics()
            average_score = score_from_metrics(averaged) if averaged else round(
                sum(self._scores) / len(self._scores)
            )

        if not self._seen:
            # Adopt the first reading immediately; only later changes need
            # confirmation. This avoids a "Waiting" label at stream start.
            self._seen = True
            self._status = status
            self._candidate, self._candidate_count = "", 0
        elif status == self._status:
            self._candidate, self._candidate_count = "", 0
        elif status == self._candidate:
            self._candidate_count += 1
            if self._candidate_count >= self._confirm_frames:
                self._status = status
                self._candidate, self._candidate_count = "", 0
        else:
            self._candidate, self._candidate_count = status, 1

        smoothed = dict(result)
        smoothed["status"] = self._status
        smoothed["message"] = (
            str(result.get("message", "")) if self._status == status else self._message
        )
        smoothed["score"] = average_score
        if usable:
            averaged = self._averaged_metrics()
            if averaged:
                smoothed["metrics"] = averaged
        self._message = smoothed["message"]
        return smoothed

    def reset(self) -> None:
        self._scores.clear()
        self._metrics.clear()
        self._status = "Waiting"
        self._message = "Start the camera to begin posture guidance."
        self._candidate, self._candidate_count = "", 0
        self._seen = False
