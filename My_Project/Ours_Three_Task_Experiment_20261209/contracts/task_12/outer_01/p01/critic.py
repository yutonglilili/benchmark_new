"""Independent evaluation of the pinch-frame estimator (problem p01).

Only public inputs are used: the world-frame segmented point patch that
lift2.get_object_pose returns as its fourth value, plus the public prompt label.
The reference geometry is an analytical principal-axis model of exactly those
points (centred covariance eigenvectors and 2nd-98th percentile spans). No
private object pose, OBB centre, score, seed or recorded outcome is consulted.

Necessary gates are reported in quantized units so that a legal output can sit
exactly on a declared threshold:
  axis_alignment_deg        deg, rounded to 0.1 deg
  pinch_width_error_mm      mm,  rounded to 0.1 mm
  seat_line_distance_mm     mm,  rounded to 0.1 mm
  decision_agreement        1.0 / 0.0 vs. the declared feasibility rule
Comparative quality is the continuous `score`; READY means the necessary gates
hold for a feasible visible patch (or a correct rejection of an infeasible one).
"""
import math

import numpy as np

from critic_math import effect_result, score_result

_EPS = 1e-12


def _param(api, name):
    """Every threshold comes from the declared parameters; no Python default."""
    try:
        value = api.parameters.get(name)
    except AttributeError:  # not a mapping
        value = None
    if type(value) not in (int, float) or not math.isfinite(float(value)):
        raise ValueError("critic requires the explicit parameter: " + name)
    return float(value)


def _case_inputs(case):
    inputs = getattr(case, "inputs", None)
    return inputs if isinstance(inputs, dict) else {}


def _patch(case_inputs):
    raw = (case_inputs or {}).get("points_world")
    if raw is None:
        return None
    try:
        points = np.asarray(raw, dtype=float)
    except (TypeError, ValueError):
        return None
    if points.ndim != 2 or points.shape[1] != 3 or points.shape[0] < 3:
        return None
    if not np.isfinite(points).all():
        return None
    return points


def _reference(case_inputs, api):
    """Principal-axis bar model of the visible patch, or None if unavailable."""
    points = _patch(case_inputs)
    if points is None:
        return None
    if points.shape[0] < _param(api, "min_patch_points"):
        return None
    centre = points.mean(axis=0)
    centred = points - centre
    covariance = centred.T @ centred / float(points.shape[0])
    eigenvalues, eigenvectors = np.linalg.eigh(covariance)
    if not np.isfinite(eigenvalues).all() or float(eigenvalues[2]) <= _EPS:
        # No three distinct principal directions: the geometry cannot be scored.
        return None
    order = (2, 1, 0)  # largest, secondary, smallest
    axes = np.array(eigenvectors[:, order], dtype=float, copy=True)
    for column in range(3):
        index = int(np.argmax(np.abs(axes[:, column])))
        if axes[index, column] < 0.0:
            axes[:, column] = -axes[:, column]
    projected = centred @ axes
    low = np.percentile(projected, 2.0, axis=0)
    high = np.percentile(projected, 98.0, axis=0)
    span = high - low
    bar_axis = axes[:, 0]
    length = float(span[0])
    secondary = float(span[1])
    thickness = float(span[2])
    feasible = (length >= _param(api, "min_bar_length_m")
                and _param(api, "min_cross_section_m") <= thickness <= _param(api, "max_cross_section_m")
                and secondary <= _param(api, "max_secondary_width_m"))
    return dict(centre=centre, bar_axis=bar_axis, length=length, secondary=secondary,
                thickness=thickness, axial_low=float(low[0]), axial_high=float(high[0]),
                feasible=bool(feasible))


def _direction(value):
    """Unit (3,) direction or None for non-finite / zero vectors."""
    try:
        vector = np.asarray(value, dtype=float).reshape(-1)
    except (TypeError, ValueError):
        return None
    if vector.shape != (3,) or not np.isfinite(vector).all():
        return None
    length = float(np.linalg.norm(vector))
    if not length > _EPS:
        return None
    return vector / length


def _position(value):
    try:
        vector = np.asarray(value, dtype=float).reshape(-1)
    except (TypeError, ValueError):
        return None
    if vector.shape != (3,) or not np.isfinite(vector).all():
        return None
    return vector


def _number(value):
    if type(value) not in (int, float) or not math.isfinite(float(value)):
        return None
    return float(value)


def _angle_deg(a, b):
    """Sign-free angle in degrees; an unusable direction is maximally wrong."""
    if a is None or b is None:
        return 90.0
    cosine = float(np.dot(a, b))
    return math.degrees(math.acos(min(1.0, max(-1.0, abs(cosine)))))


def _seat_distance(point, reference):
    """Distance from a world point to the visible 2-98th percentile bar segment."""
    axis = reference["bar_axis"]
    delta = point - reference["centre"]
    axial = float(np.dot(delta, axis))
    transverse = float(np.linalg.norm(delta - axial * axis))
    if axial < reference["axial_low"]:
        gap = reference["axial_low"] - axial
    elif axial > reference["axial_high"]:
        gap = axial - reference["axial_high"]
    else:
        gap = 0.0
    return math.sqrt(transverse ** 2 + gap ** 2)


def classify_case(case, api):
    inputs = _case_inputs(case)
    try:
        reference = _reference(inputs, api)
    except (ValueError, KeyError, TypeError):
        reference = None
    if reference is None:
        return {"evaluation_status": "unscorable",
                "reason": "the published inputs do not carry a usable (N,3) world "
                          "point patch with three non-degenerate principal directions"}
    if reference["feasible"]:
        return {"evaluation_status": "quality",
                "reason": "visible patch spans a bar-length axis (%.3f m) with a plausible "
                          "cross-section (%.3f m) and secondary width (%.3f m)"
                          % (reference["length"], reference["thickness"], reference["secondary"])}
    return {"evaluation_status": "expected_rejection",
            "reason": "visible patch is not a graspable bar under the declared feasibility "
                      "rule (length %.3f m, cross-section %.3f m, secondary %.3f m)"
                      % (reference["length"], reference["thickness"], reference["secondary"])}


def _measure(output, reference, api):
    tol_axis = _param(api, "axis_alignment_tolerance_deg")
    tol_width = _param(api, "pinch_width_tolerance_mm")
    tol_seat = _param(api, "seat_line_tolerance_mm")
    required = _param(api, "required_decision_agreement")
    tol_approach = _param(api, "approach_tolerance_deg")
    accepted = output.get("accepted") if isinstance(output, dict) else None
    agreement = 1.0 if (type(accepted) is bool and accepted is reference["feasible"]) else 0.0
    measurements = {"decision_agreement": agreement}
    if accepted is not True:
        # A rejection carries no geometry: only the accept/reject decision is scored, and a
        # rejection is by construction not a usable pinch frame, so READY stays False.
        score = 1.0 if agreement >= required else 0.0
        return score_result(score, False, measurements)
    seat = _position(output.get("seat_point_world"))
    width = _number(output.get("pinch_width_m"))
    quality = _number(output.get("frame_quality"))
    if seat is None or width is None or quality is None:
        return score_result(0.0, False, measurements)
    axis_deg = round(_angle_deg(_direction(output.get("bar_axis_world")), reference["bar_axis"]), 1)
    width_mm = round(abs(width - reference["thickness"]) * 1000.0, 1)
    seat_mm = round(_seat_distance(seat, reference) * 1000.0, 1)
    approach_deg = round(abs(90.0 - _angle_deg(_direction(output.get("approach_dir_world")),
                                               reference["bar_axis"])), 1)
    measurements.update(axis_alignment_deg=axis_deg, pinch_width_error_mm=width_mm,
                        seat_line_distance_mm=seat_mm, approach_bar_angle_deg=approach_deg)
    gates = (axis_deg <= tol_axis and width_mm <= tol_width and seat_mm <= tol_seat
             and agreement >= required and reference["feasible"])
    if not reference["feasible"]:
        # Accepting a patch that is not a bar is a decision error, never READY.
        return score_result(0.0, False, measurements)
    score = (_param(api, "weight_axis") * max(0.0, 1.0 - axis_deg / (2.0 * tol_axis))
             + _param(api, "weight_pinch_width") * max(0.0, 1.0 - width_mm / (2.0 * tol_width))
             + _param(api, "weight_seat") * max(0.0, 1.0 - seat_mm / (2.0 * tol_seat))
             + _param(api, "weight_approach") * max(0.0, 1.0 - approach_deg / (2.0 * tol_approach))
             + _param(api, "weight_quality") * min(1.0, max(0.0, quality)))
    return score_result(round(float(score), 6), bool(gates), measurements)


def evaluate(output, case, api):
    reference = _reference(_case_inputs(case), api)
    if reference is None:
        return score_result(0.0, False, {})
    if not isinstance(output, dict):
        return score_result(0.0, False, {})
    return _measure(output, reference, api)


def check_effect(event, api):
    if getattr(event, "goal_kind", None) != "output_quality":
        return effect_result("unknown", reason="only the declared output_quality checkpoint is evaluated")
    subjects = list(getattr(event, "subjects", []) or [])
    if not subjects:
        return effect_result("unknown", reason="no subject output was supplied")
    subject = subjects[0]
    inputs = getattr(subject, "inputs", None)
    reference = _reference(inputs if isinstance(inputs, dict) else {}, api)
    if reference is None:
        return effect_result("unknown", reason="the supplied inputs do not carry a scorable point patch")
    output = getattr(subject, "output", None)
    if not isinstance(output, dict):
        return effect_result("unknown", reason="the subject output is not an object")
    result = _measure(output, reference, api)
    status = "pass" if result["ready"] else "fail"
    return effect_result(status, result["measurements"],
                         "same independent pinch-frame gates as evaluate, applied to the "
                         "available subject output")
