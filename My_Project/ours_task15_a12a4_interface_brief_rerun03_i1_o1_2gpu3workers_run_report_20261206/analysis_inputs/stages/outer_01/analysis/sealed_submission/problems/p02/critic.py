"""p02 critic: one recorded get_room_context table -> one exact recorded SE(2) goal.

Frames and units: every pose is world-frame [x_m, y_m, yaw_rad]; yaw is the base
+X heading measured from world +X about world +Z, so negative yaw is a normal
world value (the recorded kitchen.observation_1 yaw is about -pi/2). Distances
are planar (xy only, z ignored) metres. The recorded reference is read from the
prepared public input only: inputs.destinations_world_xyyaw[room][point] named by
inputs.requested_destination, and the recorded base pose
inputs.base_pose_world_xyyaw. Nothing is derived from a candidate helper or a
private simulator pose.

Three independent measurements, each rounded to 0.001 of its declared unit so a
boundary probe can sit exactly on a declared threshold:

  goal_xy_error_mm        1000 * max(|goal_x - recorded_x|, |goal_y - recorded_y|)
                          rounded to 0.001 mm; 0 means the recorded point was
                          copied and any nonzero value means a snapped, invented
                          or axis-mixed planar goal.
  goal_yaw_error_deg      absolute wrapped (to (-180, 180]) difference between the
                          emitted goal yaw and the recorded destination yaw, in
                          degrees, rounded to 0.001 deg; it catches yaw that is
                          re-ordered, mirrored or replaced by a docking estimate.
  planar_distance_error_mm 1000 * |emitted planar_distance_m -
                          hypot(recorded_destination_xy - recorded_base_xy)|,
                          rounded to 0.001 mm.

A measurement is unavailable (absent from measurements, so READY is impossible)
when the recorded destination key is absent from the recorded table, when the
recorded or emitted pose is missing, empty, non-finite or not exactly three
numbers, when the emitted planar distance is missing, non-numeric, non-finite or
negative. Missing evidence is reported as missing, never as a zero error.
"""
import math

from critic_math import effect_result, score_result

GATE_NAMES = ("goal_xy_error_mm", "goal_yaw_error_deg", "planar_distance_error_mm")
DEFAULTS = {"goal_xy_tolerance_mm": 1.0, "goal_yaw_tolerance_deg": 0.01,
            "planar_distance_tolerance_mm": 1.0}


def _tolerances(api):
    values = dict(DEFAULTS)
    parameters = getattr(api, "parameters", None)
    if isinstance(parameters, dict):
        for name, default in DEFAULTS.items():
            value = parameters.get(name, default)
            if isinstance(value, (int, float)) and not isinstance(value, bool) \
                    and math.isfinite(float(value)) and float(value) > 0:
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


def _wrap_degrees(radians):
    """Wrap one radian difference into (-pi, pi] and return degrees."""
    two_pi = 2.0 * math.pi
    value = math.fmod(radians, two_pi)
    if value <= -math.pi:
        value += two_pi
    elif value > math.pi:
        value -= two_pi
    return math.degrees(abs(value))


def _recorded(inputs):
    """(recorded_pose(3), recorded_planar_distance) or None when not resolvable."""
    if not isinstance(inputs, dict):
        return None
    base = _numbers(inputs.get("base_pose_world_xyyaw"), 3)
    requested = inputs.get("requested_destination")
    table = inputs.get("destinations_world_xyyaw")
    if base is None or not isinstance(requested, str) or not isinstance(table, dict):
        return None
    room, _, point = requested.partition(".")
    if not room or not point:
        return None
    points = table.get(room)
    if not isinstance(points, dict):
        return None
    pose = _numbers(points.get(point), 3)
    if pose is None:
        return None
    return pose, math.hypot(pose[0] - base[0], pose[1] - base[1])


def measure(output, inputs):
    """The three declared measurements; an absent key means unavailable evidence."""
    measurements = {}
    if not isinstance(output, dict):
        return measurements
    recorded = _recorded(inputs)
    if recorded is None:
        return measurements
    pose, recorded_distance = recorded

    goal = _numbers(output.get("goal_pose_world_xyyaw"), 3)
    if goal is not None:
        planar = max(abs(goal[0] - pose[0]), abs(goal[1] - pose[1]))
        measurements["goal_xy_error_mm"] = round(1000.0 * planar, 3)
        measurements["goal_yaw_error_deg"] = round(_wrap_degrees(goal[2] - pose[2]), 3)

    distance = output.get("planar_distance_m")
    if isinstance(distance, (int, float)) and not isinstance(distance, bool) \
            and math.isfinite(float(distance)) and float(distance) >= 0.0:
        measurements["planar_distance_error_mm"] = round(
            1000.0 * abs(float(distance) - recorded_distance), 3)
    return measurements


def _score(measurements, tolerances):
    quality = 1.0
    for name, key in (("goal_xy_error_mm", "goal_xy_tolerance_mm"),
                      ("goal_yaw_error_deg", "goal_yaw_tolerance_deg"),
                      ("planar_distance_error_mm", "planar_distance_tolerance_mm")):
        quality *= 1.0 / (1.0 + measurements[name] / tolerances[key])
    return 3.0 * quality


def _ready(measurements, tolerances):
    return bool(measurements["goal_xy_error_mm"] <= tolerances["goal_xy_tolerance_mm"]
                and measurements["goal_yaw_error_deg"] <= tolerances["goal_yaw_tolerance_deg"]
                and measurements["planar_distance_error_mm"] <= tolerances["planar_distance_tolerance_mm"])


def _assess(output, inputs, tolerances):
    measurements = measure(output, inputs)
    if not all(name in measurements for name in GATE_NAMES):
        return score_result(0.0, False, measurements)
    return score_result(_score(measurements, tolerances), _ready(measurements, tolerances), measurements)


def classify_case(case, api):
    inputs = getattr(case, "inputs", None)
    if not isinstance(inputs, dict):
        return {"evaluation_status": "unscorable",
                "reason": "prepared public input is not an object"}
    if _recorded(inputs) is None:
        return {"evaluation_status": "unscorable",
                "reason": "recorded destination table or base pose does not resolve the requested point"}
    return {"evaluation_status": "quality",
            "reason": "recorded get_room_context destination table and base pose resolve the requested point"}


def evaluate(output, case, api):
    return _assess(output, getattr(case, "inputs", {}) or {}, _tolerances(api))


def check_effect(event, api):
    if getattr(event, "goal_kind", None) != "output_quality":
        return effect_result("unknown", reason="p02 declares only the output_quality checkpoint")
    subjects = getattr(event, "subjects", None) or []
    if not subjects:
        return effect_result("unknown", reason="no emitted navigation decision subject at this checkpoint")
    subject = subjects[0]
    inputs = getattr(subject, "inputs", None)
    tolerances = _tolerances(api)
    measurements = measure(getattr(subject, "output", None),
                           inputs if isinstance(inputs, dict) else {})
    if not all(name in measurements for name in GATE_NAMES):
        return effect_result("unknown", measurements,
                             "declared gate measurement unavailable; missing evidence is not a pass")
    return effect_result("pass" if _ready(measurements, tolerances) else "fail", measurements,
                         "same three gates as evaluate on the emitted navigation goal")
