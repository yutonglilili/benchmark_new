import math

APERTURE_LIMIT_M = 0.100
CLAMP_INSET_M = 0.004
HOLD_THRESHOLD_M = 0.030
NO_CHANGE_M = 0.003
NO_CHANGE_DEG = 2.0
DEFAULT_LIFT_M = 0.10
LIFT_TOL_M = 1e-9
DEFAULT_BOUNDS = (0.0, 0.46)

FAILURE_CLASSES = (
    "pregrasp_trajectory_infeasible",
    "approach_blocked",
    "closed_empty",
    "closed_then_lost_in_lift",
    "unknown",
)


# (dz_m along world +Z, pregrasp standoff increase m, closing-axis rotation deg)
CORRECTION_TABLE = {
    "pregrasp_trajectory_infeasible": (0.0, 0.040, 0.0),
    "approach_blocked": (0.020, 0.020, 0.0),
    "closed_empty": (-0.015, 0.0, 0.0),
    "closed_then_lost_in_lift": (-0.010, 0.0, 45.0),
    "unknown": None,
}


def _finite(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    if math.isinf(out) or math.isnan(out):
        return None
    return out


def _xyz(value):
    if type(value) not in (list, tuple) and not isinstance(value, (list, tuple)):
        return None
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        return None
    out = []
    for item in value:
        num = _finite(item)
        if num is None:
            return None
        out.append(num)
    return out


def _xyzw(value):
    if not isinstance(value, (list, tuple)) or len(value) != 4:
        return None
    out = []
    for item in value:
        num = _finite(item)
        if num is None:
            return None
        out.append(num)
    return out


def _read_pose(value):
    if not isinstance(value, dict):
        return None
    position = _xyz(value.get("position_m"))
    quaternion = _xyzw(value.get("quaternion_xyzw"))
    if position is None or quaternion is None:
        return None
    return position, quaternion


def _classify(attempt):
    """R1..R6, first match wins; a null flag is never read as false."""
    got_pregrasp = attempt.get("pregrasp_reached")
    got_grasp = attempt.get("grasp_reached")
    at_grasp = attempt.get("contact_mode_at_grasp")
    after_lift = attempt.get("contact_mode_after_lift")
    retained = attempt.get("object_retained")

    if got_pregrasp is False:
        return "pregrasp_trajectory_infeasible", "pregrasp_not_reached"
    if got_pregrasp is True and got_grasp is False:
        return "approach_blocked", "grasp_not_reached_after_pregrasp"
    if got_grasp is True and at_grasp == "none":
        lost_evidence = after_lift is None or after_lift == "none"
        if lost_evidence and retained is not True:
            return "closed_empty", "no_contact_at_close"
    if got_grasp is True and at_grasp in ("unilateral", "bilateral"):
        if retained is False or after_lift is None or after_lift == "none":
            return "closed_then_lost_in_lift", "contact_lost_during_lift"
    if retained is True and after_lift in ("unilateral", "bilateral"):
        return "unknown", "successful_attempt_reported"
    return "unknown", "phase_evidence_missing"


def _linear_percentile(sorted_values, percent):
    """numpy 'linear' percentile for an already ascending list."""
    count = len(sorted_values)
    if count <= 0:
        return None
    if count == 1:
        return sorted_values[0]
    position = (count - 1) * (percent / 100.0)
    lower = int(math.floor(position))
    upper = lower + 1
    if upper > count - 1:
        upper = count - 1
    weight = position - lower
    a = sorted_values[lower]
    b = sorted_values[upper]
    if weight < 0.5:
        return a + (b - a) * weight
    return b - (b - a) * (1.0 - weight)


def _height_window(points):
    if not isinstance(points, (list, tuple)):
        return None
    zs = []
    for point in points:
        triple = _xyz(point)
        if triple is not None:
            zs.append(triple[2])
    if len(zs) < 3:
        return None
    zs.sort()
    low = _linear_percentile(zs, 5.0) + CLAMP_INSET_M
    high = _linear_percentile(zs, 98.0) - CLAMP_INSET_M
    if low > high:
        return None
    return low, high


def _quaternion_about_tcp_x(quaternion, degrees):
    """Unit-quaternion XYZW rotation of the pose by `degrees` about its own TCP +X column."""
    qx, qy, qz, qw = [float(v) for v in quaternion]
    length = math.sqrt(qx * qx + qy * qy + qz * qz + qw * qw)
    if not math.isfinite(length) or length <= 0.0:
        return [qx, qy, qz, qw]
    qx, qy, qz, qw = qx / length, qy / length, qz / length, qw / length

    ax = 1.0 - 2.0 * (qy * qy + qz * qz)
    ay = 2.0 * (qx * qy + qw * qz)
    az = 2.0 * (qx * qz - qw * qy)

    half_rad = 0.5 * float(degrees) * math.pi / 180.0
    sin_half = math.sin(half_rad)
    cos_half = math.cos(half_rad)
    rx, ry, rz, rw = ax * sin_half, ay * sin_half, az * sin_half, cos_half

    # Hamilton product r * q, both in XYZW order.
    nx = rw * qx + rx * qw + ry * qz - rz * qy
    ny = rw * qy - rx * qz + ry * qw + rz * qx
    nz = rw * qz + rx * qy - ry * qx + rz * qw
    nw = rw * qw - rx * qx - ry * qy - rz * qz

    scale = math.sqrt(nx * nx + ny * ny + nz * nz + nw * nw)
    if not math.isfinite(scale) or scale <= 0.0:
        return [qx, qy, qz, qw]
    return [nx / scale, ny / scale, nz / scale, nw / scale]


def _bounds_pair(raw):
    if isinstance(raw, (list, tuple)) and len(raw) == 2:
        low = _finite(raw[0])
        high = _finite(raw[1])
        if low is not None and high is not None and low <= high:
            return low, high
    return DEFAULT_BOUNDS


def _retention(calibration, failure_class, lift_m):
    comparable = []
    for entry in calibration:
        if isinstance(entry, dict) and entry.get("failure_class") == failure_class:
            comparable.append(entry)

    used = []
    for entry in comparable:
        rise = _finite(entry.get("lift_rise_m"))
        distance = _finite(entry.get("lift_distance_m"))
        if rise is not None and distance is not None and distance > 0.0:
            used.append((rise, distance, _finite(entry.get("lift_rise_sigma_m"))))

    margin = None
    sigma = None
    margin_reason = None
    sigma_reason = None

    rise_missing = any(_finite(entry.get("lift_rise_m")) is None for entry in comparable)
    lift_bad = any(
        _finite(entry.get("lift_distance_m")) is None
        or _finite(entry.get("lift_distance_m")) <= 0.0
        for entry in comparable
    )

    if not comparable:
        margin_reason = "no_comparable_calibration_attempt"
        sigma_reason = "no_comparable_calibration_attempt"
    elif rise_missing:
        margin_reason = "calibration_rise_missing"
        sigma_reason = "calibration_rise_missing"
    elif lift_bad:
        margin_reason = "calibration_lift_not_positive"
        sigma_reason = "calibration_lift_not_positive"
    else:
        margins = []
        sigmas = []
        for rise, distance, uncertainty in used:
            rescaled_rise = rise * (lift_m / distance)
            margins.append(rescaled_rise - HOLD_THRESHOLD_M)
            sigmas.append(None if uncertainty is None else abs(uncertainty) * (lift_m / distance))
        margin = sum(margins) / float(len(margins))
        if any(value is None for value in sigmas):
            sigma_reason = "calibration_sigma_missing"
        elif len(used) == 1:
            sigma_reason = "single_calibration_attempt"
        else:
            sigma = math.sqrt(sum(value * value for value in sigmas)) / float(len(sigmas))

    modes = []
    for entry in calibration:
        if not isinstance(entry, dict):
            continue
        name = entry.get("failure_class")
        if name in FAILURE_CLASSES and name not in modes:
            modes.append(name)
    modes.sort()

    return margin, sigma, margin_reason, sigma_reason, len(used), modes


def run(inputs):
    if not isinstance(inputs, dict):
        inputs = {}
    attempt = inputs.get("attempt")
    if not isinstance(attempt, dict):
        attempt = {}
    candidate = inputs.get("candidate")
    if not isinstance(candidate, dict):
        candidate = {}
    calibration = inputs.get("calibration")
    if not isinstance(calibration, list):
        calibration = []

    lift_m = _finite(inputs.get("commanded_lift_m"))
    if lift_m is None or lift_m <= 0.0:
        lift_m = DEFAULT_LIFT_M

    failure_class, classification_reason = _classify(attempt)

    grip_width = _finite(candidate.get("grip_width_m"))
    if grip_width is None or grip_width <= 0.0:
        aperture_check = "not_evaluated"
    elif grip_width > APERTURE_LIMIT_M:
        aperture_check = "exceeded"
    else:
        aperture_check = "within"

    table = CORRECTION_TABLE.get(failure_class)
    if table is None:
        req_dz, req_standoff, req_rot = None, None, None
    else:
        req_dz, req_standoff, req_rot = table
        if failure_class == "closed_then_lost_in_lift":
            req_rot = 45.0 if attempt.get("contact_mode_at_grasp") == "unilateral" else 0.0

    pregrasp_pose = _read_pose(candidate.get("pregrasp_pose"))
    grasp_pose = _read_pose(candidate.get("grasp_pose"))

    rejection = None
    dz_applied = None
    z_grasp = None
    window = None

    if aperture_check == "exceeded":
        rejection = "grip_width_exceeds_aperture"

    if rejection is None and (pregrasp_pose is None or grasp_pose is None):
        rejection = "attempted_pose_unavailable"

    if rejection is None:
        pre = pregrasp_pose[0]
        gr = grasp_pose[0]
        span = math.sqrt((pre[0] - gr[0]) ** 2 + (pre[1] - gr[1]) ** 2 + (pre[2] - gr[2]) ** 2)
        if span <= 1e-9:
            rejection = "malformed_candidate"

    if rejection is None and failure_class == "unknown":
        rejection = "no_correction_for_class"

    if rejection is None and req_dz != 0.0:
        window = _height_window(inputs.get("object_points_m"))
        if window is None:
            rejection = "object_extent_unavailable"

    if rejection is None:
        z_grasp = grasp_pose[0][2]
        dz_applied = 0.0
        if req_dz != 0.0:
            wanted = z_grasp + req_dz
            if wanted < window[0]:
                wanted = window[0]
            elif wanted > window[1]:
                wanted = window[1]
            dz_applied = wanted - z_grasp
        unchanged = (
            abs(dz_applied) < NO_CHANGE_M
            and req_standoff < NO_CHANGE_M
            and req_rot < NO_CHANGE_DEG
        )
        if unchanged:
            rejection = "failed_class_repeated_unchanged"

    tcp_pose = _read_pose(inputs.get("current_tcp"))
    z_tcp = tcp_pose[0][2] if tcp_pose is not None else None

    travel_m = _finite(inputs.get("joint4_travel_remaining_m"))
    bound_low, bound_high = _bounds_pair(inputs.get("joint4_bounds_m"))
    travel_evaluable = (
        travel_m is not None and bound_low <= travel_m <= bound_high
    )

    target_z = None
    if rejection is None or rejection == "joint4_travel_exceeded":
        target_z = z_grasp + dz_applied

    rise = None
    if target_z is not None and z_tcp is not None:
        rise = target_z + lift_m - z_tcp

    if rejection is None and travel_evaluable and rise is not None and rise > travel_m + LIFT_TOL_M:
        rejection = "joint4_travel_exceeded"

    corrected_pregrasp = None
    corrected_grasp = None
    offset_world_z = None
    offset_standoff = None
    offset_rotation = None

    if rejection is None:
        offset_world_z = float(dz_applied)
        offset_standoff = float(req_standoff)
        offset_rotation = float(req_rot)

        pre = pregrasp_pose[0]
        gr = grasp_pose[0]

        grasp_position = [gr[0], gr[1], gr[2] + dz_applied]
        pregrasp_position = [pre[0], pre[1], pre[2] + dz_applied]

        if req_standoff != 0.0:
            delta = [pre[0] - gr[0], pre[1] - gr[1], pre[2] - gr[2]]
            length = math.sqrt(delta[0] ** 2 + delta[1] ** 2 + delta[2] ** 2)
            for axis in range(3):
                pregrasp_position[axis] += req_standoff * (delta[axis] / length)

        corrected_pregrasp = {
            "position_m": [float(v) for v in pregrasp_position],
            "quaternion_xyzw": _quaternion_about_tcp_x(pregrasp_pose[1], req_rot),
        }
        corrected_grasp = {
            "position_m": [float(v) for v in grasp_position],
            "quaternion_xyzw": _quaternion_about_tcp_x(grasp_pose[1], req_rot),
        }

    if rise is None or not travel_evaluable:
        joint4_status = "not_evaluated"
    elif rise > travel_m + LIFT_TOL_M:
        joint4_status = "exceeded"
    else:
        joint4_status = "within"

    if target_z is None:
        rise_reason = "no_target_grasp"
    elif z_tcp is None:
        rise_reason = "current_tcp_unavailable"
    else:
        rise_reason = None

    margin, sigma, margin_reason, sigma_reason, used_count, modes = _retention(
        calibration, failure_class, lift_m
    )

    return {
        "failure_class": failure_class,
        "classification_reason": classification_reason,
        "candidate_index": inputs.get("candidate_index"),
        "aperture_check": aperture_check,
        "correction_status": "refused" if rejection is not None else "applied",
        "rejection_reason": rejection,
        "offset_world_z_m": offset_world_z,
        "pregrasp_standoff_increase_m": offset_standoff,
        "closing_axis_rotation_deg": offset_rotation,
        "corrected_pregrasp": corrected_pregrasp,
        "corrected_grasp": corrected_grasp,
        "joint4": {
            "required_joint4_rise_m": rise,
            "travel_remaining_m": travel_m,
            "status": joint4_status,
        },
        "retention_margin_m": margin,
        "retention_margin_sigma_m": sigma,
        "calibration_n": used_count,
        "calibration_failure_modes": modes,
        "unavailable_reason": {
            "retention_margin_m": margin_reason,
            "retention_margin_sigma_m": sigma_reason,
            "required_joint4_rise_m": rise_reason,
        },
    }
