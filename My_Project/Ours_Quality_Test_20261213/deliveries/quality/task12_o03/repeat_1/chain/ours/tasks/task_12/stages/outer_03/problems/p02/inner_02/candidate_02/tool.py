import math

AXIS_ANGLE_MIN_RAD = 0.3490658503988659
CHANGE_EPS_RAD = 0.0005
CLOSED_TOL_MIN_RAD = 0.001
INDEX_ESCAPE = 1.0
INDEX_SLIDE = 0.5
EDGE_INDEX = 0.25
RADIUS_MIN_M = 0.001
RADIUS_MAX_M = 0.06
TRACK_RADIUS_RATIO_MAX = 1.5

FIELDS = (
    "lateral_offset_m",
    "lateral_offset_index",
    "lateral_offset_index_sigma",
    "radial_offset_m",
    "axial_offset_m",
    "bar_axis_gap_angle_rad",
    "escape_margin_m",
    "bar_slip_m",
    "bar_sample_age_s",
    "pad_a_aperture_change_rad",
    "pad_b_aperture_change_rad",
    "commanded_aperture_rad",
)


def _num(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    if not math.isfinite(number):
        return None
    return number


def _vec3(value):
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        return None
    parts = []
    for item in value:
        number = _num(item)
        if number is None:
            return None
        parts.append(number)
    return (parts[0], parts[1], parts[2])


def _dot(left, right):
    return left[0] * right[0] + left[1] * right[1] + left[2] * right[2]


def _cross(left, right):
    return (
        left[1] * right[2] - left[2] * right[1],
        left[2] * right[0] - left[0] * right[2],
        left[0] * right[1] - left[1] * right[0],
    )


def _norm(vector):
    return math.sqrt(vector[0] * vector[0] + vector[1] * vector[1] + vector[2] * vector[2])


def _sub(left, right):
    return (left[0] - right[0], left[1] - right[1], left[2] - right[2])


def _scale(vector, factor):
    return (vector[0] * factor, vector[1] * factor, vector[2] * factor)


def _rotation_xyzw(quat):
    if not isinstance(quat, (list, tuple)) or len(quat) != 4:
        return None
    parts = []
    for item in quat:
        number = _num(item)
        if number is None:
            return None
        parts.append(number)
    norm = math.sqrt(sum(component * component for component in parts))
    if not math.isfinite(norm) or norm <= 0.0:
        return None
    x, y, z, w = (component / norm for component in parts)
    return (
        (
            1.0 - 2.0 * (y * y + z * z),
            2.0 * (x * y - z * w),
            2.0 * (x * z + y * w),
        ),
        (
            2.0 * (x * y + z * w),
            1.0 - 2.0 * (x * x + z * z),
            2.0 * (y * z - x * w),
        ),
        (
            2.0 * (x * z - y * w),
            2.0 * (y * z + x * w),
            1.0 - 2.0 * (x * x + y * y),
        ),
    )


def _bar_view(observation):
    if not isinstance(observation, dict):
        return None
    center = _vec3(observation.get("center_m"))
    axis = _vec3(observation.get("axis_unit"))
    radius = _num(observation.get("radius_m"))
    if center is None or axis is None or radius is None:
        return None
    length = _norm(axis)
    if not math.isfinite(length) or length <= 0.0:
        return None
    if radius < RADIUS_MIN_M or radius > RADIUS_MAX_M:
        return None
    return {
        "center": center,
        "axis": _scale(axis, 1.0 / length),
        "radius": radius,
        "track_id": observation.get("track_id"),
        "observed_at_s": _num(observation.get("observed_at_s")),
    }


def _same_track(current, earlier):
    now = current["track_id"]
    before = earlier["track_id"]
    if now is None or before is None or now != before:
        return False
    low = min(current["radius"], earlier["radius"])
    high = max(current["radius"], earlier["radius"])
    if low <= 0.0:
        return False
    return high / low <= TRACK_RADIUS_RATIO_MAX


def run(inputs):
    sampled = inputs.get("sampled") or {}
    previous = inputs.get("previous")
    limits = inputs.get("pad_limits_rad") or {}
    closed_rad = _num(limits.get("closed_rad"))
    if closed_rad is None:
        closed_rad = 0.0
    resolution = _num(limits.get("aperture_resolution_rad"))
    closed_tol_rad = CLOSED_TOL_MIN_RAD if resolution is None else max(CLOSED_TOL_MIN_RAD, resolution)

    calibration = inputs.get("pad_gap_calibration_m_per_rad")
    cal_a = _num(calibration.get("pad_a")) if isinstance(calibration, dict) else None
    cal_b = _num(calibration.get("pad_b")) if isinstance(calibration, dict) else None
    calibrated = cal_a is not None and cal_b is not None

    pad_a = _num(sampled.get("pad_a_angle_rad"))
    pad_b = _num(sampled.get("pad_b_angle_rad"))
    fingers_ok = pad_a is not None and pad_b is not None
    position = _vec3(sampled.get("tcp_position_m"))
    rotation = _rotation_xyzw(sampled.get("tcp_quaternion_xyzw"))
    pose_ok = position is not None and rotation is not None
    bar = _bar_view(sampled.get("bar_observation"))

    reasons = {field: None for field in FIELDS}
    values = {field: None for field in FIELDS}

    geometry_reason = None
    if not pose_ok:
        geometry_reason = "tcp_pose_missing"
    elif bar is None:
        geometry_reason = "bar_geometry_missing"

    lateral = None
    index = None
    tilt = None
    if geometry_reason is None:
        closing = (rotation[0][1], rotation[1][1], rotation[2][1])
        offset = _sub(bar["center"], position)
        along = _dot(offset, bar["axis"])
        lateral = abs(_dot(offset, closing))
        index = lateral / bar["radius"]
        values["lateral_offset_m"] = lateral
        values["lateral_offset_index"] = index
        values["radial_offset_m"] = _norm(_sub(offset, _scale(bar["axis"], along)))
        values["axial_offset_m"] = abs(along)
        tilt = math.atan2(_norm(_cross(bar["axis"], closing)), abs(_dot(bar["axis"], closing)))
        values["bar_axis_gap_angle_rad"] = tilt
    else:
        for field in (
            "lateral_offset_m",
            "lateral_offset_index",
            "radial_offset_m",
            "axial_offset_m",
            "bar_axis_gap_angle_rad",
        ):
            reasons[field] = geometry_reason

    if bar is None:
        reasons["lateral_offset_index_sigma"] = "bar_geometry_missing"
    elif not pose_ok:
        reasons["lateral_offset_index_sigma"] = "tcp_pose_missing"
    else:
        reasons["lateral_offset_index_sigma"] = "bar_observation_uncertainty_unavailable"

    aperture_a = pad_a - closed_rad if fingers_ok else None
    aperture_b = pad_b - closed_rad if fingers_ok else None
    margin = None
    if not fingers_ok:
        reasons["escape_margin_m"] = "finger_telemetry_missing"
    elif geometry_reason is not None:
        reasons["escape_margin_m"] = geometry_reason
    elif not calibrated:
        reasons["escape_margin_m"] = "pad_gap_calibration_missing"
    else:
        margin = 0.5 * min(aperture_a * cal_a, aperture_b * cal_b) - lateral - bar["radius"]
        values["escape_margin_m"] = margin

    prev_pad_a = None
    prev_pad_b = None
    prev_bar = None
    prev_position = None
    if isinstance(previous, dict):
        prev_pad_a = _num(previous.get("pad_a_angle_rad"))
        prev_pad_b = _num(previous.get("pad_b_angle_rad"))
        prev_bar = _bar_view(previous.get("bar_observation"))
        prev_position = _vec3(previous.get("tcp_position_m"))

    if not pose_ok:
        reasons["bar_slip_m"] = "tcp_pose_missing"
    elif bar is None:
        reasons["bar_slip_m"] = "bar_geometry_missing"
    elif previous is None:
        reasons["bar_slip_m"] = "previous_sample_missing"
    elif prev_bar is None:
        reasons["bar_slip_m"] = "previous_bar_observation_missing"
    elif prev_position is None:
        reasons["bar_slip_m"] = "previous_tcp_pose_missing"
    elif not _same_track(bar, prev_bar):
        reasons["bar_slip_m"] = "bar_correspondence_unavailable"
    else:
        values["bar_slip_m"] = _norm(
            _sub(_sub(bar["center"], position), _sub(prev_bar["center"], prev_position))
        )

    stamp = _num(sampled.get("timestamp_s"))
    if bar is None:
        reasons["bar_sample_age_s"] = "bar_geometry_missing"
    elif stamp is None:
        reasons["bar_sample_age_s"] = "timestamp_missing"
    elif bar["observed_at_s"] is None:
        reasons["bar_sample_age_s"] = "bar_observation_time_missing"
    else:
        values["bar_sample_age_s"] = stamp - bar["observed_at_s"]

    change_a = None
    change_b = None
    if pad_a is None:
        reasons["pad_a_aperture_change_rad"] = "finger_telemetry_missing"
    elif previous is None:
        reasons["pad_a_aperture_change_rad"] = "previous_sample_missing"
    elif prev_pad_a is None:
        reasons["pad_a_aperture_change_rad"] = "previous_finger_telemetry_missing"
    else:
        change_a = (pad_a - closed_rad) - (prev_pad_a - closed_rad)
        values["pad_a_aperture_change_rad"] = change_a
    if pad_b is None:
        reasons["pad_b_aperture_change_rad"] = "finger_telemetry_missing"
    elif previous is None:
        reasons["pad_b_aperture_change_rad"] = "previous_sample_missing"
    elif prev_pad_b is None:
        reasons["pad_b_aperture_change_rad"] = "previous_finger_telemetry_missing"
    else:
        change_b = (pad_b - closed_rad) - (prev_pad_b - closed_rad)
        values["pad_b_aperture_change_rad"] = change_b

    commanded = _num(inputs.get("commanded_aperture_rad"))
    if commanded is None:
        reasons["commanded_aperture_rad"] = "commanded_aperture_missing"
    else:
        values["commanded_aperture_rad"] = commanded

    contact_a = sampled.get("pad_a_contact")
    contact_b = sampled.get("pad_b_contact")

    if not fingers_ok:
        state, reason, basis = "unknown", "finger_telemetry_missing", "none"
    elif not pose_ok:
        state, reason, basis = "unknown", "tcp_pose_missing", "none"
    elif bar is None:
        state, reason, basis = "unknown", "bar_geometry_missing", "none"
    elif tilt < AXIS_ANGLE_MIN_RAD:
        state, reason, basis = "unknown", "bar_axis_along_gap_axis", "none"
    elif margin is not None and margin < 0.0:
        state, reason, basis = "escaped", "calibrated_margin_negative", "geometry_inferred"
    elif index >= INDEX_ESCAPE:
        state, reason, basis = "escaped", "closing_axis_misses_bar", "geometry_inferred"
    elif aperture_a <= closed_tol_rad and aperture_b <= closed_tol_rad:
        was_open = (
            prev_pad_a is not None
            and prev_pad_b is not None
            and (prev_pad_a - closed_rad) > closed_tol_rad
            and (prev_pad_b - closed_rad) > closed_tol_rad
        )
        if was_open:
            state, reason, basis = "escaped", "pads_bottomed_after_open", "aperture_inferred"
        else:
            state, reason, basis = "unknown", "closed_without_prior_straddle_evidence", "none"
    elif index >= INDEX_SLIDE:
        state, reason, basis = "sliding", "warn_off_centre_between_pads", "geometry_inferred"
    elif contact_a is True and contact_b is True:
        state, reason, basis = "engaged", "bilateral_contact_measured", "measured_contact"
    elif (contact_a, contact_b) in ((True, False), (False, True)):
        state, reason, basis = "sliding", "one_pad_contact_measured", "measured_contact"
    elif (
        (change_a is not None and change_a <= -CHANGE_EPS_RAD)
        or (change_b is not None and change_b <= -CHANGE_EPS_RAD)
    ) and index >= EDGE_INDEX:
        state, reason, basis = "sliding", "warn_closing_on_bar_edge", "geometry_inferred"
    else:
        state, reason, basis = "engaged", "closing_axis_inside_bar_material", "geometry_inferred"

    result = {
        "retention_state": state,
        "classification_reason": reason,
        "basis": basis,
        "unavailable_reason": reasons,
    }
    for field in FIELDS:
        result[field] = values[field]
    return result
