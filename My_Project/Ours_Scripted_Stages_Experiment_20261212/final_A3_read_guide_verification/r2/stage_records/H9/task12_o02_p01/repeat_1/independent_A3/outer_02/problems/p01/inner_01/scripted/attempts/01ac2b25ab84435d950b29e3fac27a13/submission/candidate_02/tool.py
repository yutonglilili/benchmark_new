"""Graded pinch / articulated-motion estimator - candidate 2.

Method: the two end-of-window pad apertures are mapped onto the physical pad
states (closed / deflected / open) and the pair is looked up in an explicit
decision matrix; contact loss (a pad that was deflected at the window start and
is parked open at the window end) is an ordered override that runs before the
matrix.  Every measurable quantity is then computed by an independent block, so
a refusal never suppresses measurement and a missing reading never becomes a
zero.

Pure Python (math only), deterministic, side-effect free, no I/O, no robot
motion and no hidden contact or simulator state.
"""

import math

OPEN_LIMIT_RAD = 0.0435
CLOSED_LIMIT_RAD = 0.0015
SANITY_MIN_RAD = -1e-6
SANITY_MAX_RAD = 0.05
APERTURE_SIGMA_RAD = 0.0010
TCP_SIGMA_M = 0.0050
PART_SIGMA_DEG = 1.5
TRACKED_POINT_SIGMA_M = 0.0020
MIN_ROTATION_DEG = 0.5
MIN_CHORD_M = 0.0050

SQRT2 = math.sqrt(2.0)
APERTURE_UNC = SQRT2 * APERTURE_SIGMA_RAD
TCP_UNC = SQRT2 * TCP_SIGMA_M
CHORD_SIGMA = SQRT2 * TRACKED_POINT_SIGMA_M
ORIENTATION_LEG_DEG = SQRT2 * PART_SIGMA_DEG

PAD_CLOSED = "closed"
PAD_DEFLECTED = "deflected"
PAD_OPEN = "open"

DECISION = {
    (PAD_OPEN, PAD_OPEN): ("insufficient_evidence", "no_closure_under_command"),
    (PAD_OPEN, PAD_CLOSED): ("insufficient_evidence", "contradictory_evidence"),
    (PAD_CLOSED, PAD_OPEN): ("insufficient_evidence", "contradictory_evidence"),
    (PAD_CLOSED, PAD_CLOSED): ("empty_closed", None),
    (PAD_DEFLECTED, PAD_DEFLECTED): ("engaged_on_part", None),
    (PAD_DEFLECTED, PAD_OPEN): ("one_pad_only", None),
    (PAD_OPEN, PAD_DEFLECTED): ("one_pad_only", None),
    (PAD_DEFLECTED, PAD_CLOSED): ("one_pad_only", None),
    (PAD_CLOSED, PAD_DEFLECTED): ("one_pad_only", None),
}


def _finite(value):
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(out):
        return None
    return out


def _triple(value):
    if value is None or isinstance(value, (str, bytes, dict)):
        return None
    try:
        items = list(value)
    except TypeError:
        return None
    if len(items) != 3:
        return None
    out = []
    for item in items:
        number = _finite(item)
        if number is None:
            return None
        out.append(number)
    return out


def _aperture_pair(value):
    if value is None or isinstance(value, (str, bytes, dict)):
        return [None, None]
    try:
        items = list(value)
    except TypeError:
        return [None, None]
    if len(items) != 2:
        return [None, None]
    return [_finite(items[0]), _finite(items[1])]


def _call_gap(value):
    if value is None or isinstance(value, (str, bytes, dict, list, tuple)):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        pass
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    return int(round(number))


def _pad_state(aperture):
    if aperture >= OPEN_LIMIT_RAD:
        return PAD_OPEN
    if aperture <= CLOSED_LIMIT_RAD:
        return PAD_CLOSED
    return PAD_DEFLECTED


def _separation(a, b):
    return math.sqrt(sum((a[i] - b[i]) ** 2 for i in range(3)))


def _tcp_samples(raw):
    out = []
    if not isinstance(raw, (list, tuple)):
        return out
    for item in raw:
        if not isinstance(item, dict):
            continue
        position = _triple(item.get("position_world"))
        if position is None:
            continue
        out.append({"gap": _call_gap(item.get("gap_public_calls")),
                    "position": position})
    return out


def _unit_quat(raw):
    values = _triple(raw) if False else None  # placeholder guard, replaced below
    return values


def _quat_wxyz(raw):
    if raw is None or isinstance(raw, (str, bytes, dict)):
        return None
    try:
        items = list(raw)
    except TypeError:
        return None
    if len(items) != 4:
        return None
    values = []
    for item in items:
        number = _finite(item)
        if number is None:
            return None
        values.append(number)
    norm = math.sqrt(sum(value * value for value in values))
    if norm <= 1e-12:
        return None
    return [value / norm for value in values]


def _part_samples(raw):
    out = []
    if not isinstance(raw, (list, tuple)):
        return out
    for item in raw:
        if not isinstance(item, dict):
            continue
        feature = item.get("tracked_feature_id")
        if feature is not None and not isinstance(feature, str):
            feature = str(feature)
        out.append({"gap": _call_gap(item.get("gap_public_calls")),
                    "quat": _quat_wxyz(item.get("quaternion_wxyz")),
                    "feature": feature,
                    "point": _triple(item.get("tracked_point_world"))})
    return out


def _yaw(quat):
    w, x, y, z = quat[0], quat[1], quat[2], quat[3]
    return math.degrees(math.atan2(2.0 * (x * y + w * z),
                                   1.0 - 2.0 * (y * y + z * z)))


def _angle_between(a, b):
    dot = abs(a[0] * b[0] + a[1] * b[1] + a[2] * b[2] + a[3] * b[3])
    if dot > 1.0:
        dot = 1.0
    return math.degrees(2.0 * math.acos(dot))


def _wrap(angle):
    out = (angle + 180.0) % 360.0 - 180.0
    if out == -180.0:
        out = 180.0
    return out


def _read(inputs):
    if not isinstance(inputs, dict):
        return None
    command = inputs.get("motion_command")
    if not isinstance(command, dict):
        command = None
    return {
        "start": _aperture_pair(inputs.get("aperture_start_rad")),
        "end": _aperture_pair(inputs.get("aperture_end_rad")),
        "start_gap": _call_gap(inputs.get("aperture_start_gap")),
        "command": command,
        "tcp": _tcp_samples(inputs.get("tcp_samples")),
        "parts": _part_samples(inputs.get("part_samples")),
    }


def _decide(window):
    start = window["start"]
    end = window["end"]
    if start[0] is None or start[1] is None or end[0] is None or end[1] is None:
        return "insufficient_evidence", "aperture_unavailable"
    for value in (start[0], start[1], end[0], end[1]):
        if not SANITY_MIN_RAD <= value <= SANITY_MAX_RAD:
            return "insufficient_evidence", "contradictory_evidence"
    gap = window["start_gap"]
    if gap is None or gap < 1:
        return "insufficient_evidence", "contradictory_evidence"
    if window["command"] is None:
        return "insufficient_evidence", "no_motion_commanded"
    start_states = (_pad_state(start[0]), _pad_state(start[1]))
    end_states = (_pad_state(end[0]), _pad_state(end[1]))
    for index in (0, 1):
        if start_states[index] == PAD_DEFLECTED and end_states[index] == PAD_OPEN:
            return "slipping", None
    return DECISION[(end_states[0], end_states[1])]


def _aperture_measures(window):
    changes = {"left": None, "right": None}
    uncs = {"left": None, "right": None}
    reasons = {"left": None, "right": None}
    for name, index in (("left", 0), ("right", 1)):
        first = window["start"][index]
        last = window["end"][index]
        if first is None or last is None:
            reasons[name] = "aperture_reading_missing"
            continue
        if not (SANITY_MIN_RAD <= first <= SANITY_MAX_RAD):
            reasons[name] = "aperture_reading_out_of_range"
            continue
        if not (SANITY_MIN_RAD <= last <= SANITY_MAX_RAD):
            reasons[name] = "aperture_reading_out_of_range"
            continue
        changes[name] = last - first
        uncs[name] = APERTURE_UNC
    return changes, uncs, reasons


def _inside_window(window):
    upper = window["start_gap"]
    if upper is None:
        return []
    inside = [s for s in window["tcp"] if s["gap"] is not None and s["gap"] <= upper]
    inside.sort(key=lambda s: s["gap"])
    return inside


def _commanded(window):
    command = window["command"]
    if command is None:
        return None, None, "no_motion_command"
    target = _triple(command.get("target_position_world"))
    if target is None:
        return None, None, "no_motion_command"
    command_gap = _call_gap(command.get("gap_public_calls"))
    if command_gap is None:
        return None, None, "command_gap_unknown"
    if not window["tcp"]:
        return None, None, "no_tcp_sample"
    inside = _inside_window(window)
    if not inside:
        return None, None, "tcp_sample_outside_window"
    candidates = [s for s in inside if s["gap"] > command_gap]
    if not candidates:
        return None, None, "tcp_sample_not_before_command"
    reference = candidates[0]
    return _separation(target, reference["position"]), TCP_UNC, None


def _achieved(window):
    if not window["tcp"]:
        return None, None, "no_tcp_sample"
    if len(window["tcp"]) == 1:
        return None, None, "single_tcp_sample"
    inside = _inside_window(window)
    if len(inside) < 2:
        return None, None, "tcp_samples_not_ordered"
    if inside[0]["gap"] == inside[-1]["gap"]:
        return None, None, "tcp_samples_not_ordered"
    return _separation(inside[0]["position"], inside[-1]["position"]), TCP_UNC, None


def _ratio(commanded, achieved):
    if commanded is None:
        return None, None, "commanded_displacement_unavailable"
    if achieved is None:
        return None, None, "achieved_displacement_unavailable"
    if not commanded > 0.0:
        return None, None, "zero_commanded_displacement"
    value = achieved / commanded
    unc = math.sqrt((TCP_UNC / commanded) ** 2
                    + (achieved * TCP_UNC / (commanded * commanded)) ** 2)
    return value, unc, None


def _rotation_measure(parts):
    if not parts:
        return None, None, "no_part_sample", None
    if len(parts) == 1:
        return None, None, "single_part_sample", None
    ordered = [p for p in parts if p["gap"] is not None]
    if len(ordered) < 2:
        return None, None, "part_samples_not_ordered", None
    ordered.sort(key=lambda p: p["gap"])
    latest = ordered[0]
    earliest = ordered[-1]
    if latest["gap"] == earliest["gap"]:
        return None, None, "part_samples_not_ordered", None
    if latest["quat"] is None or earliest["quat"] is None:
        return None, None, "part_orientation_unavailable", None
    rot = _wrap(_yaw(latest["quat"]) - _yaw(earliest["quat"]))
    tilt = _angle_between(earliest["quat"], latest["quat"]) - abs(rot)
    if tilt < 0.0:
        tilt = 0.0
    unc = math.sqrt(ORIENTATION_LEG_DEG ** 2 + (0.25 * tilt) ** 2)
    return rot, unc, None, (earliest, latest)


def _radius_measure(parts, rot, rot_unc, epochs):
    if not parts:
        return None, None, "no_part_sample"
    if rot is None or epochs is None:
        return None, None, "rotation_unavailable"
    earliest, latest = epochs
    if earliest["point"] is None or latest["point"] is None:
        return None, None, "no_tracked_material_point"
    if earliest["feature"] is None or latest["feature"] is None:
        return None, None, "no_tracked_material_point"
    if earliest["feature"] != latest["feature"]:
        return None, None, "tracked_feature_mismatch"
    if abs(rot) < MIN_ROTATION_DEG:
        return None, None, "rotation_below_resolution"
    chord = _separation(latest["point"], earliest["point"])
    if chord < MIN_CHORD_M:
        return None, None, "chord_below_resolution"
    theta = math.radians(abs(rot))
    half = 0.5 * theta
    sin_half = math.sin(half)
    cos_half = math.cos(half)
    radius = chord / (2.0 * sin_half)
    sigma_theta = math.radians(rot_unc) if rot_unc is not None else 0.0
    unc = math.sqrt((CHORD_SIGMA / (2.0 * sin_half)) ** 2
                    + (chord * cos_half * sigma_theta / (4.0 * sin_half * sin_half)) ** 2)
    return radius, unc, None


def _empty_result():
    return {
        "engagement": "insufficient_evidence",
        "not_decided_reason": "aperture_unavailable",
        "aperture_change_rad": {"left": None, "right": None},
        "aperture_change_uncertainty_rad": {"left": None, "right": None},
        "commanded_displacement_m": None,
        "commanded_displacement_uncertainty_m": None,
        "achieved_displacement_m": None,
        "achieved_displacement_uncertainty_m": None,
        "displacement_ratio": None,
        "displacement_ratio_uncertainty": None,
        "joint_rotation_deg": None,
        "joint_rotation_uncertainty_deg": None,
        "hinge_radius_m": None,
        "hinge_radius_uncertainty_m": None,
        "unavailable_reason": {
            "aperture_change_left": "aperture_reading_missing",
            "aperture_change_right": "aperture_reading_missing",
            "commanded_displacement": "no_motion_command",
            "achieved_displacement": "no_tcp_sample",
            "displacement_ratio": "commanded_displacement_unavailable",
            "joint_rotation": "no_part_sample",
            "hinge_radius": "no_part_sample",
        },
    }


def _run(inputs):
    window = _read(inputs)
    if window is None:
        return _empty_result()

    engagement, reason = _decide(window)
    changes, change_uncs, change_reasons = _aperture_measures(window)
    commanded, commanded_unc, commanded_reason = _commanded(window)
    achieved, achieved_unc, achieved_reason = _achieved(window)
    ratio, ratio_unc, ratio_reason = _ratio(commanded, achieved)
    rotation, rotation_unc, rotation_reason, epochs = _rotation_measure(window["parts"])
    radius, radius_unc, radius_reason = _radius_measure(
        window["parts"], rotation, rotation_unc, epochs)

    return {
        "engagement": engagement,
        "not_decided_reason": reason,
        "aperture_change_rad": changes,
        "aperture_change_uncertainty_rad": change_uncs,
        "commanded_displacement_m": commanded,
        "commanded_displacement_uncertainty_m": commanded_unc,
        "achieved_displacement_m": achieved,
        "achieved_displacement_uncertainty_m": achieved_unc,
        "displacement_ratio": ratio,
        "displacement_ratio_uncertainty": ratio_unc,
        "joint_rotation_deg": rotation,
        "joint_rotation_uncertainty_deg": rotation_unc,
        "hinge_radius_m": radius,
        "hinge_radius_uncertainty_m": radius_unc,
        "unavailable_reason": {
            "aperture_change_left": change_reasons["left"],
            "aperture_change_right": change_reasons["right"],
            "commanded_displacement": commanded_reason,
            "achieved_displacement": achieved_reason,
            "displacement_ratio": ratio_reason,
            "joint_rotation": rotation_reason,
            "hinge_radius": radius_reason,
        },
    }


def run(inputs):
    try:
        return _run(inputs)
    except Exception:
        return _empty_result()
