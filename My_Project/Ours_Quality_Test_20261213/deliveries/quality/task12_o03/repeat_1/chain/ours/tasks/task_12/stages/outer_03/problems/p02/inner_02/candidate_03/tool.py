import math

import numpy as np

AXIS_ANGLE_MIN_RAD = 0.3490658503988659
CHANGE_EPS_RAD = 0.0005
CLOSED_TOL_MIN_RAD = 0.001
INDEX_ESCAPE = 1.0
INDEX_SLIDE = 0.5
EDGE_INDEX = 0.25
RADIUS_MIN_M = 0.001
RADIUS_MAX_M = 0.06
TRACK_RADIUS_RATIO_MAX = 1.5

REASON_FIELDS = (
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

ONE_PAD_PAIRS = ((True, False), (False, True))


def _first(chain):
    for name, active in chain:
        if active:
            return name
    return None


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
    return np.asarray(parts, dtype=float)


def _frame(quat):
    if not isinstance(quat, (list, tuple)) or len(quat) != 4:
        return None
    parts = []
    for item in quat:
        number = _num(item)
        if number is None:
            return None
        parts.append(number)
    vector = np.asarray(parts, dtype=float)
    length = float(np.linalg.norm(vector))
    if not math.isfinite(length) or length <= 0.0:
        return None
    x, y, z, w = [float(value) for value in (vector / length)]
    return np.asarray(
        [
            [1.0 - 2.0 * (y * y + z * z), 2.0 * (x * y - z * w), 2.0 * (x * z + y * w)],
            [2.0 * (x * y + z * w), 1.0 - 2.0 * (x * x + z * z), 2.0 * (y * z - x * w)],
            [2.0 * (x * z - y * w), 2.0 * (y * z + x * w), 1.0 - 2.0 * (x * x + y * y)],
        ],
        dtype=float,
    )


def _observation(raw):
    if not isinstance(raw, dict):
        return None
    center = _vec3(raw.get("center_m"))
    axis = _vec3(raw.get("axis_unit"))
    radius = _num(raw.get("radius_m"))
    if center is None or axis is None or radius is None:
        return None
    length = float(np.linalg.norm(axis))
    if not math.isfinite(length) or length <= 0.0:
        return None
    if radius < RADIUS_MIN_M or radius > RADIUS_MAX_M:
        return None
    return {
        "center": center,
        "axis": axis / length,
        "radius": radius,
        "track_id": raw.get("track_id"),
        "observed_at_s": _num(raw.get("observed_at_s")),
    }


def _track_ok(current, earlier):
    now = current["track_id"]
    before = earlier["track_id"]
    if now is None or before is None or now != before:
        return False
    low = min(current["radius"], earlier["radius"])
    high = max(current["radius"], earlier["radius"])
    if low <= 0.0:
        return False
    return high / low <= TRACK_RADIUS_RATIO_MAX


def _was_straddling(prev_a, prev_b, closed_rad, tol_rad):
    if prev_a is None or prev_b is None:
        return False
    return (prev_a - closed_rad) > tol_rad and (prev_b - closed_rad) > tol_rad


def _shrinking(change_a, change_b):
    for change in (change_a, change_b):
        if change is not None and change <= -CHANGE_EPS_RAD:
            return True
    return False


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
    frame = _frame(sampled.get("tcp_quaternion_xyzw"))
    pose_ok = position is not None and frame is not None
    bar = _observation(sampled.get("bar_observation"))

    reasons = {field: None for field in REASON_FIELDS}
    values = {field: None for field in REASON_FIELDS}

    pose_missing = not pose_ok
    bar_missing = bar is None
    geometry_reason = _first(
        (("tcp_pose_missing", pose_missing), ("bar_geometry_missing", bar_missing))
    )

    lateral = None
    index = None
    tilt = None
    if geometry_reason is None:
        closing = frame[:, 1]
        offset = bar["center"] - position
        along = float(np.dot(offset, bar["axis"]))
        lateral = abs(float(np.dot(offset, closing)))
        index = lateral / bar["radius"]
        values["lateral_offset_m"] = lateral
        values["lateral_offset_index"] = index
        values["radial_offset_m"] = float(np.linalg.norm(offset - along * bar["axis"]))
        values["axial_offset_m"] = abs(along)
        tilt = math.atan2(
            float(np.linalg.norm(np.cross(bar["axis"], closing))),
            abs(float(np.dot(bar["axis"], closing))),
        )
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

    reasons["lateral_offset_index_sigma"] = geometry_reason or "bar_observation_uncertainty_unavailable"

    aperture_a = pad_a - closed_rad if fingers_ok else None
    aperture_b = pad_b - closed_rad if fingers_ok else None
    margin = None
    escape_reason = _first(
        (
            ("finger_telemetry_missing", not fingers_ok),
            ("tcp_pose_missing", pose_missing),
            ("bar_geometry_missing", bar_missing),
            ("pad_gap_calibration_missing", not calibrated),
        )
    )
    if escape_reason is None:
        margin = 0.5 * min(aperture_a * cal_a, aperture_b * cal_b) - lateral - bar["radius"]
        values["escape_margin_m"] = margin
    else:
        reasons["escape_margin_m"] = escape_reason

    prev_pad_a = None
    prev_pad_b = None
    prev_bar = None
    prev_position = None
    if isinstance(previous, dict):
        prev_pad_a = _num(previous.get("pad_a_angle_rad"))
        prev_pad_b = _num(previous.get("pad_b_angle_rad"))
        prev_bar = _observation(previous.get("bar_observation"))
        prev_position = _vec3(previous.get("tcp_position_m"))

    slip_reason = _first(
        (
            ("tcp_pose_missing", pose_missing),
            ("bar_geometry_missing", bar_missing),
            ("previous_sample_missing", previous is None),
            ("previous_bar_observation_missing", previous is not None and prev_bar is None),
            ("previous_tcp_pose_missing", previous is not None and prev_position is None),
            ("bar_correspondence_unavailable", bar is not None and prev_bar is not None and not _track_ok(bar, prev_bar)),
        )
    )
    if slip_reason is None:
        values["bar_slip_m"] = float(
            np.linalg.norm((bar["center"] - position) - (prev_bar["center"] - prev_position))
        )
    else:
        reasons["bar_slip_m"] = slip_reason

    stamp = _num(sampled.get("timestamp_s"))
    age_reason = _first(
        (
            ("bar_geometry_missing", bar_missing),
            ("timestamp_missing", stamp is None),
            ("bar_observation_time_missing", bar is not None and bar["observed_at_s"] is None),
        )
    )
    if age_reason is None:
        values["bar_sample_age_s"] = stamp - bar["observed_at_s"]
    else:
        reasons["bar_sample_age_s"] = age_reason

    change_a = None
    change_b = None
    for field, current_pad, prev_pad in (
        ("pad_a_aperture_change_rad", pad_a, prev_pad_a),
        ("pad_b_aperture_change_rad", pad_b, prev_pad_b),
    ):
        field_reason = _first(
            (
                ("finger_telemetry_missing", current_pad is None),
                ("previous_sample_missing", previous is None),
                ("previous_finger_telemetry_missing", prev_pad is None),
            )
        )
        if field_reason is None:
            change = (current_pad - closed_rad) - (prev_pad - closed_rad)
            values[field] = change
            if field == "pad_a_aperture_change_rad":
                change_a = change
            else:
                change_b = change
        else:
            reasons[field] = field_reason

    commanded = _num(inputs.get("commanded_aperture_rad"))
    if commanded is None:
        reasons["commanded_aperture_rad"] = "commanded_aperture_missing"
    else:
        values["commanded_aperture_rad"] = commanded

    contact_a = sampled.get("pad_a_contact")
    contact_b = sampled.get("pad_b_contact")

    rules = (
        (lambda: not fingers_ok, "unknown", "finger_telemetry_missing", "none"),
        (lambda: pose_missing, "unknown", "tcp_pose_missing", "none"),
        (lambda: bar_missing, "unknown", "bar_geometry_missing", "none"),
        (lambda: tilt < AXIS_ANGLE_MIN_RAD, "unknown", "bar_axis_along_gap_axis", "none"),
        (lambda: margin is not None and margin < 0.0, "escaped", "calibrated_margin_negative", "geometry_inferred"),
        (lambda: index >= INDEX_ESCAPE, "escaped", "closing_axis_misses_bar", "geometry_inferred"),
        (
            lambda: aperture_a <= closed_tol_rad
            and aperture_b <= closed_tol_rad
            and _was_straddling(prev_pad_a, prev_pad_b, closed_rad, closed_tol_rad),
            "escaped",
            "pads_bottomed_after_open",
            "aperture_inferred",
        ),
        (
            lambda: aperture_a <= closed_tol_rad and aperture_b <= closed_tol_rad,
            "unknown",
            "closed_without_prior_straddle_evidence",
            "none",
        ),
        (lambda: index >= INDEX_SLIDE, "sliding", "warn_off_centre_between_pads", "geometry_inferred"),
        (lambda: contact_a is True and contact_b is True, "engaged", "bilateral_contact_measured", "measured_contact"),
        (
            lambda: (contact_a, contact_b) in ONE_PAD_PAIRS,
            "sliding",
            "one_pad_contact_measured",
            "measured_contact",
        ),
        (
            lambda: _shrinking(change_a, change_b) and index >= EDGE_INDEX,
            "sliding",
            "warn_closing_on_bar_edge",
            "geometry_inferred",
        ),
        (lambda: True, "engaged", "closing_axis_inside_bar_material", "geometry_inferred"),
    )

    state, reason, basis = "unknown", "bar_geometry_missing", "none"
    for predicate, state_value, reason_value, basis_value in rules:
        if predicate():
            state, reason, basis = state_value, reason_value, basis_value
            break

    result = {
        "retention_state": state,
        "classification_reason": reason,
        "basis": basis,
        "unavailable_reason": reasons,
    }
    for field in REASON_FIELDS:
        result[field] = values[field]
    return result
