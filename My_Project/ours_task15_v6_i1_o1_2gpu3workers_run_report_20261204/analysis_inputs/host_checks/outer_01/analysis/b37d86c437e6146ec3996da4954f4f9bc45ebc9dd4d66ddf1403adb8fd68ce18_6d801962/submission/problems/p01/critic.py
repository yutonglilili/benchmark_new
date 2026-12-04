"""Offline critic for the perception plausibility/geometry problem.

The only evidence used is the recorded public get_object_pose observation that
belongs to the case (its points, and the requested prompt).  Expected geometry is
recomputed from those points with the definitions fixed in target.json, so every
judgement is deterministic and needs no live robot.  Physical execution
checkpoints are not observable here and are reported as unknown.
"""
import math

import numpy as np

from critic_math import distance3, effect_result, score_result

GEOMETRY_KEYS = ("anchor_world", "center_world", "extent_m", "inlier_fraction")


def _requested_name(context, inputs):
    for source in (context, inputs):
        if isinstance(source, dict):
            args = source.get("args")
            if isinstance(args, (list, tuple)) and args and isinstance(args[0], str) and args[0].strip():
                return args[0]
            for key in ("requested_name", "target_entity"):
                value = source.get(key)
                if isinstance(value, str) and value.strip():
                    return value
    return ""


def _finite_points(value):
    if value is None:
        return np.zeros((0, 3), dtype=float)
    try:
        array = np.asarray(value, dtype=float)
    except (TypeError, ValueError):
        return np.zeros((0, 3), dtype=float)
    if array.size == 0:
        return np.zeros((0, 3), dtype=float)
    if array.ndim != 2 or array.shape[1] != 3:
        if array.size % 3:
            return np.zeros((0, 3), dtype=float)
        array = array.reshape(-1, 3)
    return array[np.isfinite(array).all(axis=1)]


def _recorded_points(context, inputs):
    if isinstance(context, dict):
        observation = context.get("observation")
        if isinstance(observation, (list, tuple)) and len(observation) > 3:
            return _finite_points(observation[3])
    if isinstance(inputs, dict):
        return _finite_points(inputs.get("points"))
    return np.zeros((0, 3), dtype=float)


def _size_limit(name, parameters):
    lowered = (name or "").lower()
    if "cup" in lowered or "mug" in lowered:
        return float(parameters.get("cup_size_limit_m", 0.35))
    return float(parameters.get("default_size_limit_m", 0.90))


def reference_geometry(context, parameters, inputs=None):
    """Expected decision and geometry recomputed from the recorded points."""
    name = _requested_name(context, inputs)
    points = _recorded_points(context, inputs)
    count = int(points.shape[0])
    min_points = int(parameters.get("min_points", 30))
    limit = _size_limit(name, parameters)
    reference = dict(requested_name=name, point_count=count, size_limit_m=limit, usable=False,
                     center_world=None, extent_m=None, anchor_world=None, inlier_fraction=None)
    if count == 0 or count < min_points:
        return reference
    low, high = np.percentile(points, [2.5, 97.5], axis=0)
    extent = np.asarray(high - low, dtype=float)
    center = np.asarray(np.median(points, axis=0), dtype=float)
    anchor = np.array([center[0], center[1], np.percentile(points[:, 2], 97.5)], dtype=float)
    inlier_tol = float(parameters.get("inlier_tol_m", 0.01))
    inside = np.all(np.abs(points - center) <= extent / 2.0 + inlier_tol, axis=1)
    inlier = float(np.mean(inside))
    if not (np.isfinite(extent).all() and np.isfinite(center).all() and np.isfinite(anchor).all()):
        return reference
    reference.update(usable=bool(float(extent.max()) <= limit),
                     center_world=[float(x) for x in center],
                     extent_m=[float(x) for x in extent],
                     anchor_world=[float(x) for x in anchor],
                     inlier_fraction=inlier)
    return reference


def _vector(value, length):
    if isinstance(value, bool) or value is None:
        return None
    try:
        array = np.asarray(value, dtype=float).reshape(-1)
    except (TypeError, ValueError):
        return None
    if array.size != length or not np.isfinite(array).all():
        return None
    return array


def _count(value):
    if isinstance(value, bool) or not isinstance(value, (int, np.integer)):
        return None
    return int(value)


def assess(output, context, parameters, inputs=None):
    """Shared measurement path for evaluate and check_effect."""
    reference = reference_geometry(context, parameters, inputs)
    expected_count = reference["point_count"]
    out = output if isinstance(output, dict) else {}
    tolerance = float(parameters.get("tolerance_m", 0.02))

    usable = out.get("usable")
    decision_correct = 1.0 if (type(usable) is bool and usable == reference["usable"]) else 0.0

    reported_count = _count(out.get("point_count"))
    if reported_count is None:
        count_error = float(max(expected_count, 1))
        count_component = 0.0
    else:
        count_error = float(abs(reported_count - expected_count))
        scale = float(max(expected_count, 1))
        count_component = 1.0 - min(1.0, count_error / scale)
    count_ok = reported_count is not None and reported_count == expected_count

    measurements = dict(decision_correct=decision_correct,
                        expected_usable=1.0 if reference["usable"] else 0.0,
                        point_count_error=count_error)

    if reference["usable"]:
        extent = _vector(out.get("extent_m"), 3)
        anchor = _vector(out.get("anchor_world"), 3)
        center = _vector(out.get("center_world"), 3)
        if extent is None:
            extent_error = float(max(reference["extent_m"]) + 1.0)
            extent_component = 0.0
        else:
            extent_error = float(np.max(np.abs(extent - np.asarray(reference["extent_m"]))))
            extent_component = 1.0 / (1.0 + extent_error / tolerance)
        if anchor is None:
            anchor_error = float(2.0)
            anchor_component = 0.0
        else:
            anchor_error = distance3(anchor, reference["anchor_world"])
            anchor_component = 1.0 / (1.0 + anchor_error / tolerance)
        if center is None:
            center_error = float(2.0)
            center_component = 0.0
        else:
            center_error = distance3(center, reference["center_world"])
            center_component = 1.0 / (1.0 + center_error / tolerance)
        reported_inlier = out.get("inlier_fraction")
        if isinstance(reported_inlier, bool) or not isinstance(reported_inlier, (int, float, np.floating)):
            inlier_error = 1.0
            inlier_component = 0.0
        else:
            inlier_error = abs(float(reported_inlier) - float(reference["inlier_fraction"]))
            inlier_component = max(0.0, 1.0 - inlier_error / float(parameters.get("inlier_error_scale", 0.25)))
        measurements.update(extent_error_m=extent_error, anchor_error_m=anchor_error,
                            center_error_m=center_error, inlier_fraction_error=inlier_error,
                            null_geometry_fraction=0.0)
        score = (0.40 * decision_correct + 0.10 * count_component + 0.20 * extent_component
                 + 0.20 * anchor_component + 0.05 * center_component + 0.05 * inlier_component)
        ready = bool(decision_correct == 1.0 and count_ok and extent_error <= tolerance
                     and anchor_error <= tolerance and center_error <= tolerance)
    else:
        null_hits = sum(1 for key in GEOMETRY_KEYS if out.get(key) is None)
        null_fraction = null_hits / float(len(GEOMETRY_KEYS))
        measurements.update(extent_error_m=0.0, anchor_error_m=0.0, center_error_m=0.0,
                            inlier_fraction_error=0.0, null_geometry_fraction=null_fraction)
        score = 0.40 * decision_correct + 0.10 * count_component + 0.50 * null_fraction
        ready = bool(decision_correct == 1.0 and count_ok and null_hits == len(GEOMETRY_KEYS))

    measurements["reference_point_count"] = float(expected_count)
    return min(1.0, max(0.0, float(score))), ready, measurements


def classify_case(case, api):
    inputs = getattr(case, "inputs", None)
    context = getattr(case, "context", None)
    operation = None
    for source in (context, inputs):
        if isinstance(source, dict) and isinstance(source.get("operation"), str):
            operation = source["operation"]
            break
    if operation != "get_object_pose":
        return {"evaluation_status": "unscorable",
                "reason": "no recorded get_object_pose observation in this context"}
    if not isinstance(context, dict) or "observation" not in context:
        return {"evaluation_status": "unscorable",
                "reason": "recorded observation is absent from the public context"}
    observation = context.get("observation")
    if not isinstance(observation, (list, tuple)) or len(observation) < 4:
        return {"evaluation_status": "unscorable",
                "reason": "recorded observation is not a get_object_pose result tuple"}
    return {"evaluation_status": "quality",
            "reason": "recorded get_object_pose observation with a decidable point set"}


def evaluate(output, case, api):
    context = getattr(case, "context", None)
    inputs = getattr(case, "inputs", None)
    score, ready, measurements = assess(output, context, api.parameters, inputs)
    return score_result(score, ready, measurements)


def check_effect(event, api):
    if getattr(event, "goal_kind", None) != "output_quality":
        return effect_result("unknown", {}, "physical execution checkpoint is not observable offline")
    checkpoint = getattr(event, "checkpoint", None)
    if checkpoint is None or not getattr(checkpoint, "reached", False) or \
            getattr(checkpoint, "event", None) != "subject_output_available":
        return effect_result("unknown", {}, "checkpoint not reached in this execution")
    subjects = getattr(event, "subjects", None) or []
    subject = next((s for s in subjects if getattr(s, "subject_role", None) == "output"), None)
    if subject is None:
        return effect_result("unknown", {}, "no output subject at this checkpoint")
    context = getattr(event, "public_context", None)
    if not isinstance(context, dict) or "observation" not in context:
        return effect_result("unknown", {}, "no recorded public observation for this checkpoint")
    score, ready, measurements = assess(getattr(subject, "output", None), context, api.parameters)
    measurements = dict(measurements, score=float(score))
    return effect_result("pass" if ready else "fail", measurements,
                         "output satisfies the fixed plausibility/geometry acceptance" if ready
                         else "output does not satisfy the fixed plausibility/geometry acceptance")
