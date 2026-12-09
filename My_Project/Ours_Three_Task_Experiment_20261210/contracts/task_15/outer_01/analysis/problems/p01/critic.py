"""Evaluation of one decided Lift2 parallel-jaw grasp from public observations.

Everything is computed from the frozen public case inputs (the recorded
get_object_pose surface cloud, its visible OBB centre/orientation and the
requested pregrasp standoff) and from the candidate's declared output.  No
private reference, no truth pose and no seed result is used, so the declared
necessary conditions are checkable offline for every prepared case.

Frame/units follow the target contract: world frame, metres, XYZW quaternions
and Lift2 TCP semantics ("+X" approach, "+Y" closing, gripper-centre origin).
A no_geometry rejection is a legal decision, but it leaves every geometric
measurement unknown and therefore can never be READY.
"""
import math

import numpy as np

try:  # published helpers
    from critic_math import axial_transverse, effect_result, finite_array, score_result
except ImportError:  # pragma: no cover - package-relative resolution
    from inputs.critic_math import axial_transverse, effect_result, finite_array, score_result

GATE_METRICS = (
    "grasp_surface_gap_m",
    "grasp_below_observed_top_m",
    "approach_upward_component",
    "pregrasp_standoff_margin_m",
    "pregrasp_axis_transverse_m",
)
ALL_METRICS = GATE_METRICS + (
    "approach_tilt_from_vertical_rad",
    "grasp_centering_error_m",
    "closing_axis_unit_error",
    "axes_orthogonality_error",
    "reported_standoff_error_m",
    "pregrasp_axial_standoff_m",
)
MIN_POINTS = 1


def _field(obj, name, default=None):
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _parameters(api):
    parameters = _field(api, "parameters", None) or {}
    if not isinstance(parameters, dict):
        raise ValueError("critic parameters must be an object")
    return parameters


def _parameter(parameters, name):
    if name not in parameters:
        raise ValueError("missing declared critic parameter: " + name)
    value = parameters[name]
    if type(value) not in (int, float) or not math.isfinite(float(value)):
        raise ValueError("critic parameter is not a finite number: " + name)
    return float(value)


def _plain(value):
    """Decode the published public-value codec into plain Python/NumPy values.

    Prepared cases usually arrive as real arrays, but the same public codec
    ({"__ours_array__": True, ...}) may carry them through JSON fixtures, so
    every numeric field is normalised here before it reaches critic_math.
    """
    if isinstance(value, dict):
        if value.get("__ours_array__") is True:
            return np.asarray(_plain(value.get("items")), dtype=float)
        if "__ours_tuple__" in value:
            return tuple(_plain(item) for item in value["__ours_tuple__"])
        if "__ours_complex__" in value:
            real, imag = value["__ours_complex__"]
            return complex(_plain(real), _plain(imag))
        return value
    if isinstance(value, list):
        return [_plain(item) for item in value]
    return value


def _points(inputs):
    """Finite (N, 3) observed surface cloud of the case."""
    if "object_points" not in inputs:
        raise ValueError("case inputs carry no observed surface cloud")
    points = finite_array(_plain(inputs["object_points"]))
    if points.ndim != 2 or points.shape[1] != 3 or points.shape[0] < MIN_POINTS:
        raise ValueError("observed surface cloud must be a finite (N, 3) array")
    return points


def _standoff_request(inputs):
    if "pregrasp_standoff_m" not in inputs:
        raise ValueError("case inputs carry no requested pregrasp standoff")
    return finite_array([_plain(inputs["pregrasp_standoff_m"])], (1,))[0]


def _branch(output):
    """Select the declared output branch; reject anything else as an error."""
    if not isinstance(output, dict):
        raise ValueError("decided grasp output must be an object")
    if "status" in output:
        if output.get("status") != "no_geometry":
            raise ValueError("unknown output status: " + repr(output.get("status")))
        reason = output.get("reason")
        if not isinstance(reason, str) or not reason.strip():
            raise ValueError("no_geometry rejection requires a nonempty reason")
        return "rejection"
    return "normal"


def classify_case(case, api):
    """Usability of the fixed public decision point, never of a candidate output."""
    inputs = _field(case, "inputs")
    if not isinstance(inputs, dict):
        return dict(evaluation_status="unscorable", reason="case carries no decoded public inputs")
    try:
        points = _points(inputs)
        _standoff_request(inputs)
    except (ValueError, TypeError, KeyError) as exc:
        return dict(evaluation_status="unscorable",
                    reason="fixed decision point is unusable: " + str(exc))
    if not np.isfinite(points).all():
        return dict(evaluation_status="unscorable",
                    reason="observed surface cloud contains non-finite values")
    return dict(evaluation_status="quality",
                reason="recorded public observation supplies %d finite surface points and a "
                       "requested pregrasp standoff, so one grasp decision is required" % points.shape[0])


def _measure(inputs, output, parameters):
    """All declared measurements; None where the public evidence cannot supply them."""
    measurements = {name: None for name in ALL_METRICS}
    if _branch(output) == "rejection":
        return measurements
    points = _points(inputs)
    requested = _standoff_request(inputs)
    grasp = finite_array(_plain(output["grasp_position"]), (3,))
    pregrasp = finite_array(_plain(output["pregrasp_position"]), (3,))
    axis = finite_array(_plain(output["approach_axis"]), (3,))
    closing = finite_array(_plain(output["closing_axis"]), (3,))
    reported = finite_array([_plain(output["pregrasp_standoff_m"])], (1,))[0]
    axis_norm = float(np.linalg.norm(axis))
    closing_norm = float(np.linalg.norm(closing))
    if axis_norm == 0 or closing_norm == 0:
        raise ValueError("declared TCP axes must be nonzero directions")
    unit_axis, unit_closing = axis / axis_norm, closing / closing_norm
    delta = pregrasp - grasp
    realised = float(np.linalg.norm(delta))
    axial, transverse = axial_transverse(pregrasp, grasp, unit_axis)
    low = _parameter(parameters, "standoff_min_m")
    high = _parameter(parameters, "standoff_max_m")
    measurements["grasp_surface_gap_m"] = float(np.min(np.linalg.norm(points - grasp, axis=1)))
    measurements["grasp_below_observed_top_m"] = float(grasp[2] - np.max(points[:, 2]))
    measurements["approach_upward_component"] = float(axis[2] / axis_norm)
    measurements["pregrasp_standoff_margin_m"] = float(min(realised - low, high - realised))
    measurements["pregrasp_axis_transverse_m"] = float(transverse)
    cos_tilt = float(np.clip(-unit_axis[2], -1.0, 1.0))
    measurements["approach_tilt_from_vertical_rad"] = float(math.acos(cos_tilt))
    centroid = np.mean(points, axis=0)
    measurements["grasp_centering_error_m"] = float(np.linalg.norm(grasp - centroid))
    measurements["closing_axis_unit_error"] = float(abs(closing_norm - 1.0))
    measurements["axes_orthogonality_error"] = float(abs(float(np.dot(unit_axis, unit_closing))))
    measurements["reported_standoff_error_m"] = float(abs(reported - realised))
    measurements["pregrasp_axial_standoff_m"] = float(axial)
    if not all(math.isfinite(v) for v in measurements.values() if v is not None):
        raise ValueError("non-finite measurement")
    return measurements


def _gate_table(parameters):
    return (
        ("grasp_surface_gap_m", "le", _parameter(parameters, "surface_gap_tolerance_m")),
        ("grasp_below_observed_top_m", "le", _parameter(parameters, "grasp_top_tolerance_m")),
        ("approach_upward_component", "le", _parameter(parameters, "approach_upward_tolerance")),
        ("pregrasp_standoff_margin_m", "ge", _parameter(parameters, "standoff_margin_tolerance_m")),
        ("pregrasp_axis_transverse_m", "le", _parameter(parameters, "pregrasp_axis_tolerance_m")),
    )


def _satisfied(value, operator, threshold):
    return {"le": value <= threshold, "ge": value >= threshold, "eq": value == threshold}[operator]


def _gate_results(measurements, parameters):
    results = {}
    for name, operator, threshold in _gate_table(parameters):
        value = measurements.get(name)
        results[name] = None if value is None else bool(_satisfied(value, operator, threshold))
    return results


def _credit(value, full_credit):
    """Monotone [0, 1] credit for a nonnegative error with an explicit full-credit scale."""
    if value is None:
        return 0.0
    if full_credit <= 0:
        raise ValueError("non-positive full-credit scale")
    return float(np.clip(1.0 - max(float(value), 0.0) / full_credit, 0.0, 1.0))


def _score(measurements, parameters):
    credits = (
        _credit(measurements["grasp_surface_gap_m"], _parameter(parameters, "gap_full_credit_m")),
        _credit(measurements["grasp_below_observed_top_m"], _parameter(parameters, "top_full_credit_m")),
        _credit(measurements["approach_upward_component"], _parameter(parameters, "approach_full_credit")),
        _credit(-measurements["pregrasp_standoff_margin_m"]
                if measurements["pregrasp_standoff_margin_m"] is not None else None,
                _parameter(parameters, "standoff_margin_full_credit_m")),
        _credit(measurements["pregrasp_axis_transverse_m"], _parameter(parameters, "pregrasp_axis_full_credit_m")),
    )
    gate_score = _parameter(parameters, "gate_scale") * sum(credits) / len(credits)
    tilt_full = _parameter(parameters, "tilt_full_credit_rad")
    tilt = measurements["approach_tilt_from_vertical_rad"]
    excess_tilt = None if tilt is None else max(float(tilt), 0.0)
    centering = measurements["grasp_centering_error_m"]
    ranking = (0.5 * _credit(excess_tilt, tilt_full)
               + 0.5 * _credit(centering, _parameter(parameters, "centering_full_credit_m")))
    score = gate_score + _parameter(parameters, "ranking_scale") * ranking
    if not math.isfinite(score):
        raise ValueError("non-finite score")
    return float(max(score, 0.0))


def evaluate(output, case, api):
    """Formal quality evaluation of one decided grasp for one fixed public case."""
    parameters = _parameters(api)
    inputs = _field(case, "inputs")
    if not isinstance(inputs, dict):
        raise ValueError("case carries no decoded public inputs")
    measurements = _measure(inputs, output, parameters)
    gates = _gate_results(measurements, parameters)
    ready = all(gates[name] is True for name in GATE_METRICS)
    score = _score(measurements, parameters)
    return score_result(score, ready, measurements)


def check_effect(event, api):
    """Output-quality effect: the subject output must satisfy the same necessary gates."""
    parameters = _parameters(api)
    subjects = _field(event, "subjects", None)
    if not isinstance(subjects, (list, tuple)) or not subjects:
        return effect_result("unknown", {}, "no subject output is visible at this checkpoint")
    subject = subjects[0]
    output = _field(subject, "output", None)
    inputs = _field(subject, "inputs", None)
    if output is None:
        return effect_result("unknown", {}, "subject has no decided grasp output")
    if not isinstance(inputs, dict):
        return effect_result("unknown", {}, "subject carries no decoded public inputs")
    measurements = _measure(inputs, output, parameters)
    gates = _gate_results(measurements, parameters)
    absent = [name for name in GATE_METRICS if gates[name] is None]
    if absent:
        return effect_result("unknown", measurements,
                             "no geometric evidence for: " + ", ".join(absent))
    failed = [name for name in GATE_METRICS if gates[name] is False]
    if failed:
        return effect_result("fail", measurements,
                             "declared grasp violates necessary condition(s): " + ", ".join(failed))
    return effect_result("pass", measurements,
                         "decided grasp satisfies every declared necessary condition on the observed surface")
