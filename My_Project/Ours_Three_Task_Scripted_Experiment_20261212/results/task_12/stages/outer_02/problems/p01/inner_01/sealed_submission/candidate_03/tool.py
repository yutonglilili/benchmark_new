import math

_CLOSED_TOL_RAD = 0.001
_OPEN_TOL_RAD = 0.0005
_APERTURE_EPS_RAD = 0.0005
_TCP_MOTION_MIN_M = 0.005
_BAR_RADIUS_MIN_M = 0.001
_BAR_RADIUS_MAX_M = 0.06

_REASON_KEYS = (
    "pad_a_aperture_rad",
    "pad_b_aperture_rad",
    "pad_a_gap_m",
    "pad_b_gap_m",
    "aperture_margin_rad",
    "aperture_margin_m",
    "pad_a_aperture_change_rad",
    "pad_b_aperture_change_rad",
    "bar_displacement_into_gap_m",
    "bar_displacement_along_gap_m",
    "tcp_motion_m",
    "obstructed_pad_count",
    "sample_time_s",
)


def _to_float(raw):
    if raw is None or isinstance(raw, bool):
        return None
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(value):
        return None
    return value


def _to_vector(raw, length):
    if not isinstance(raw, (list, tuple)) or len(raw) != length:
        return None
    values = []
    for item in raw:
        value = _to_float(item)
        if value is None:
            return None
        values.append(value)
    return values


def _to_unit_quaternion(raw):
    quaternion = _to_vector(raw, 4)
    if quaternion is None:
        return None
    norm = math.sqrt(sum(component * component for component in quaternion))
    if not math.isfinite(norm) or norm <= 0.0:
        return None
    return [component / norm for component in quaternion]


def _pose(raw):
    if not isinstance(raw, dict):
        return None
    position = _to_vector(raw.get("tcp_position_m"), 3)
    quaternion = _to_unit_quaternion(raw.get("tcp_quaternion_xyzw"))
    if position is None or quaternion is None:
        return None
    return position, quaternion


def _bar_centre(raw):
    if not isinstance(raw, dict):
        return None
    return _to_vector(raw.get("center_m"), 3)


def _valid_bar_centre(raw):
    if not isinstance(raw, dict):
        return None
    centre = _to_vector(raw.get("center_m"), 3)
    axis = _to_vector(raw.get("axis_unit"), 3)
    radius = _to_float(raw.get("radius_m"))
    if centre is None or axis is None or radius is None:
        return None
    if sum(component * component for component in axis) <= 0.0:
        return None
    if radius < _BAR_RADIUS_MIN_M or radius > _BAR_RADIUS_MAX_M:
        return None
    return centre


def _track(raw):
    if not isinstance(raw, dict):
        return ""
    value = raw.get("track_id")
    if isinstance(value, str) and value != "":
        return value
    return ""


def _strictly_inside(angle, closed, opened, closed_tol, open_tol):
    return closed + closed_tol < angle < opened - open_tol


def _rotation_columns(quaternion):
    x, y, z, w = quaternion
    base = w * w - (x * x + y * y + z * z)
    matrix = (
        (base + 2.0 * x * x, 2.0 * x * y - 2.0 * w * z, 2.0 * x * z + 2.0 * w * y),
        (2.0 * x * y + 2.0 * w * z, base + 2.0 * y * y, 2.0 * y * z - 2.0 * w * x),
        (2.0 * x * z - 2.0 * w * y, 2.0 * y * z + 2.0 * w * x, base + 2.0 * z * z),
    )
    column_x = (matrix[0][0], matrix[1][0], matrix[2][0])
    column_y = (matrix[0][1], matrix[1][1], matrix[2][1])
    return column_x, column_y


def _project(vector, axis):
    return vector[0] * axis[0] + vector[1] * axis[1] + vector[2] * axis[2]


def _select(checks):
    for condition, reason in checks:
        if condition:
            return reason
    return None


def run(inputs):
    data = inputs if isinstance(inputs, dict) else {}
    sample = data.get("sampled")
    if not isinstance(sample, dict):
        sample = {}
    previous = data.get("previous")
    if not isinstance(previous, dict):
        previous = None

    limits = data.get("pad_limits_rad")
    if not isinstance(limits, dict):
        limits = {}
    closed = _to_float(limits.get("closed_rad"))
    if closed is None:
        closed = 0.0
    opened = _to_float(limits.get("open_rad"))
    if opened is None:
        opened = 0.044
    resolution = _to_float(limits.get("aperture_resolution_rad"))
    closed_tol = max(_CLOSED_TOL_RAD, resolution if resolution is not None else 0.0)
    open_tol = max(_OPEN_TOL_RAD, resolution if resolution is not None else 0.0)

    calibration = data.get("pad_gap_calibration_m_per_rad")
    if isinstance(calibration, dict):
        k_a = _to_float(calibration.get("pad_a"))
        k_b = _to_float(calibration.get("pad_b"))
    else:
        k_a = None
        k_b = None

    angle_a = _to_float(sample.get("pad_a_angle_rad"))
    angle_b = _to_float(sample.get("pad_b_angle_rad"))
    contact_a = sample.get("pad_a_contact")
    contact_b = sample.get("pad_b_contact")
    if not isinstance(contact_a, bool):
        contact_a = None
    if not isinstance(contact_b, bool):
        contact_b = None

    reasons = {}
    for key in _REASON_KEYS:
        reasons[key] = None

    reasons["pad_a_aperture_rad"] = _select([(angle_a is None, "finger_telemetry_missing")])
    reasons["pad_b_aperture_rad"] = _select([(angle_b is None, "finger_telemetry_missing")])
    aperture_a = None if angle_a is None else angle_a - closed
    aperture_b = None if angle_b is None else angle_b - closed

    gap_reason_a = _select([
        (angle_a is None, "finger_telemetry_missing"),
        (k_a is None, "pad_gap_calibration_missing"),
    ])
    gap_reason_b = _select([
        (angle_b is None, "finger_telemetry_missing"),
        (k_b is None, "pad_gap_calibration_missing"),
    ])
    reasons["pad_a_gap_m"] = gap_reason_a
    reasons["pad_b_gap_m"] = gap_reason_b
    gap_a = None if gap_reason_a is not None else aperture_a * k_a
    gap_b = None if gap_reason_b is not None else aperture_b * k_b

    margin_reason_rad = _select([
        (angle_a is None or angle_b is None, "finger_telemetry_missing"),
    ])
    reasons["aperture_margin_rad"] = margin_reason_rad
    margin_rad = None if margin_reason_rad is not None else min(aperture_a, aperture_b)

    margin_reason_m = _select([
        (angle_a is None or angle_b is None, "finger_telemetry_missing"),
        (k_a is None or k_b is None, "pad_gap_calibration_missing"),
    ])
    reasons["aperture_margin_m"] = margin_reason_m
    margin_m = None if margin_reason_m is not None else min(aperture_a * k_a, aperture_b * k_b)

    previous_angle_a = _to_float(previous.get("pad_a_angle_rad")) if previous is not None else None
    previous_angle_b = _to_float(previous.get("pad_b_angle_rad")) if previous is not None else None

    change_reason_a = _select([
        (angle_a is None, "finger_telemetry_missing"),
        (previous_angle_a is None, "previous_finger_telemetry_missing"),
    ])
    change_reason_b = _select([
        (angle_b is None, "finger_telemetry_missing"),
        (previous_angle_b is None, "previous_finger_telemetry_missing"),
    ])
    reasons["pad_a_aperture_change_rad"] = change_reason_a
    reasons["pad_b_aperture_change_rad"] = change_reason_b
    change_a = None if change_reason_a is not None else aperture_a - (previous_angle_a - closed)
    change_b = None if change_reason_b is not None else aperture_b - (previous_angle_b - closed)

    obstructed_a = None
    obstructed_b = None
    count = None
    if angle_a is not None and angle_b is not None:
        obstructed_a = _strictly_inside(angle_a, closed, opened, closed_tol, open_tol)
        obstructed_b = _strictly_inside(angle_b, closed, opened, closed_tol, open_tol)
        count = int(obstructed_a) + int(obstructed_b)
    else:
        reasons["obstructed_pad_count"] = "finger_telemetry_missing"

    bar_now = sample.get("bar_observation")
    bar_previous = previous.get("bar_observation") if previous is not None else None
    centre_now = _valid_bar_centre(bar_now)
    centre_previous = _bar_centre(bar_previous)
    pose_now = _pose(sample)
    pose_previous = _pose(previous)

    displacement_reason = _select([
        (centre_now is None, "bar_geometry_missing"),
        (centre_previous is None, "previous_bar_observation_missing"),
        (_track(bar_now) == "" or _track(bar_now) != _track(bar_previous), "bar_correspondence_unavailable"),
        (pose_now is None, "tcp_pose_missing"),
        (pose_previous is None, "previous_tcp_pose_missing"),
    ])
    reasons["bar_displacement_into_gap_m"] = displacement_reason
    reasons["bar_displacement_along_gap_m"] = displacement_reason

    into = None
    along = None
    if displacement_reason is None:
        local_x, local_y = _rotation_columns(pose_now[1])
        relative = (
            centre_now[0] - centre_previous[0] - (pose_now[0][0] - pose_previous[0][0]),
            centre_now[1] - centre_previous[1] - (pose_now[0][1] - pose_previous[0][1]),
            centre_now[2] - centre_previous[2] - (pose_now[0][2] - pose_previous[0][2]),
        )
        into = _project(relative, local_y)
        along = _project(relative, local_x)

    motion_reason = _select([
        (pose_now is None, "tcp_pose_missing"),
        (pose_previous is None, "previous_tcp_pose_missing"),
    ])
    reasons["tcp_motion_m"] = motion_reason
    motion = None
    if motion_reason is None:
        motion = math.sqrt(
            (pose_now[0][0] - pose_previous[0][0]) ** 2
            + (pose_now[0][1] - pose_previous[0][1]) ** 2
            + (pose_now[0][2] - pose_previous[0][2]) ** 2
        )

    timestamp = _to_float(sample.get("timestamp_s"))
    if timestamp is None:
        reasons["sample_time_s"] = "timestamp_missing"

    classification = None
    classification_reason = None
    if angle_a is None or angle_b is None:
        classification = "unknown"
        classification_reason = "finger_telemetry_missing"
    elif count == 0:
        classification = "empty"
    elif contact_a is None or contact_b is None:
        classification = "unknown"
        classification_reason = "contact_telemetry_missing"
    elif centre_now is None:
        classification = "unknown"
        classification_reason = "bar_geometry_missing"
    elif count == 2 and contact_a and contact_b:
        classification = "engaged"
    else:
        sliding = False
        if previous is not None and motion is not None and motion >= _TCP_MOTION_MIN_M:
            previous_obstructed_a = (
                previous_angle_a is not None
                and _strictly_inside(previous_angle_a, closed, opened, closed_tol, open_tol)
            )
            previous_obstructed_b = (
                previous_angle_b is not None
                and _strictly_inside(previous_angle_b, closed, opened, closed_tol, open_tol)
            )
            prior_contact_a = previous.get("pad_a_contact")
            prior_contact_b = previous.get("pad_b_contact")
            if (
                previous_obstructed_a
                and previous_obstructed_b
                and prior_contact_a is True
                and prior_contact_b is True
            ):
                dropped_a = change_a is not None and change_a <= -_APERTURE_EPS_RAD
                dropped_b = change_b is not None and change_b <= -_APERTURE_EPS_RAD
                sliding = dropped_a or dropped_b
        if sliding:
            classification = "sliding_out"
        elif count == 1 and (
            (obstructed_a and contact_a is True) or (obstructed_b and contact_b is True)
        ):
            classification = "one_pad"
        else:
            classification = "empty"

    return {
        "classification": classification,
        "classification_reason": classification_reason,
        "pad_a_aperture_rad": aperture_a,
        "pad_b_aperture_rad": aperture_b,
        "pad_a_gap_m": gap_a,
        "pad_b_gap_m": gap_b,
        "aperture_margin_rad": margin_rad,
        "aperture_margin_m": margin_m,
        "bar_displacement_into_gap_m": into,
        "bar_displacement_along_gap_m": along,
        "tcp_motion_m": motion,
        "pad_a_aperture_change_rad": change_a,
        "pad_b_aperture_change_rad": change_b,
        "obstructed_pad_count": count,
        "sample_time_s": timestamp,
        "unavailable_reason": reasons,
    }
