"""p01 critic: geometric quality of one reported top-down grasp pose.

The candidate answers with a world-frame grasp point and approach direction.
Quality is judged against two independent kinds of evidence:

* the trusted recorded world origin of the cup (private reference ``cup_origin``,
  profile entity_origin, metres/world) - fixes the lateral axis of the object;
* the observed rim height taken from the public input cloud itself, which is the
  same cloud the candidate saw, so the vertical criterion cannot be gamed by a
  different interpretation of "top".

Score is a monotone function of those measurements; READY is a strict boolean
over three declared gates. No private reference value is ever copied into a
measurement, and no free-form reason text is parsed.
"""
import math

import numpy as np

from critic_math import effect_result, score_result


def _field(obj, name, default=None):
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _array(value, shape=None):
    """Read a canonical public array (``__ours_array__`` form) or ndarray/list."""
    raw = value
    if isinstance(raw, dict):
        if raw.get("__ours_array__") is True or ("shape" in raw and "items" in raw):
            raw = raw.get("items")
    if raw is None:
        raise ValueError("missing array value")
    array = np.asarray(raw, dtype=float)
    if array.dtype.kind not in "biuf":
        raise ValueError("non-numeric array")
    if shape is not None and array.shape != tuple(shape):
        raise ValueError("array shape %r is not %r" % (array.shape, tuple(shape)))
    if not np.isfinite(array).all():
        raise ValueError("nonfinite array value")
    return np.array(array, dtype=float, copy=True)


def _cloud(case):
    inputs = _field(case, "inputs")
    cloud = _array(_field(inputs, "cup_cloud_world"))
    if cloud.ndim != 2 or cloud.shape[1] != 3 or cloud.shape[0] < 1:
        raise ValueError("cloud is not an [N,3] point set")
    return cloud


def measure_pose(output, case, api):
    """Return (measurements, reason). measurements is None when unmeasurable."""
    reference = api.resolve("cup_origin")
    if not getattr(reference, "available", False):
        return None, "required recorded cup origin unavailable"
    try:
        position = _array(_field(output, "grasp_position_world"), (3,))
        axis = _array(_field(output, "approach_axis_world"), (3,))
        cloud = _cloud(case)
        origin = _array(reference.value, (3,))
    except (KeyError, TypeError, ValueError) as exc:
        return None, "unmeasurable output/input/reference: %s" % (exc,)
    rim_z = float(cloud[:, 2].max())
    lateral = float(np.hypot(position[0] - origin[0], position[1] - origin[1]))
    depth = float(rim_z - position[2])
    norm = float(np.linalg.norm(axis))
    down_cos = float(-axis[2] / norm) if norm > 1e-12 else 0.0
    return {"lateral_offset_m": lateral, "grip_depth_m": depth,
            "approach_down_cos": down_cos}, ""


def _score(measurements, parameters):
    lateral = measurements["lateral_offset_m"]
    shortfall = max(0.0, float(parameters["target_grip_depth_m"]) - measurements["grip_depth_m"])
    tilt = 1.0 - min(1.0, max(-1.0, measurements["approach_down_cos"]))
    penalty = (float(parameters["lateral_weight"]) * lateral
               + float(parameters["depth_weight"]) * shortfall
               + float(parameters["tilt_weight"]) * tilt)
    score = 1.0 / (1.0 + penalty)
    if not math.isfinite(score) or score < 0.0:
        raise ValueError("invalid computed score")
    return score


def _ready(measurements, parameters):
    return bool(measurements["lateral_offset_m"] <= float(parameters["lateral_tolerance_m"])
                and measurements["grip_depth_m"] >= float(parameters["target_grip_depth_m"])
                and measurements["approach_down_cos"] >= float(parameters["down_cos_gate"]))


def classify_case(case, api):
    if not api.resolve("cup_origin").available:
        return {"evaluation_status": "unscorable",
                "reason": "required private recorded cup origin is unavailable for this capture"}
    try:
        _cloud(case)
    except (KeyError, TypeError, ValueError) as exc:
        return {"evaluation_status": "unscorable",
                "reason": "prepared cup cloud unusable: %s" % (exc,)}
    return {"evaluation_status": "quality",
            "reason": "recorded world-frame cup cloud and trusted recorded cup origin available"}


def evaluate(output, case, api):
    measurements, reason = measure_pose(output, case, api)
    if measurements is None:
        return score_result(0.0, False, {"measurement": "unavailable", "reason": reason})
    return score_result(_score(measurements, api.parameters),
                        _ready(measurements, api.parameters), measurements)


def check_effect(event, api):
    if event.goal_kind != "output_quality":
        return effect_result("unknown", reason="no physical checkpoint is bound to this output check")
    subjects = getattr(event, "subjects", []) or []
    if not subjects:
        return effect_result("unknown", reason="no subject output recorded at this checkpoint")
    subject = subjects[0]
    output = _field(subject, "output")
    if output is None or _field(subject, "inputs") is None:
        return effect_result("unknown", reason="subject output or its public input was not recorded")
    measurements, reason = measure_pose(output, {"inputs": _field(subject, "inputs")}, api)
    if measurements is None:
        return effect_result("unknown", reason=reason)
    status = "pass" if _ready(measurements, api.parameters) else "fail"
    return effect_result(status, measurements, "same geometric gates as the quality evaluation")
