"""Graded pinch / articulated-motion estimator - candidate 3.

Method: an ordered gate pipeline classifies the non-attributable windows, then
the two end pads are encoded numerically (0 closed, 1 deflected, 2 open) and the
grade is read off the symmetric state pair with retraction as an override.
Measured quantities are produced by independent measure functions, so every
quantity that can be measured is reported with its uncertainty and every one
that cannot is null with its own named reason.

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
YAW_LEG_DEG = SQRT2 * PART_SIGMA_DEG

PAD_CLOSED = 0
PAD_DEFLECTED = 1
PAD_OPEN = 2


def _number(value):
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(out):
        return None
    return out


def _vector(value, count):
    if value is None or isinstance(value, (str, bytes, dict)):
        return None
    try:
        items = list(value)
    except TypeError:
        return None
    if len(items) != count:
        return None
    out = []
    for item in items:
        number = _number(item)
        if number is None:
            return None
        out.append(number)
    return out


def _two(value):
    if value is None or isinstance(value, (str, bytes, dict)):
        return [None, None]
    try:
        items = list(value)
    except TypeError:
        return [None, None]
    if len(items) != 2:
        return [None, None]
    return [_number(items[0]), _number(items[1])]


def _gap(value):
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


def _code(aperture):
    if aperture >= OPEN_LIMIT_RAD:
        return PAD_OPEN
    if aperture <= CLOSED_LIMIT_RAD:
        return PAD_CLOSED
    return PAD_DEFLECTED


def _sane(aperture):
    return aperture is not None and SANITY_MIN_RAD <= aperture <= SANITY_MAX_RAD


def _distance(a, b):
    return math.sqrt(sum((a[i] - b[i]) ** 2 for i in range(3)))


def _tcp(raw):
    out = []
    if not isinstance(raw, (list, tuple)):
        return out
    for item in raw:
        if not isinstance(item, dict):
            continue
        position = _vector(item.get("position_world"), 3)
        if position is None:
            continue
        out.append({"gap": _gap(item.get("gap_public_calls")), "position": position})
    return out


def _normalise(raw):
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
        number = _number(item)
        if number is None:
            return None
        values.append(number)
    norm = math.sqrt(sum(value * value for value in values))
    if norm <= 1e-12:
        return None
    return [value / norm for value in values]


def _parts(raw):
    out = []
    if not isinstance(raw, (list, tuple)):
        return out
    for item in raw:
        if not isinstance(item, dict):
            continue
        feature = item.get("tracked_feature_id")
        if feature is not None and not isinstance(feature, str):
            feature = str(feature)
        out.append({"gap": _gap(item.get("gap_public_calls")),
                    "quat": _normalise(item.get("quaternion_wxyz")),
                    "feature": feature,
                    "point": _vector(item.get("tracked_point_world"), 3)})
    return out


def _read(inputs):
    if not isinstance(inputs, dict):
        return None
    command = inputs.get("motion_command")
    if not isinstance(command, dict):
        command = None
    return {
        "start": _two(inputs.get("aperture_start_rad")),
        "end": _two(inputs.get("aperture_end_rad")),
        "gap": _gap(inputs.get("aperture_start_gap")),
        "command": command,
        "tcp": _tcp(inputs.get("tcp_samples")),
        "parts": _parts(inputs.get("part_samples")),
    }


def _gate_reading(window):
    if window["start"][0] is None or window["start"][1] is None:
        return ("insufficient_evidence", "aperture_unavailable")
    if window["end"][0] is None or window["end"][1] is None:
        return ("insufficient_evidence", "aperture_unavailable")
    return None


def _gate_sanity(window):
    for value in (window["start"][0], window["start"][1],
                  window["end"][0], window["end"][1]):
        if not SANITY_MIN_RAD <= value <= SANITY_MAX_RAD:
            return ("insufficient_evidence", "contradictory_evidence")
    return None


def _gate_interval(window):
    gap = window["gap"]
    if gap is None or gap < 1:
        return ("insufficient_evidence", "contradictory_evidence")
    return None


def _gate_command(window):
    if window["command"] is None:
        return ("insufficient_evidence", "no_motion_commanded")
    return None


GATES = (_gate_reading, _gate_sanity, _gate_interval, _gate_command)


def _decide(window):
    for gate in GATES:
        outcome = gate(window)
        if outcome is not None:
            return outcome
    left_start = _code(window["start"][0])
    right_start = _code(window["start"][1])
    left_end = _code(window["end"][0])
    right_end = _code(window["end"][1])
    if left_start == PAD_DEFLECTED and left_end == PAD_OPEN:
        return ("slipping", None)
    if right_start == PAD_DEFLECTED and right_end == PAD_OPEN:
        return ("slipping", None)
    pair = frozenset((left_end, right_end))
    if pair == frozenset((PAD_OPEN,)):
        return ("insufficient_evidence", "no_closure_under_command")
    if pair == frozenset((PAD_OPEN, PAD_CLOSED)):
        return ("insufficient_evidence", "contradictory_evidence")
    if pair == frozenset((PAD_CLOSED,)):
        return ("empty_closed", None)
    if pair == frozenset((PAD_DEFLECTED,)):
        return ("engaged_on_part", None)
    return ("one_pad_only", None)


def _measure_apertures(window):
    changes = {"left": None, "right": None}
    uncs = {"left": None, "right": None}
    reasons = {"left": None, "right": None}
    for name, index in (("left", 0), ("right", 1)):
        first = window["start"][index]
        last = window["end"][index]
        if first is None or last is None:
            reasons[name] = "aperture_reading_missing"
        elif not (_sane(first) and _sane(last)):
            reasons[name] = "aperture_reading_out_of_range"
        else:
            changes[name] = last - first
            uncs[name] = APERTURE_UNC
    return changes, uncs, reasons


def _ordered_tcp(window):
    upper = window["gap"]
    if upper is None:
        return []
    inside = [s for s in window["tcp"]
              if s["gap"] is not None and s["gap"] <= upper]
    inside.sort(key=lambda s: s["gap"])
    return inside


def _measure_commanded(window):
    command = window["command"]
    if command is None:
        return None, None, "no_motion_command"
    target = _vector(command.get("target_position_world"), 3)
    if target is None:
        return None, None, "no_motion_command"
    command_gap = _gap(command.get("gap_public_calls"))
    if command_gap is None:
        return None, None, "command_gap_unknown"
    if not window["tcp"]:
        return None, None, "no_tcp_sample"
    inside = _ordered_tcp(window)
    if not inside:
        return None, None, "tcp_sample_outside_window"
    reference = None
    for sample in inside:
        if sample["gap"] > command_gap:
            reference = sample
            break
    if reference is None:
        return None, None, "tcp_sample_not_before_command"
    return _distance(target, reference["position"]), TCP_UNC, None


def _measure_achieved(window):
    if not window["tcp"]:
        return None, None, "no_tcp_sample"
    if len(window["tcp"]) == 1:
        return None, None, "single_tcp_sample"
    inside = _ordered_tcp(window)
    if len(inside) < 2 or inside[0]["gap"] == inside[-1]["gap"]:
        return None, None, "tcp_samples_not_ordered"
    return _distance(inside[0]["position"], inside[-1]["position"]), TCP_UNC, None


def _measure_ratio(commanded, achieved):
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


def _yaw_deg(quat):
    w, x, y, z = quat[0], quat[1], quat[2], quat[3]
    r00 = 1.0 - 2.0 * (y * y + z * z)
    r10 = 2.0 * (x * y + w * z)
    return math.degrees(math.atan2(r10, r00))


def _separation_deg(a, b):
    dot = abs(a[0] * b[0] + a[1] * b[1] + a[2] * b[2] + a[3] * b[3])
    if dot > 1.0:
        dot = 1.0
    return math.degrees(2.0 * math.acos(dot))


def _wrap(angle):
    out = (angle + 180.0) % 360.0 - 180.0
    if out == -180.0:
        out = 180.0
    return out


def _measure_rotation(parts):
    if not parts:
        return None, None, "no_part_sample", None
    if len(parts) == 1:
        return None, None, "single_part_sample", None
    stamped = [p for p in parts if p["gap"] is not None]
    if len(stamped) < 2:
        return None, None, "part_samples_not_ordered", None
    stamped.sort(key=lambda p: p["gap"])
    latest = stamped[0]
    earliest = stamped[-1]
    if latest["gap"] == earliest["gap"]:
        return None, None, "part_samples_not_ordered", None
    if latest["quat"] is None or earliest["quat"] is None:
        return None, None, "part_orientation_unavailable", None
    rot = _wrap(_yaw_deg(latest["quat"]) - _yaw_deg(earliest["quat"]))
    tilt = _separation_deg(earliest["quat"], latest["quat"]) - abs(rot)
    if tilt < 0.0:
        tilt = 0.0
    unc = math.sqrt(YAW_LEG_DEG ** 2 + (0.25 * tilt) ** 2)
    return rot, unc, None, (earliest, latest)


def _measure_radius(parts, rot, rot_unc, epochs):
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
    chord = _distance(latest["point"], earliest["point"])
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


def _fallback():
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
        return _fallback()

    engagement, reason = _decide(window)
    changes, change_uncs, change_reasons = _measure_apertures(window)
    commanded, commanded_unc, commanded_reason = _measure_commanded(window)
    achieved, achieved_unc, achieved_reason = _measure_achieved(window)
    ratio, ratio_unc, ratio_reason = _measure_ratio(commanded, achieved)
    rotation, rotation_unc, rotation_reason, epochs = _measure_rotation(window["parts"])
    radius, radius_unc, radius_reason = _measure_radius(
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
        return _fallback()
