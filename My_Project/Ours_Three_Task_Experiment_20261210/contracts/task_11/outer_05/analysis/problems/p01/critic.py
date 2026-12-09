"""Necessary conditions and comparative ranking for the sparse-front seat decision.

Every measurement is computed from the candidate output and the public measured
cloud of the same case; no reference model, no ground-truth pose and no task
score are used.  Thresholds are read from api.parameters, never from Python
defaults.
"""
import math

import numpy as np

from critic_math import effect_result, score_result

SUPPORT_RADIUS_M = 0.02      # declared support radius of the necessary condition
SEPARATION_SCALE_M = 0.015625  # 2**-4 m; normaliser of the retry-diversity term
SURFACE_WEIGHT = 0.7
SEPARATION_WEIGHT = 0.3
SAME_POINT_M = 1e-9


def _points(inputs):
    if not isinstance(inputs, dict):
        return None
    try:
        points = np.asarray(inputs.get("points_world"), dtype=float)
    except (TypeError, ValueError):
        return None
    if points.ndim != 2 or points.shape[1] != 3 or points.shape[0] < 1:
        return None
    if not np.isfinite(points).all():
        return None
    return points


def _quaternion(inputs):
    if not isinstance(inputs, dict):
        return None
    try:
        quaternion = np.asarray(inputs.get("obb_quaternion_wxyz"), dtype=float)
    except (TypeError, ValueError):
        return None
    if quaternion.shape != (4,) or not np.isfinite(quaternion).all():
        return None
    if float(np.linalg.norm(quaternion)) == 0.0:
        return None
    return quaternion


def _support_count(points, seat):
    distance = np.linalg.norm(points - np.asarray(seat, dtype=float), axis=1)
    return int(np.count_nonzero((distance > SAME_POINT_M) & (distance <= SUPPORT_RADIUS_M)))


def _max_support(points):
    delta = points[:, None, :] - points[None, :, :]
    distance = np.sqrt((delta * delta).sum(axis=2))
    neighbours = (distance > SAME_POINT_M) & (distance <= SUPPORT_RADIUS_M)
    return int(neighbours.sum(axis=1).max()) if points.shape[0] else 0


def classify_case(case, api):
    inputs = case.inputs
    points = _points(inputs)
    if points is None or points.shape[0] < 3:
        return {"evaluation_status": "unscorable",
                "reason": "case carries fewer than three finite measured surface points"}
    if _quaternion(inputs) is None:
        return {"evaluation_status": "unscorable",
                "reason": "case carries no usable measured OBB quaternion"}
    if _max_support(points) < api.parameters["seat_support_min_count"]:
        return {"evaluation_status": "expected_rejection",
                "reason": "no measured location reaches the declared support minimum within 0.02 m; the "
                          "necessary condition cannot be met, so the honest answer is not a seat"}
    return {"evaluation_status": "quality",
            "reason": "public measured front supports at least one admissible contact seat"}


def measure(output, inputs, parameters):
    """Return (measurements, ready, score); measurements is None when unusable."""
    points = _points(inputs)
    if points is None:
        return None, False, 0.0
    try:
        seats = np.asarray(output["seats_world"], dtype=float)
    except (KeyError, TypeError, ValueError):
        return None, False, 0.0
    if seats.ndim != 2 or seats.shape[1] != 3 or not 1 <= seats.shape[0] <= 3:
        return None, False, 0.0
    if not np.isfinite(seats).all():
        return None, False, 0.0
    top = seats[0]
    surface_distance = float(np.linalg.norm(points - top, axis=1).min())
    support = _support_count(points, top)
    best = _max_support(points)
    ratio = min(1.0, float(support) / float(best)) if best else 0.0
    if seats.shape[0] > 1:
        separation = math.inf
        for index in range(seats.shape[0]):
            for other in range(index + 1, seats.shape[0]):
                separation = min(separation, float(np.linalg.norm(seats[index] - seats[other])))
    else:
        separation = 0.0
    measurements = {
        "ranked_seat_count": float(seats.shape[0]),
        "top_seat_surface_distance_m": surface_distance,
        "top_seat_support_count": float(support),
        "top_support_ratio": ratio,
        "min_seat_separation_m": separation,
    }
    ready = (surface_distance <= parameters["seat_surface_tolerance_m"]
             and support >= parameters["seat_support_min_count"])
    score = SURFACE_WEIGHT * ratio + SEPARATION_WEIGHT * min(1.0, separation / SEPARATION_SCALE_M)
    return measurements, bool(ready), float(score)


def evaluate(output, case, api):
    measurements, ready, score = measure(output, case.inputs, api.parameters)
    if measurements is None:
        return score_result(0.0, False, {"ranked_seat_count": 0.0})
    return score_result(score, ready, measurements)


def check_effect(event, api):
    if event.goal_kind != "output_quality":
        return effect_result("unknown", reason="only the declared output_quality checkpoint is implemented")
    subjects = list(getattr(event, "subjects", []) or [])
    if not subjects:
        return effect_result("unknown", reason="no subject output at this checkpoint")
    subject = subjects[0]
    measurements, ready, _score = measure(subject.output, subject.inputs, api.parameters)
    if measurements is None:
        return effect_result("unknown", {}, "subject output or public inputs unusable at this checkpoint")
    return effect_result("pass" if ready else "fail", measurements,
                         "same necessary-condition measurement as evaluate")
