"""Critic for the parallel-jaw pinch declaration problem.

Every declared quantity is recomputed from the recorded cloud and the declared
pads, so a quality case is always scorable from its own public input and needs
no extra reference, model or capture.
"""
import math

import numpy as np

try:
    from critic_math import finite_array, score_result, effect_result
except ImportError:  # package-relative import inside a delivered bundle
    from .critic_math import finite_array, score_result, effect_result

MIN_POINTS = 8


def _field(case, name):
    """The Host passes a case object; local fixtures may pass a mapping."""
    if isinstance(case, dict):
        return case.get(name)
    return getattr(case, name, None)


def _parameters(api):
    values = api.parameters if hasattr(api, "parameters") else api["parameters"]
    return {key: float(value) for key, value in dict(values).items()}


def _unit(vector):
    array = finite_array(vector, (3,))
    length = float(np.linalg.norm(array))
    if not math.isfinite(length) or length <= 0.0:
        return None
    return array / length


def classify_case(case, api):
    inputs = _field(case, "inputs")
    if not isinstance(inputs, dict):
        return {"evaluation_status": "unscorable", "reason": "case has no decoded input mapping"}
    try:
        points = np.asarray(inputs.get("points_world_m"), dtype=float)
    except (TypeError, ValueError):
        return {"evaluation_status": "unscorable", "reason": "recorded cloud is not a numeric array"}
    if points.ndim != 2 or points.shape[1] != 3:
        return {"evaluation_status": "unscorable", "reason": "recorded cloud is not (N, 3)"}
    if points.shape[0] < MIN_POINTS:
        return {"evaluation_status": "unscorable", "reason": "recorded cloud is below the declared minimum point count"}
    if not np.isfinite(points).all():
        return {"evaluation_status": "unscorable", "reason": "recorded cloud contains a non-finite coordinate"}
    return {"evaluation_status": "quality",
            "reason": "one recorded segmented world cloud with N=%d points; the declared pinch is judged from "
                      "declared geometry only" % points.shape[0]}


def _measurements(output, points, inputs, parameters):
    pads = finite_array(output["pad_points_world_m"], (2, 3))
    tcp = finite_array(output["tcp_world_m"], (3,))
    width = float(output["pinch_width_m"])
    reported = finite_array(output["pad_material_offset_m"], (2,))
    if not math.isfinite(width):
        raise ValueError("declared pinch width is not finite")
    min_width = float(inputs["min_pinch_width_m"])
    max_width = float(inputs["max_pinch_width_m"])
    offsets = [float(np.min(np.linalg.norm(points - pad, axis=1))) for pad in pads]
    midpoint = 0.5 * (pads[0] + pads[1])
    closing, approach = _unit(output["closing_axis_world"]), _unit(output["approach_axis_world"])
    orthogonality = 0.0
    if closing is not None and approach is not None:
        orthogonality = abs(float(np.dot(closing, approach)))
    else:
        orthogonality = 1.0
    separation = float(np.linalg.norm(pads[1] - pads[0]))
    return {
        "pads_on_recorded_surface_count": int(sum(1 for value in offsets if value <= parameters["pad_snap_tolerance_m"])),
        "max_pad_material_offset_m": max(offsets[0], offsets[1]),
        "tcp_midpoint_error_m": float(np.linalg.norm(tcp - midpoint)),
        "pinch_width_lower_margin_m": width - min_width,
        "pinch_width_upper_margin_m": max_width - width,
        "pinch_width_consistency_m": abs(width - separation),
        "closing_approach_orthogonality": orthogonality,
        "reported_offset_error_m": max(abs(float(reported[0]) - offsets[0]), abs(float(reported[1]) - offsets[1])),
    }


def _ready(measurements, parameters):
    return bool(measurements["pads_on_recorded_surface_count"] >= 2
                and measurements["tcp_midpoint_error_m"] <= parameters["tcp_midpoint_error_threshold_m"]
                and measurements["pinch_width_lower_margin_m"] >= 0.0
                and measurements["pinch_width_upper_margin_m"] >= 0.0
                and measurements["closing_approach_orthogonality"]
                <= parameters["closing_approach_orthogonality_threshold"])


def _score(measurements, parameters, inputs):
    min_width = float(inputs["min_pinch_width_m"])
    max_width = float(inputs["max_pinch_width_m"])
    penalties = [
        1.0 if measurements["pads_on_recorded_surface_count"] < 2 else 0.0,
        parameters["weight_material"] * measurements["max_pad_material_offset_m"]
        / parameters["max_pad_material_offset_threshold_m"],
        parameters["weight_tcp"] * measurements["tcp_midpoint_error_m"]
        / parameters["tcp_midpoint_error_threshold_m"],
        parameters["weight_lower"] * max(0.0, -measurements["pinch_width_lower_margin_m"]) / min_width,
        parameters["weight_upper"] * max(0.0, -measurements["pinch_width_upper_margin_m"]) / max_width,
        parameters["weight_consistency"] * measurements["pinch_width_consistency_m"]
        / parameters["pinch_width_consistency_scale_m"],
        parameters["weight_orthogonality"] * measurements["closing_approach_orthogonality"]
        / parameters["orthogonality_scale"],
        parameters["weight_reported"] * measurements["reported_offset_error_m"]
        / parameters["reported_offset_scale_m"],
    ]
    return max(0.0, 1.0 - float(sum(penalties)))


def evaluate(output, case, api):
    inputs = _field(case, "inputs")
    if not isinstance(inputs, dict):
        raise ValueError("case has no decoded inputs")
    points = finite_array(inputs["points_world_m"])
    if points.ndim != 2 or points.shape[1] != 3:
        raise ValueError("recorded cloud is not (N, 3)")
    if not isinstance(output, dict):
        raise ValueError("output must be an object")
    parameters = _parameters(api)
    if output.get("pinch_declared") is not True:
        # Declared rejection branch: no pinch, so no gate evidence and no score.
        return score_result(0.0, False, {})
    try:
        measurements = _measurements(output, points, inputs, parameters)
    except (KeyError, TypeError, ValueError):
        # A self-inconsistent normal-branch output keeps no gate evidence.
        return score_result(0.0, False, {})
    return score_result(_score(measurements, parameters, inputs),
                        _ready(measurements, parameters), measurements)


def check_effect(event, api):
    """Output-quality checker: the reported pinch satisfies the same gates."""
    checkpoint = getattr(event, "checkpoint", None)
    if checkpoint is not None and getattr(checkpoint, "reached", False) is not True:
        return effect_result("unknown", {}, "declared checkpoint was not reached")
    subjects = getattr(event, "subjects", None) or []
    if not subjects:
        return effect_result("unknown", {}, "no subject output to inspect")
    subject = subjects[0]
    inputs = getattr(subject, "inputs", None)
    output = getattr(subject, "output", None)
    if not isinstance(inputs, dict) or not isinstance(output, dict):
        return effect_result("unknown", {}, "subject has no decoded inputs/output")
    result = evaluate(output, {"inputs": inputs, "context": {}}, api)
    measurements = result["measurements"]
    if result["ready"] is True:
        return effect_result("pass", measurements, "declared pinch satisfies every declared gate")
    return effect_result("fail", measurements, "declared pinch violates a declared gate or declares none")
