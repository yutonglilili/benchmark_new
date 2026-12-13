import math

CLOSED_TOL_RAD = 0.001
OPEN_TOL_RAD = 0.0005
SLIDING_APERTURE_EPS_RAD = 0.0005
SLIDING_TCP_MOTION_M = 0.005
BAR_RADIUS_MIN_M = 0.001
BAR_RADIUS_MAX_M = 0.06

_REASON_FIELDS = (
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


def _finite_number(value):
    if value is None or isinstance(value, bool):
        return None
    if not isinstance(value, (int, float)):
        return None
    number = float(value)
    if not math.isfinite(number):
        return None
    return number


def _finite_vector(value, length):
    if not isinstance(value, (list, tuple)) or len(value) != length:
        return None
    numbers = []
    for item in value:
        number = _finite_number(item)
        if number is None:
            return None
        numbers.append(number)
    return tuple(numbers)


def _unit_quaternion(value):
    quaternion = _finite_vector(value, 4)
    if quaternion is None:
        return None
    norm = math.sqrt(
        quaternion[0] * quaternion[0]
        + quaternion[1] * quaternion[1]
        + quaternion[2] * quaternion[2]
        + quaternion[3] * quaternion[3]
    )
    if not math.isfinite(norm) or norm <= 0.0:
        return None
    return (
        quaternion[0] / norm,
        quaternion[1] / norm,
        quaternion[2] / norm,
        quaternion[3] / norm,
    )


def _tcp_pose(sample):
    if not isinstance(sample, dict):
        return None
    position = _finite_vector(sample.get("tcp_position_m"), 3)
    orientation = _unit_quaternion(sample.get("tcp_quaternion_xyzw"))
    if position is None or orientation is None:
        return None
    return position, orientation


def _valid_bar_center(observation):
    if not isinstance(observation, dict):
        return None
    center = _finite_vector(observation.get("center_m"), 3)
    axis = _finite_vector(observation.get("axis_unit"), 3)
    radius = _finite_number(observation.get("radius_m"))
    if center is None or axis is None or radius is None:
        return None
    if axis[0] * axis[0] + axis[1] * axis[1] + axis[2] * axis[2] <= 0.0:
        return None
    if radius < BAR_RADIUS_MIN_M or radius > BAR_RADIUS_MAX_M:
        return None
    return center


def _bar_center(observation):
    if not isinstance(observation, dict):
        return None
    return _finite_vector(observation.get("center_m"), 3)


def _track_id(observation):
    if not isinstance(observation, dict):
        return None
    value = observation.get("track_id")
    if isinstance(value, str) and value != "":
        return value
    return None


def _obstructed(angle, closed, opened, closed_tol, open_tol):
    return angle > closed + closed_tol and angle < opened - open_tol


def _rotation_columns(quaternion):
    x, y, z, w = quaternion
    column_x = (
        1.0 - 2.0 * (y * y + z * z),
        2.0 * (x * y + z * w),
        2.0 * (x * z - y * w),
    )
    column_y = (
        2.0 * (x * y - z * w),
        1.0 - 2.0 * (x * x + z * z),
        2.0 * (y * z + x * w),
    )
    return column_x, column_y


def _dot(left, right):
    return left[0] * right[0] + left[1] * right[1] + left[2] * right[2]


def run(inputs):
    payload = inputs if isinstance(inputs, dict) else {}
    sample = payload.get("sampled")
    if not isinstance(sample, dict):
        sample = {}
    previous = payload.get("previous")
    if not isinstance(previous, dict):
        previous = None

    limits = payload.get("pad_limits_rad")
    if not isinstance(limits, dict):
        limits = {}
    closed = _finite_number(limits.get("closed_rad"))
    if closed is None:
        closed = 0.0
    opened = _finite_number(limits.get("open_rad"))
    if opened is None:
        opened = 0.044
    resolution = _finite_number(limits.get("aperture_resolution_rad"))
    closed_tol = max(CLOSED_TOL_RAD, resolution if resolution is not None else 0.0)
    open_tol = max(OPEN_TOL_RAD, resolution if resolution is not None else 0.0)

    calibration = payload.get("pad_gap_calibration_m_per_rad")
    if isinstance(calibration, dict):
        k_a = _finite_number(calibration.get("pad_a"))
        k_b = _finite_number(calibration.get("pad_b"))
    else:
        k_a = None
        k_b = None

    angle_a = _finite_number(sample.get("pad_a_angle_rad"))
    angle_b = _finite_number(sample.get("pad_b_angle_rad"))
    contact_a = sample.get("pad_a_contact")
    contact_b = sample.get("pad_b_contact")
    if not isinstance(contact_a, bool):
        contact_a = None
    if not isinstance(contact_b, bool):
        contact_b = None

    reasons = {field: None for field in _REASON_FIELDS}

    aperture_a = None
    if angle_a is None:
        reasons["pad_a_aperture_rad"] = "finger_telemetry_missing"
    else:
        aperture_a = angle_a - closed

    aperture_b = None
    if angle_b is None:
        reasons["pad_b_aperture_rad"] = "finger_telemetry_missing"
    else:
        aperture_b = angle_b - closed

    gap_a = None
    if angle_a is None:
        reasons["pad_a_gap_m"] = "finger_telemetry_missing"
    elif k_a is None:
        reasons["pad_a_gap_m"] = "pad_gap_calibration_missing"
    else:
        gap_a = aperture_a * k_a

    gap_b = None
    if angle_b is None:
        reasons["pad_b_gap_m"] = "finger_telemetry_missing"
    elif k_b is None:
        reasons["pad_b_gap_m"] = "pad_gap_calibration_missing"
    else:
        gap_b = aperture_b * k_b

    margin_rad = None
    if angle_a is None or angle_b is None:
        reasons["aperture_margin_rad"] = "finger_telemetry_missing"
    else:
        margin_rad = min(aperture_a, aperture_b)

    margin_m = None
    if angle_a is None or angle_b is None:
        reasons["aperture_margin_m"] = "finger_telemetry_missing"
    elif k_a is None or k_b is None:
        reasons["aperture_margin_m"] = "pad_gap_calibration_missing"
    else:
        margin_m = min(aperture_a * k_a, aperture_b * k_b)

    previous_angle_a = _finite_number(previous.get("pad_a_angle_rad")) if previous is not None else None
    previous_angle_b = _finite_number(previous.get("pad_b_angle_rad")) if previous is not None else None

    change_a = None
    if angle_a is None:
        reasons["pad_a_aperture_change_rad"] = "finger_telemetry_missing"
    elif previous_angle_a is None:
        reasons["pad_a_aperture_change_rad"] = "previous_finger_telemetry_missing"
    else:
        change_a = aperture_a - (previous_angle_a - closed)

    change_b = None
    if angle_b is None:
        reasons["pad_b_aperture_change_rad"] = "finger_telemetry_missing"
    elif previous_angle_b is None:
        reasons["pad_b_aperture_change_rad"] = "previous_finger_telemetry_missing"
    else:
        change_b = aperture_b - (previous_angle_b - closed)

    obstructed_a = None
    obstructed_b = None
    obstructed_count = None
    if angle_a is None or angle_b is None:
        reasons["obstructed_pad_count"] = "finger_telemetry_missing"
    else:
        obstructed_a = _obstructed(angle_a, closed, opened, closed_tol, open_tol)
        obstructed_b = _obstructed(angle_b, closed, opened, closed_tol, open_tol)
        obstructed_count = int(obstructed_a) + int(obstructed_b)

    bar_now = sample.get("bar_observation")
    bar_previous = previous.get("bar_observation") if previous is not None else None
    current_bar_center = _valid_bar_center(bar_now)
    previous_bar_center = _bar_center(bar_previous)
    current_pose = _tcp_pose(sample)
    previous_pose = _tcp_pose(previous)

    displacement_into = None
    displacement_along = None
    if current_bar_center is None:
        displacement_reason = "bar_geometry_missing"
    elif previous_bar_center is None:
        displacement_reason = "previous_bar_observation_missing"
    elif _track_id(bar_now) is None or _track_id(bar_now) != _track_id(bar_previous):
        displacement_reason = "bar_correspondence_unavailable"
    elif current_pose is None:
        displacement_reason = "tcp_pose_missing"
    elif previous_pose is None:
        displacement_reason = "previous_tcp_pose_missing"
    else:
        displacement_reason = None
        axis_x, axis_y = _rotation_columns(current_pose[1])
        relative = tuple(
            (current_bar_center[index] - previous_bar_center[index])
            - (current_pose[0][index] - previous_pose[0][index])
            for index in range(3)
        )
        displacement_into = _dot(relative, axis_y)
        displacement_along = _dot(relative, axis_x)
    reasons["bar_displacement_into_gap_m"] = displacement_reason
    reasons["bar_displacement_along_gap_m"] = displacement_reason

    motion = None
    if current_pose is None:
        reasons["tcp_motion_m"] = "tcp_pose_missing"
    elif previous_pose is None:
        reasons["tcp_motion_m"] = "previous_tcp_pose_missing"
    else:
        motion = math.sqrt(
            (current_pose[0][0] - previous_pose[0][0]) ** 2
            + (current_pose[0][1] - previous_pose[0][1]) ** 2
            + (current_pose[0][2] - previous_pose[0][2]) ** 2
        )

    timestamp = _finite_number(sample.get("timestamp_s"))
    if timestamp is None:
        reasons["sample_time_s"] = "timestamp_missing"

    classification = None
    classification_reason = None
    if angle_a is None or angle_b is None:
        classification = "unknown"
        classification_reason = "finger_telemetry_missing"
    elif obstructed_count == 0:
        classification = "empty"
    elif contact_a is None or contact_b is None:
        classification = "unknown"
        classification_reason = "contact_telemetry_missing"
    elif current_bar_center is None:
        classification = "unknown"
        classification_reason = "bar_geometry_missing"
    elif obstructed_count == 2 and contact_a and contact_b:
        classification = "engaged"
    else:
        sliding = False
        if previous is not None and motion is not None and motion >= SLIDING_TCP_MOTION_M:
            previous_obstructed_a = (
                previous_angle_a is not None
                and _obstructed(previous_angle_a, closed, opened, closed_tol, open_tol)
            )
            previous_obstructed_b = (
                previous_angle_b is not None
                and _obstructed(previous_angle_b, closed, opened, closed_tol, open_tol)
            )
            previous_contact_a = previous.get("pad_a_contact")
            previous_contact_b = previous.get("pad_b_contact")
            if (
                previous_obstructed_a
                and previous_obstructed_b
                and previous_contact_a is True
                and previous_contact_b is True
            ):
                fell_a = change_a is not None and change_a <= -SLIDING_APERTURE_EPS_RAD
                fell_b = change_b is not None and change_b <= -SLIDING_APERTURE_EPS_RAD
                sliding = fell_a or fell_b
        if sliding:
            classification = "sliding_out"
        elif obstructed_count == 1 and (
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
        "bar_displacement_into_gap_m": displacement_into,
        "bar_displacement_along_gap_m": displacement_along,
        "tcp_motion_m": motion,
        "pad_a_aperture_change_rad": change_a,
        "pad_b_aperture_change_rad": change_b,
        "obstructed_pad_count": obstructed_count,
        "sample_time_s": timestamp,
        "unavailable_reason": reasons,
    }
