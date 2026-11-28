from types import SimpleNamespace

import pytest

from posture_analyzer import StatusSmoother, analyze_landmarks


def make_landmarks():
    points = [SimpleNamespace(x=0.5, y=0.5, visibility=0.99) for _ in range(33)]
    # Symmetric, upright upper-body landmarks (normalized coordinates).
    # The analyzer relies mainly on nose/eyes, with ears as support.
    points[0] = SimpleNamespace(x=0.50, y=0.16, visibility=0.99)
    points[2] = SimpleNamespace(x=0.475, y=0.17, visibility=0.99)
    points[5] = SimpleNamespace(x=0.525, y=0.17, visibility=0.99)
    points[7] = SimpleNamespace(x=0.47, y=0.18, visibility=0.99)
    points[8] = SimpleNamespace(x=0.53, y=0.18, visibility=0.99)
    points[11] = SimpleNamespace(x=0.40, y=0.35, visibility=0.99)
    points[12] = SimpleNamespace(x=0.60, y=0.35, visibility=0.99)
    points[23] = SimpleNamespace(x=0.43, y=0.68, visibility=0.99)
    points[24] = SimpleNamespace(x=0.57, y=0.68, visibility=0.99)
    return points


def move_head(points, dx):
    for index in (0, 2, 5, 7, 8):
        points[index] = SimpleNamespace(
            x=points[index].x + dx, y=points[index].y, visibility=0.99
        )
    return points


def test_analyzer_returns_expected_fields():
    result = analyze_landmarks(make_landmarks())
    assert set(result) == {"status", "message", "score", "checked"}
    assert result["status"] == "Good posture"
    assert result["checked"] is True
    assert 0 <= result["score"] <= 100


def test_low_visibility_still_produces_guidance():
    points = make_landmarks()
    for index in (0, 2, 5, 7, 8):
        points[index].visibility = 0.1
    result = analyze_landmarks(points, include_metrics=True)
    assert result["checked"] is True
    assert result["status"] == "Good posture"
    assert result["score"] > 0
    assert "hard to see" in result["message"]
    assert set(result["metrics"]) == {"head_offset", "shoulder_tilt", "torso_lean"}


def test_missing_landmarks_requests_adjustment():
    result = analyze_landmarks(make_landmarks()[:12], include_metrics=True)
    assert result["status"] == "Adjust position"
    assert result["checked"] is False
    assert result["metrics"] == {}


def test_narrow_shoulders_request_adjustment():
    points = make_landmarks()
    points[11] = SimpleNamespace(x=0.495, y=0.35, visibility=0.99)
    points[12] = SimpleNamespace(x=0.505, y=0.35, visibility=0.99)
    result = analyze_landmarks(points, include_metrics=True)
    assert result["status"] == "Adjust position"
    assert result["checked"] is False
    assert result["metrics"] == {}


@pytest.mark.parametrize(
    "mutations,expected_fragment",
    [
        (
            {
                0: (0.65, 0.16), 2: (0.625, 0.17), 5: (0.675, 0.17),
                7: (0.62, 0.18), 8: (0.68, 0.18),
            },
            "Centre your head",
        ),
        ({11: (0.40, 0.30), 12: (0.60, 0.42)}, "Level your shoulders"),
        ({23: (0.30, 0.68), 24: (0.44, 0.68)}, "Sit tall"),
    ],
)
def test_alignment_issues_are_detected(mutations, expected_fragment):
    points = make_landmarks()
    for index, (x, y) in mutations.items():
        points[index] = SimpleNamespace(x=x, y=y, visibility=0.99)
    result = analyze_landmarks(points)
    assert result["status"] == "Posture needs attention"
    assert expected_fragment in result["message"]
    assert 0 < result["score"] < 100


def test_head_guidance_names_the_screen_side():
    right = analyze_landmarks(move_head(make_landmarks(), 0.12))
    left = analyze_landmarks(move_head(make_landmarks(), -0.12))
    assert "right" in right["message"]
    assert "left" in left["message"]


def test_shoulder_tilt_names_higher_screen_side():
    points = make_landmarks()
    points[11] = SimpleNamespace(x=0.40, y=0.30, visibility=0.99)
    points[12] = SimpleNamespace(x=0.60, y=0.42, visibility=0.99)
    result = analyze_landmarks(points)
    assert "left side sits higher" in result["message"]


def test_low_visibility_hips_are_not_guessed():
    points = make_landmarks()
    points[23] = SimpleNamespace(x=0.10, y=0.95, visibility=0.05)
    points[24] = SimpleNamespace(x=0.20, y=0.95, visibility=0.05)
    result = analyze_landmarks(points, include_metrics=True)
    assert result["checked"] is True
    assert result["status"] == "Good posture"
    assert result["metrics"]["torso_lean"] is None
    assert "Sit tall" not in result["message"]


def test_metrics_include_thresholds_and_confidence():
    result = analyze_landmarks(make_landmarks(), include_metrics=True)
    assert set(result["metrics"]) == {"head_offset", "shoulder_tilt", "torso_lean"}
    assert result["metrics"]["head_offset"] == 0.0
    assert all(isinstance(value, float) for value in result["metrics"].values())
    assert result["thresholds"] == {
        "head_offset": 0.20, "shoulder_tilt": 0.14, "torso_lean": 0.26
    }
    assert result["confidence"] == 0.99


def test_status_smoother_requires_confirmation_and_averages_score():
    smoother = StatusSmoother(score_window=3, confirm_frames=3)
    good = {"status": "Good posture", "message": "Nice", "score": 100}
    bad = {"status": "Posture needs attention", "message": "Sit tall", "score": 40}

    assert smoother.update(good)["status"] == "Good posture"
    smoother.update(bad)
    smoother.update(bad)
    assert smoother.update(bad)["status"] == "Posture needs attention"
    assert smoother.update(bad)["score"] == 40  # oldest good sample has rolled out


def test_status_smoother_keeps_checked_flag():
    smoother = StatusSmoother(confirm_frames=1)
    result = smoother.update({"status": "Good posture", "message": "Nice", "score": 100, "checked": True})
    assert result["checked"] is True
    result = smoother.update({"status": "Not detected", "message": "Move into view", "score": 0, "checked": False})
    assert result["checked"] is False
    assert result["score"] == 0


def test_status_smoother_averages_metrics_and_score():
    smoother = StatusSmoother(confirm_frames=1)
    smoother.update({
        "status": "Good posture", "message": "Nice", "score": 100, "checked": True,
        "metrics": {"head_offset": 0.0, "shoulder_tilt": 0.0, "torso_lean": 0.0},
    })
    result = smoother.update({
        "status": "Posture needs attention", "message": "Centre your head", "score": 55, "checked": True,
        "metrics": {"head_offset": 0.5, "shoulder_tilt": 0.2, "torso_lean": None},
    })
    assert result["metrics"]["head_offset"] == 0.25
    assert result["metrics"]["shoulder_tilt"] == 0.1
    assert result["score"] == 92  # score follows the averaged bars, not one bad frame


def test_status_smoother_reset_returns_to_waiting():
    smoother = StatusSmoother(confirm_frames=1)
    smoother.update({"status": "Good posture", "message": "Nice", "score": 100})
    smoother.reset()
    assert smoother.update({"status": "Not detected", "message": "Move into view", "score": 0})["status"] == "Not detected"
