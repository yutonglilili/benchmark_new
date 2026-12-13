"""Graded pinch / articulated-motion estimator for one short public telemetry window.

Candidate 1 - fixed-order rule table over the two end-pad aperture states plus
independent per-quantity measurement blocks.

Inputs (explicit delivery, metres / radians / public-call gaps): arm,
aperture_start_rad[2], aperture_end_rad[2], aperture_start_gap,
tcp_samples[{gap_public_calls, position_world, quaternion_xyzw}],
motion_command{gap_public_calls, target_position_world,
target_quaternion_wxyz}, part_samples[{gap_public_calls, center_world,
quaternion_wxyz, tracked_point_world, tracked_feature_id}].

Outputs: engagement, not_decided_reason, per-pad aperture change with
uncertainty, commanded / achieved hand displacement with uncertainty and their
ratio, world +Z articulated rotation in degrees with uncertainty, hinge radius
with uncertainty, and one named reason for every unmeasurable quantity.

Pure Python (math only), deterministic, side-effect free, no I/O, no robot
motion, no hidden contact or simulator state.
"""

import math

OPEN_LIMIT_RAD = 0.0435
CLOSED_LIMIT_RAD = 0.0015
SANITY_MIN_RAD = -1e-6
SANITY_MAX_RAD = 0.05
APERTURE_SIGMA_RAD = 0.0010
TCP_SIGMA_M = 0.0050
PART_ORIENTATION_SIGMA_DEG = 1.5
TRACKED_POINT_SIGMA_M = 0.0020
MIN_HINGE_ROTATION_DEG = 0.5
MIN_HINGE_CHORD_M = 0.0050

SQRT2 = math.sqrt(2.0)
APERTURE_UNCERTAINTY_RAD = SQRT2 * APERTURE_SIGMA_RAD
TCP_UNCERTAINTY_M = SQRT2 * TCP_SIGMA_M
TRACKED_CHORD_SIGMA_M = SQRT2 * TRACKED_POINT_SIGMA_M

OPEN = "open"
CLOSED = "closed"
DEFLECTED = "deflected"


def _num(value):
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(out):
        return None
    return out


def _vec(value, count):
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
        number = _num(item)
        if number is None:
            return None
        out.append(number)
    return out


def _apertures(value):
    if value is None or isinstance(value, (str, bytes, dict)):
        return [None, None]
    try:
        items = list(value)
    except TypeError:
        return [None, None]
    if len(items) != 2:
        return [None, None]
    return [_num(items[0]), _num(items[1])]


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


def _in_range(aperture):
    return aperture is not None and SANITY_MIN_RAD <= aperture <= SANITY_MAX_RAD


def _pad_state(aperture):
    if aperture >= OPEN_LIMIT_RAD:
        return OPEN
    if aperture <= CLOSED_LIMIT_RAD:
        return CLOSED
    return DEFLECTED


def _dist(a, b):
    return math.sqrt(sum((a[i] - b[i]) ** 2 for i in range(3)))


def _tcp_samples(raw):
    out = []
    if not isinstance(raw, (list, tuple)):
        return out
    for item in raw:
        if not isinstance(item, dict):
            continue
        position = _vec(item.get("position_world"), 3)
        if position is None:
            continue
        out.append({"gap": _gap(item.get("gap_public_calls")), "position": position})
    return out


def _quat(raw):
    values = _vec(raw, 4)
    if values is None:
        return None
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
        out.append({
            "gap": _gap(item.get("gap_public_calls")),
            "quat": _quat(item.get("quaternion_wxyz")),
            "feature": feature,
            "point": _vec(item.get("tracked_point_world"), 3),
        })
    return out


def _yaw_deg(quat):
    w, x, y, z = quat[0], quat[1], quat[2], quat[3]
    return math.degrees(math.atan2(2.0 * (x * y + w * z),
                                   1.0 - 2.0 * (y * y + z * z)))


def _quat_angle_deg(a, b):
    dot = abs(a[0] * b[0] + a[1] * b[1] + a[2] * b[2] + a[3] * b[3])
    if dot > 1.0:
        dot = 1.0
    return math.degrees(2.0 * math.acos(dot))


def _wrap180(angle):
    out = (angle + 180.0) % 360.0 - 180.0
    if out == -180.0:
        out = 180.0
    return out


def _commanded_displacement(start_gap, tcp, command):
    if command is None:
        return None, None, "no_motion_command"
    target = _vec(command.get("target_position_world"), 3)
    command_gap = _gap(command.get("gap_public_calls"))
    if target is None:
        return None, None, "no_motion_command"
    if command_gap is None:
        return None, None, "command_gap_unknown"
    if not tcp:
        return None, None, "no_tcp_sample"
    if start_gap is None:
        return None, None, "tcp_sample_outside_window"
    inside = [s for s in tcp if s["gap"] is not None and s["gap"] <= start_gap]
    if not inside:
        return None, None, "tcp_sample_outside_window"
    earlier = [s for s in inside if s["gap"] > command_gap]
    if not earlier:
        return None, None, "tcp_sample_not_before_command"
    best = min(earlier, key=lambda s: s["gap"])
    return _dist(target, best["position"]), TCP_UNCERTAINTY_M, None


def _achieved_displacement(start_gap, tcp):
    if not tcp:
        return None, None, "no_tcp_sample"
    if len(tcp) == 1:
        return None, None, "single_tcp_sample"
    if start_gap is None:
        return None, None, "tcp_samples_not_ordered"
    inside = [s for s in tcp if s["gap"] is not None and s["gap"] <= start_gap]
    gaps = [s["gap"] for s in inside]
    if len(inside) < 2 or len(set(gaps)) < 2:
        return None, None, "tcp_samples_not_ordered"
    latest = min(inside, key=lambda s: s["gap"])
    earliest = max(inside, key=lambda s: s["gap"])
    return _dist(latest["position"], earliest["position"]), TCP_UNCERTAINTY_M, None


def _displacement_ratio(commanded, achieved):
    if commanded is None:
        return None, None, "commanded_displacement_unavailable"
    if achieved is None:
        return None, None, "achieved_displacement_unavailable"
    if not commanded > 0.0:
        return None, None, "zero_commanded_displacement"
    ratio = achieved / commanded
    unc = math.sqrt((TCP_UNCERTAINTY_M / commanded) ** 2
                    + (achieved * TCP_UNCERTAINTY_M / (commanded * commanded)) ** 2)
    return ratio, unc, None


def _joint_rotation(parts):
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
    rotation = _wrap180(_yaw_deg(latest["quat"]) - _yaw_deg(earliest["quat"]))
    angle = _quat_angle_deg(earliest["quat"], latest["quat"])
    tilt = angle - abs(rotation)
    if tilt < 0.0:
        tilt = 0.0
    unc = math.sqrt((SQRT2 * PART_ORIENTATION_SIGMA_DEG) ** 2 + (0.25 * tilt) ** 2)
    return rotation, unc, None, (earliest, latest)


def _hinge_radius(parts, rotation, rotation_unc, pair):
    if not parts:
        return None, None, "no_part_sample"
    if rotation is None or pair is None:
        return None, None, "rotation_unavailable"
    earliest, latest = pair
    if earliest["point"] is None or latest["point"] is None:
        return None, None, "no_tracked_material_point"
    if earliest["feature"] is None or latest["feature"] is None:
        return None, None, "no_tracked_material_point"
    if earliest["feature"] != latest["feature"]:
        return None, None, "tracked_feature_mismatch"
    if abs(rotation) < MIN_HINGE_ROTATION_DEG:
        return None, None, "rotation_below_resolution"
    chord = _dist(latest["point"], earliest["point"])
    if chord < MIN_HINGE_CHORD_M:
        return None, None, "chord_below_resolution"
    theta = math.radians(abs(rotation))
    half = 0.5 * theta
    sin_half = math.sin(half)
    cos_half = math.cos(half)
    radius = chord / (2.0 * sin_half)
    sigma_theta = math.radians(rotation_unc) if rotation_unc is not None else 0.0
    unc = math.sqrt((TRACKED_CHORD_SIGMA_M / (2.0 * sin_half)) ** 2
                    + (chord * cos_half * sigma_theta / (4.0 * sin_half * sin_half)) ** 2)
    return radius, unc, None


def _blank():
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
    if not isinstance(inputs, dict):
        return _blank()

    start = _apertures(inputs.get("aperture_start_rad"))
    end = _apertures(inputs.get("aperture_end_rad"))
    start_gap = _gap(inputs.get("aperture_start_gap"))
    command = inputs.get("motion_command")
    if not isinstance(command, dict):
        command = None
    tcp = _tcp_samples(inputs.get("tcp_samples"))
    parts = _part_samples(inputs.get("part_samples"))

    changes = {"left": None, "right": None}
    change_uncs = {"left": None, "right": None}
    change_reasons = {"left": None, "right": None}
    for name, index in (("left", 0), ("right", 1)):
        first = start[index]
        last = end[index]
        if first is None or last is None:
            change_reasons[name] = "aperture_reading_missing"
        elif not (_in_range(first) and _in_range(last)):
            change_reasons[name] = "aperture_reading_out_of_range"
        else:
            changes[name] = last - first
            change_uncs[name] = APERTURE_UNCERTAINTY_RAD

    engagement = None
    reason = None
    if start[0] is None or start[1] is None or end[0] is None or end[1] is None:
        engagement, reason = "insufficient_evidence", "aperture_unavailable"
    elif not all(_in_range(value) for value in (start[0], start[1], end[0], end[1])):
        engagement, reason = "insufficient_evidence", "contradictory_evidence"
    elif start_gap is None or start_gap < 1:
        engagement, reason = "insufficient_evidence", "contradictory_evidence"
    elif command is None:
        engagement, reason = "insufficient_evidence", "no_motion_commanded"
    else:
        start_states = (_pad_state(start[0]), _pad_state(start[1]))
        end_states = (_pad_state(end[0]), _pad_state(end[1]))
        retracted = any(start_states[i] == DEFLECTED and end_states[i] == OPEN
                        for i in (0, 1))
        if retracted:
            engagement = "slipping"
        elif end_states == (OPEN, OPEN):
            engagement, reason = "insufficient_evidence", "no_closure_under_command"
        elif end_states == (OPEN, CLOSED) or end_states == (CLOSED, OPEN):
            engagement, reason = "insufficient_evidence", "contradictory_evidence"
        elif end_states == (CLOSED, CLOSED):
            engagement = "empty_closed"
        elif end_states == (DEFLECTED, DEFLECTED):
            engagement = "engaged_on_part"
        else:
            engagement = "one_pad_only"

    commanded, commanded_unc, commanded_reason = _commanded_displacement(
        start_gap, tcp, command)
    achieved, achieved_unc, achieved_reason = _achieved_displacement(start_gap, tcp)
    ratio, ratio_unc, ratio_reason = _displacement_ratio(commanded, achieved)
    rotation, rotation_unc, rotation_reason, pair = _joint_rotation(parts)
    radius, radius_unc, radius_reason = _hinge_radius(
        parts, rotation, rotation_unc, pair)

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
        return _blank()
