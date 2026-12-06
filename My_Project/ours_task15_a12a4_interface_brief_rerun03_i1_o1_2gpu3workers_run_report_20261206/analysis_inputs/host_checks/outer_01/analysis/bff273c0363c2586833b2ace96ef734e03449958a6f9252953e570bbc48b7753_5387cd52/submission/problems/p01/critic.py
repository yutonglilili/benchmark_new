"""p01 critic: one recorded sample_grasp_pose bundle -> one self-consistent grasp decision.

Frames and units: every position is a world-frame [x, y, z] in metres; every
quaternion is world-frame [qx, qy, qz, qw] (xyzw, scalar last) and is normalised
before use. The Lift2 TCP approach axis is +X of the pose frame: the recorded
policy's face_down_quat() maps TCP +X to world (0, 0, -1) for a face-down grasp,
and sample_grasp_pose's object-OBB-width-aligned top-down template has
R * [1, 0, 0] ~= world -Z. approach_tilt_deg is therefore the angle between
R(q_grasp) * [1, 0, 0] and world -Z (0 deg = straight down, 90 deg = horizontal,
180 deg = straight up); it deliberately does not use the third column of R.

Three independent measurements, each rounded to 0.001 of its declared unit so a
boundary probe can sit exactly on a declared threshold:

  pose_match_error_mm      1000 * max per-component |emitted - recorded| over the
                           six position coordinates (grasp xyz, pregrasp xyz) of
                           the recorded candidate named by selected_index.
  pregrasp_standoff_error_mm 1000 * | ||grasp - pregrasp||_2 - pregrasp_distance_m |
                           computed from the emitted positions.
  approach_tilt_deg         angle between R(q_grasp) * [1, 0, 0] and world -Z.

A measurement is unavailable (absent from measurements, so READY is impossible)
when selected_index is not an integer inside inputs.candidates, when a required
position/quaternion is missing, empty or non-finite, or when the grasp quaternion
has zero length. Missing evidence is reported as missing, never as a zero error.
"""
import math

from critic_math import distance3, effect_result, score_result

GATE_NAMES = ("pose_match_error_mm", "pregrasp_standoff_error_mm", "approach_tilt_deg")
DEFAULTS = {"pose_tolerance_mm": 0.001, "standoff_tolerance_mm": 2.0,
            "approach_tilt_tolerance_deg": 35.0}


def _tolerances(api):
    values = dict(DEFAULTS)
    parameters = getattr(api, "parameters", None)
    if isinstance(parameters, dict):
        for name, default in DEFAULTS.items():
            value = parameters.get(name, default)
            if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(float(value)):
                values[name] = float(value)
    return values


def _numbers(value, length):
    """Exact-length finite real sequence, or None."""
    if not isinstance(value, (list, tuple)) or len(value) != length:
        return None
    out = []
    for item in value:
        if isinstance(item, bool) or not isinstance(item, (int, float)):
            return None
        item = float(item)
        if not math.isfinite(item):
            return None
        out.append(item)
    return out


def _pose(value):
    """(position(3), quaternion(4)) or None when the emitted pose is incomplete."""
    if not isinstance(value, dict):
        return None
    position = _numbers(value.get("position_world"), 3)
    quaternion = _numbers(value.get("quaternion_xyzw"), 4)
    if position is None or quaternion is None:
        return None
    return position, quaternion


def _approach_axis(quaternion):
    """First column of R(quaternion): the TCP +X axis in world coordinates."""
    x, y, z, w = quaternion
    norm = math.sqrt(x * x + y * y + z * z + w * w)
    if not norm > 1e-12:
        return None
    x, y, z, w = x / norm, y / norm, z / norm, w / norm
    return (1.0 - 2.0 * (y * y + z * z), 2.0 * (x * y + z * w), 2.0 * (x * z - y * w))


def measure(output, inputs):
    """The three declared measurements; an absent key means unavailable evidence."""
    measurements = {}
    if not isinstance(output, dict) or not isinstance(inputs, dict):
        return measurements
    candidates = inputs.get("candidates")
    index = output.get("selected_index")
    reference = None
    if isinstance(candidates, list) and type(index) is int and 0 <= index < len(candidates):
        reference = candidates[index]

    grasp = _pose(output.get("grasp_pose"))
    pregrasp = _pose(output.get("pregrasp_pose"))

    if isinstance(reference, dict) and grasp is not None and pregrasp is not None:
        recorded_grasp = _numbers(reference.get("grasp_position_world"), 3)
        recorded_pregrasp = _numbers(reference.get("pregrasp_position_world"), 3)
        if recorded_grasp is not None and recorded_pregrasp is not None:
            deviations = [abs(grasp[0][i] - recorded_grasp[i]) for i in range(3)]
            deviations += [abs(pregrasp[0][i] - recorded_pregrasp[i]) for i in range(3)]
            measurements["pose_match_error_mm"] = round(1000.0 * max(deviations), 3)
        standoff = inputs.get("pregrasp_distance_m")
        if isinstance(standoff, (int, float)) and not isinstance(standoff, bool) \
                and math.isfinite(float(standoff)) and float(standoff) > 0:
            span = distance3(grasp[0], pregrasp[0])
            measurements["pregrasp_standoff_error_mm"] = round(
                1000.0 * abs(span - float(standoff)), 3)

    if reference is not None and grasp is not None:
        axis = _approach_axis(grasp[1])
        if axis is not None:
            cosine = max(-1.0, min(1.0, -axis[2]))
            measurements["approach_tilt_deg"] = round(math.degrees(math.acos(cosine)), 3)
    return measurements


def _assess(output, inputs, tolerances):
    measurements = measure(output, inputs)
    available = all(name in measurements for name in GATE_NAMES)
    if not available:
        return score_result(0.0, False, measurements)
    pose = measurements["pose_match_error_mm"]
    standoff = measurements["pregrasp_standoff_error_mm"]
    tilt = measurements["approach_tilt_deg"]
    readiness = tolerances or DEFAULTS
    ready = (pose <= readiness["pose_tolerance_mm"]
             and standoff <= readiness["standoff_tolerance_mm"]
             and tilt <= readiness["approach_tilt_tolerance_deg"])
    quality = ((1.0 / (1.0 + pose / max(DEFAULTS["pose_tolerance_mm"], 1e-9)))
               * (1.0 / (1.0 + standoff / max(DEFAULTS["standoff_tolerance_mm"], 1e-9)))
               * (1.0 / (1.0 + tilt / max(DEFAULTS["approach_tilt_tolerance_deg"], 1e-9))))
    return score_result(3.0 * quality, bool(ready), measurements)


def classify_case(case, api):
    inputs = getattr(case, "inputs", None)
    if not isinstance(inputs, dict):
        return {"evaluation_status": "unscorable",
                "reason": "prepared public input is not an object"}
    candidates = inputs.get("candidates")
    if not isinstance(candidates, list) or not candidates:
        return {"evaluation_status": "unscorable",
                "reason": "recorded sample_grasp_pose observation carries no proposal pair"}
    distance = inputs.get("pregrasp_distance_m")
    if not isinstance(distance, (int, float)) or isinstance(distance, bool) or not float(distance) > 0:
        return {"evaluation_status": "unscorable",
                "reason": "recorded pregrasp_distance_m is not a positive length"}
    return {"evaluation_status": "quality",
            "reason": "recorded public proposal bundle with a recorded standoff is available"}


def evaluate(output, case, api):
    return _assess(output, getattr(case, "inputs", {}) or {}, _tolerances(api))


def check_effect(event, api):
    if getattr(event, "goal_kind", None) != "output_quality":
        return effect_result("unknown", reason="p01 declares only the output_quality checkpoint")
    subjects = getattr(event, "subjects", None) or []
    if not subjects:
        return effect_result("unknown", reason="no emitted decision subject at this checkpoint")
    subject = subjects[0]
    inputs = getattr(subject, "inputs", None)
    tolerances = _tolerances(api)
    measurements = measure(getattr(subject, "output", None), inputs if isinstance(inputs, dict) else {})
    if not all(name in measurements for name in GATE_NAMES):
        return effect_result("unknown", measurements,
                             "declared gate measurement unavailable; missing evidence is not a pass")
    passed = (measurements["pose_match_error_mm"] <= tolerances["pose_tolerance_mm"]
              and measurements["pregrasp_standoff_error_mm"] <= tolerances["standoff_tolerance_mm"]
              and measurements["approach_tilt_deg"] <= tolerances["approach_tilt_tolerance_deg"])
    return effect_result("pass" if passed else "fail", measurements,
                         "same three gates as evaluate on the emitted grasp decision")
