import math

_TOL_CLOSED = 0.001
_TOL_OPEN = 0.0005
_DROP_EPS = 0.0005
_MIN_MOTION = 0.005
_RADIUS_MIN = 0.001
_RADIUS_MAX = 0.06

_FIELDS = (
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


def _number(raw):
    if raw is None or isinstance(raw, bool):
        return None
    if not isinstance(raw, (int, float)):
        return None
    value = float(raw)
    if not math.isfinite(value):
        return None
    return value


def _vec(raw, size):
    if not isinstance(raw, (list, tuple)) or len(raw) != size:
        return None
    values = []
    for item in raw:
        value = _number(item)
        if value is None:
            return None
        values.append(value)
    return tuple(values)


def _quat(raw):
    values = _vec(raw, 4)
    if values is None:
        return None
    norm = math.sqrt(
        values[0] * values[0]
        + values[1] * values[1]
        + values[2] * values[2]
        + values[3] * values[3]
    )
    if not math.isfinite(norm) or norm <= 0.0:
        return None
    return (values[0] / norm, values[1] / norm, values[2] / norm, values[3] / norm)


def _blank():
    return {
        "angle_a": None,
        "angle_b": None,
        "contact_a": None,
        "contact_b": None,
        "position": None,
        "quaternion": None,
        "timestamp": None,
        "bar": None,
    }


def _record(raw):
    if not isinstance(raw, dict):
        return None
    record = _blank()
    record["angle_a"] = _number(raw.get("pad_a_angle_rad"))
    record["angle_b"] = _number(raw.get("pad_b_angle_rad"))
    raw_contact_a = raw.get("pad_a_contact")
    raw_contact_b = raw.get("pad_b_contact")
    record["contact_a"] = raw_contact_a if isinstance(raw_contact_a, bool) else None
    record["contact_b"] = raw_contact_b if isinstance(raw_contact_b, bool) else None
    record["position"] = _vec(raw.get("tcp_position_m"), 3)
    record["quaternion"] = _quat(raw.get("tcp_quaternion_xyzw"))
    record["timestamp"] = _number(raw.get("timestamp_s"))
    record["bar"] = raw.get("bar_observation")
    return record


def _pose(record):
    if record is None:
        return None
    if record["position"] is None or record["quaternion"] is None:
        return None
    return record["position"], record["quaternion"]


def _rotate(quaternion, vector):
    x, y, z, w = quaternion
    vx, vy, vz = vector
    tx = 2.0 * (y * vz - z * vy)
    ty = 2.0 * (z * vx - x * vz)
    tz = 2.0 * (x * vy - y * vx)
    return (
        vx + w * tx + (y * tz - z * ty),
        vy + w * ty + (z * tx - x * tz),
        vz + w * tz + (x * ty - y * tx),
    )


def _bar_centre(observation):
    if not isinstance(observation, dict):
        return None
    return _vec(observation.get("center_m"), 3)


def _valid_bar(observation):
    if not isinstance(observation, dict):
        return None
    centre = _vec(observation.get("center_m"), 3)
    axis = _vec(observation.get("axis_unit"), 3)
    radius = _number(observation.get("radius_m"))
    if centre is None or axis is None or radius is None:
        return None
    if axis[0] * axis[0] + axis[1] * axis[1] + axis[2] * axis[2] <= 0.0:
        return None
    if radius < _RADIUS_MIN or radius > _RADIUS_MAX:
        return None
    return centre


def _track(observation):
    if not isinstance(observation, dict):
        return None
    value = observation.get("track_id")
    if isinstance(value, str) and value != "":
        return value
    return None


def _inside(angle, closed, opened, closed_tol, open_tol):
    return angle > closed + closed_tol and angle < opened - open_tol


def run(inputs):
    data = inputs if isinstance(inputs, dict) else {}
    current = _record(data.get("sampled"))
    if current is None:
        current = _blank()
    previous = _record(data.get("previous"))

    limits = data.get("pad_limits_rad")
    if not isinstance(limits, dict):
        limits = {}
    closed = _number(limits.get("closed_rad"))
    if closed is None:
        closed = 0.0
    opened = _number(limits.get("open_rad"))
    if opened is None:
        opened = 0.044
    resolution = _number(limits.get("aperture_resolution_rad"))
    closed_tol = max(_TOL_CLOSED, resolution if resolution is not None else 0.0)
    open_tol = max(_TOL_OPEN, resolution if resolution is not None else 0.0)

    calibration = data.get("pad_gap_calibration_m_per_rad")
    if isinstance(calibration, dict):
        k_a = _number(calibration.get("pad_a"))
        k_b = _number(calibration.get("pad_b"))
    else:
        k_a = None
        k_b = None

    reasons = {}
    for name in _FIELDS:
        reasons[name] = None

    aperture_a = None
    if current["angle_a"] is not None:
        aperture_a = current["angle_a"] - closed
    else:
        reasons["pad_a_aperture_rad"] = "finger_telemetry_missing"

    aperture_b = None
    if current["angle_b"] is not None:
        aperture_b = current["angle_b"] - closed
    else:
        reasons["pad_b_aperture_rad"] = "finger_telemetry_missing"

    gap_a = None
    if current["angle_a"] is None:
        reasons["pad_a_gap_m"] = "finger_telemetry_missing"
    elif k_a is None:
        reasons["pad_a_gap_m"] = "pad_gap_calibration_missing"
    else:
        gap_a = aperture_a * k_a

    gap_b = None
    if current["angle_b"] is None:
        reasons["pad_b_gap_m"] = "finger_telemetry_missing"
    elif k_b is None:
        reasons["pad_b_gap_m"] = "pad_gap_calibration_missing"
    else:
        gap_b = aperture_b * k_b

    margin_rad = None
    if current["angle_a"] is None or current["angle_b"] is None:
        reasons["aperture_margin_rad"] = "finger_telemetry_missing"
    else:
        margin_rad = min(aperture_a, aperture_b)

    margin_m = None
    if current["angle_a"] is None or current["angle_b"] is None:
        reasons["aperture_margin_m"] = "finger_telemetry_missing"
    elif k_a is None or k_b is None:
        reasons["aperture_margin_m"] = "pad_gap_calibration_missing"
    else:
        margin_m = min(aperture_a * k_a, aperture_b * k_b)

    previous_angle_a = previous["angle_a"] if previous is not None else None
    previous_angle_b = previous["angle_b"] if previous is not None else None

    change_a = None
    if current["angle_a"] is None:
        reasons["pad_a_aperture_change_rad"] = "finger_telemetry_missing"
    elif previous_angle_a is None:
        reasons["pad_a_aperture_change_rad"] = "previous_finger_telemetry_missing"
    else:
        change_a = aperture_a - (previous_angle_a - closed)

    change_b = None
    if current["angle_b"] is None:
        reasons["pad_b_aperture_change_rad"] = "finger_telemetry_missing"
    elif previous_angle_b is None:
        reasons["pad_b_aperture_change_rad"] = "previous_finger_telemetry_missing"
    else:
        change_b = aperture_b - (previous_angle_b - closed)

    obstructed_a = None
    obstructed_b = None
    count = None
    if current["angle_a"] is None or current["angle_b"] is None:
        reasons["obstructed_pad_count"] = "finger_telemetry_missing"
    else:
        obstructed_a = _inside(current["angle_a"], closed, opened, closed_tol, open_tol)
        obstructed_b = _inside(current["angle_b"], closed, opened, closed_tol, open_tol)
        count = int(obstructed_a) + int(obstructed_b)

    bar_now = current["bar"]
    bar_previous = previous["bar"] if previous is not None else None
    centre_now = _valid_bar(bar_now)
    centre_previous = _bar_centre(bar_previous)
    pose_now = _pose(current)
    pose_previous = _pose(previous)

    into = None
    along = None
    if centre_now is None:
        displacement_reason = "bar_geometry_missing"
    elif centre_previous is None:
        displacement_reason = "previous_bar_observation_missing"
    elif _track(bar_now) is None or _track(bar_now) != _track(bar_previous):
        displacement_reason = "bar_correspondence_unavailable"
    elif pose_now is None:
        displacement_reason = "tcp_pose_missing"
    elif pose_previous is None:
        displacement_reason = "previous_tcp_pose_missing"
    else:
        displacement_reason = None
        local_x = _rotate(pose_now[1], (1.0, 0.0, 0.0))
        local_y = _rotate(pose_now[1], (0.0, 1.0, 0.0))
        relative = (
            centre_now[0] - centre_previous[0] - (pose_now[0][0] - pose_previous[0][0]),
            centre_now[1] - centre_previous[1] - (pose_now[0][1] - pose_previous[0][1]),
            centre_now[2] - centre_previous[2] - (pose_now[0][2] - pose_previous[0][2]),
        )
        into = relative[0] * local_y[0] + relative[1] * local_y[1] + relative[2] * local_y[2]
        along = relative[0] * local_x[0] + relative[1] * local_x[1] + relative[2] * local_x[2]
    reasons["bar_displacement_into_gap_m"] = displacement_reason
    reasons["bar_displacement_along_gap_m"] = displacement_reason

    motion = None
    if pose_now is None:
        reasons["tcp_motion_m"] = "tcp_pose_missing"
    elif pose_previous is None:
        reasons["tcp_motion_m"] = "previous_tcp_pose_missing"
    else:
        motion = math.sqrt(
            (pose_now[0][0] - pose_previous[0][0]) ** 2
            + (pose_now[0][1] - pose_previous[0][1]) ** 2
            + (pose_now[0][2] - pose_previous[0][2]) ** 2
        )

    timestamp = current["timestamp"]
    if timestamp is None:
        reasons["sample_time_s"] = "timestamp_missing"

    classification = None
    classification_reason = None
    if current["angle_a"] is None or current["angle_b"] is None:
        classification = "unknown"
        classification_reason = "finger_telemetry_missing"
    elif count == 0:
        classification = "empty"
    elif current["contact_a"] is None or current["contact_b"] is None:
        classification = "unknown"
        classification_reason = "contact_telemetry_missing"
    elif centre_now is None:
        classification = "unknown"
        classification_reason = "bar_geometry_missing"
    elif count == 2 and current["contact_a"] and current["contact_b"]:
        classification = "engaged"
    else:
        sliding = False
        if previous is not None and motion is not None and motion >= _MIN_MOTION:
            previous_obstructed_a = (
                previous_angle_a is not None
                and _inside(previous_angle_a, closed, opened, closed_tol, open_tol)
            )
            previous_obstructed_b = (
                previous_angle_b is not None
                and _inside(previous_angle_b, closed, opened, closed_tol, open_tol)
            )
            if (
                previous_obstructed_a
                and previous_obstructed_b
                and previous["contact_a"] is True
                and previous["contact_b"] is True
            ):
                if (change_a is not None and change_a <= -_DROP_EPS) or (
                    change_b is not None and change_b <= -_DROP_EPS
                ):
                    sliding = True
        if sliding:
            classification = "sliding_out"
        elif count == 1 and (
            (obstructed_a and current["contact_a"] is True)
            or (obstructed_b and current["contact_b"] is True)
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
