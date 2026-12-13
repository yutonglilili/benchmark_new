import math


_STROKE_TOL_RAD = 1e-9
_RANGE_TOL_RAD = 1e-12
_QUANTIZATION_DIVISOR = 6.0
_MIN_SAMPLES = 2
_MAX_GAP_CALLS = 8

_PAD_REASON = {
    "pad_missing": "finger_telemetry_missing",
    "stroke": "angle_outside_declared_limits",
    "calibration_missing": "gripper_calibration_not_public",
    "fit_insufficient": "calibration_insufficient_samples",
    "provenance_missing": "calibration_provenance_missing",
    "range": "angle_outside_calibrated_range",
}

_BAR_REASON = {
    "stale": "bar_observation_stale",
    "invalidated": "bar_observation_invalidated",
    "no_cloud": "bar_geometry_missing",
    "too_far": "bar_observation_stale",
    "track": "bar_track_mismatch",
    "no_shape": "bar_geometry_missing",
}


def _float(value):
    if value is None or isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def _vector(value):
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        return None
    items = [_float(item) for item in value]
    if any(item is None for item in items):
        return None
    return items


def _text(value):
    if isinstance(value, str) and value:
        return value
    return None


def _calibration_fit(samples):
    state = {"kind": "not_public", "gain": None, "sigma": None, "low": None, "high": None}
    if samples is None:
        return state
    valid = []
    if isinstance(samples, (list, tuple)):
        for row in samples:
            if not isinstance(row, (list, tuple)) or len(row) != 2:
                continue
            x = _float(row[0])
            y = _float(row[1])
            if x is not None and y is not None and x >= 0.0 and y >= 0.0:
                valid.append((x, y))
    count = len(valid)
    sxx = 0.0
    for x, _y in valid:
        sxx += x * x
    if count < _MIN_SAMPLES or sxx <= 0.0:
        state["kind"] = "insufficient"
        return state
    sxy = 0.0
    for x, y in valid:
        sxy += x * y
    gain = sxy / sxx
    rss = 0.0
    for x, y in valid:
        residual = y - gain * x
        rss += residual * residual
    state["kind"] = "usable"
    state["gain"] = gain
    state["sigma"] = math.sqrt(rss / ((count - 1) * sxx))
    state["low"] = min(x for x, _y in valid)
    state["high"] = max(x for x, _y in valid)
    return state


def _pad_stage(theta, left, right, low_limit, high_limit, fit, calib_id, calib_stamp):
    if left is None or right is None:
        return "pad_missing"
    if (low_limit is None or high_limit is None
            or left < low_limit - _STROKE_TOL_RAD
            or left > high_limit + _STROKE_TOL_RAD
            or right < low_limit - _STROKE_TOL_RAD
            or right > high_limit + _STROKE_TOL_RAD):
        return "stroke"
    if fit["kind"] == "not_public":
        return "calibration_missing"
    if fit["kind"] == "insufficient":
        return "fit_insufficient"
    if calib_id is None or calib_stamp is None:
        return "provenance_missing"
    if theta < fit["low"] - _RANGE_TOL_RAD or theta > fit["high"] + _RANGE_TOL_RAD:
        return "range"
    return None


def _bar_stage(status, gap_calls, track, expected_track, radius):
    if status == "too_old":
        return "stale"
    if status == "invalidated":
        return "invalidated"
    if status == "missing" or status == "order_unavailable":
        return "no_cloud"
    if gap_calls is not None and gap_calls > _MAX_GAP_CALLS:
        return "too_far"
    if track is not None and expected_track is not None and track != expected_track:
        return "track"
    if radius is None or radius <= 0.0:
        return "no_shape"
    return None


def run(inputs):
    left = _float(inputs.get("left_pad_angle_rad"))
    right = _float(inputs.get("right_pad_angle_rad"))
    resolution = _float(inputs.get("finger_telemetry_resolution_rad"))
    fit = _calibration_fit(inputs.get("calibration_samples_rad_m"))
    calib_id = _text(inputs.get("calibration_id"))
    calib_stamp = _float(inputs.get("calibration_timestamp_s"))

    theta = None
    if left is not None and right is not None:
        theta = left + right
    pad_code = _pad_stage(
        theta, left, right,
        _float(inputs.get("closed_limit_rad")),
        _float(inputs.get("open_limit_rad")),
        fit, calib_id, calib_stamp,
    )
    pad_reason = None if pad_code is None else _PAD_REASON[pad_code]
    pad_gap = None
    pad_gap_sigma = None
    if pad_code is None:
        pad_gap = fit["gain"] * theta
        variance = (theta * fit["sigma"]) ** 2
        if resolution is not None:
            variance += (fit["gain"] * resolution / math.sqrt(_QUANTIZATION_DIVISOR)) ** 2
        pad_gap_sigma = math.sqrt(variance)

    radius = _float(inputs.get("bar_radius_m"))
    radius_sigma = _float(inputs.get("bar_radius_sigma_m"))
    gap_calls = inputs.get("bar_observation_gap_calls")
    if isinstance(gap_calls, bool) or not isinstance(gap_calls, int):
        gap_calls = None
    track = _text(inputs.get("bar_track_id"))
    expected_track = _text(inputs.get("expected_bar_track_id"))
    centre = _vector(inputs.get("handle_center_m"))
    axis = _vector(inputs.get("bar_axis_unit"))
    bar_code = _bar_stage(inputs.get("bar_observation_status"), gap_calls, track, expected_track, radius)
    bar_reason = None if bar_code is None else _BAR_REASON[bar_code]

    centre_out = None
    centre_reason = bar_reason
    axis_out = None
    axis_reason = bar_reason
    radius_out = None
    radius_reason = bar_reason
    required = None
    required_reason = bar_reason
    required_sigma = None
    required_sigma_reason = bar_reason
    if bar_code is None:
        radius_out = radius
        radius_reason = None
        required = 2.0 * radius
        required_reason = None
        if radius_sigma is None:
            required_sigma_reason = "cross_section_uncertainty_missing"
        else:
            required_sigma = 2.0 * radius_sigma
            required_sigma_reason = None
        if centre is not None:
            centre_out = list(centre)
            centre_reason = None
        else:
            centre_reason = "bar_geometry_missing"
        if axis is not None:
            norm_sq = axis[0] * axis[0] + axis[1] * axis[1] + axis[2] * axis[2]
        else:
            norm_sq = 0.0
        if norm_sq > 0.0:
            axis_out = list(axis)
            axis_reason = None
        else:
            axis_reason = "bar_geometry_missing"

    margin = None
    margin_sigma = None
    if pad_gap is None:
        margin_reason = pad_reason
        margin_sigma_reason = pad_reason
    elif bar_code is not None:
        margin_reason = bar_reason
        margin_sigma_reason = bar_reason
    else:
        margin = pad_gap - required
        margin_reason = None
        if required_sigma is None:
            margin_sigma_reason = "cross_section_uncertainty_missing"
        else:
            margin_sigma = math.sqrt(pad_gap_sigma * pad_gap_sigma + required_sigma * required_sigma)
            margin_sigma_reason = None

    if margin is None:
        decision = "unknown"
    elif margin > 0.0:
        decision = "admit" if (margin_sigma is not None and margin > margin_sigma) else "marginal"
    else:
        decision = "too_narrow"

    commanded = _float(inputs.get("commanded_total_aperture_rad"))
    if theta is None:
        residual = None
        residual_reason = "finger_telemetry_missing"
    elif commanded is None:
        residual = None
        residual_reason = "commanded_aperture_unavailable"
    else:
        residual = theta - commanded
        residual_reason = None

    if fit["kind"] == "not_public":
        calib_stage_reason = "gripper_calibration_not_public"
    elif fit["kind"] == "insufficient":
        calib_stage_reason = "calibration_insufficient_samples"
    else:
        calib_stage_reason = "calibration_provenance_missing"

    if fit["kind"] == "usable":
        valid_range = [fit["low"], fit["high"]]
        valid_range_reason = None
    elif fit["kind"] == "not_public":
        valid_range = None
        valid_range_reason = "gripper_calibration_not_public"
    else:
        valid_range = None
        valid_range_reason = "calibration_insufficient_samples"

    source = "empirical_linear_fit" if (
        fit["kind"] == "usable" and calib_id is not None and calib_stamp is not None
    ) else "none"

    if track is not None and expected_track is not None:
        track_match = track == expected_track
        track_match_reason = None
    else:
        track_match = None
        track_match_reason = "track_id_not_public"

    stamp = _float(inputs.get("measurement_timestamp_s"))

    return {
        "arm": inputs.get("arm"),
        "left_pad_angle_rad": left,
        "right_pad_angle_rad": right,
        "commanded_total_aperture_rad": commanded,
        "aperture_command_residual_rad": residual,
        "handle_center_m": centre_out,
        "bar_axis_unit": axis_out,
        "bar_radius_m": radius_out,
        "required_pad_gap_m": required,
        "required_pad_gap_sigma_m": required_sigma,
        "pad_gap_m": pad_gap,
        "pad_gap_sigma_m": pad_gap_sigma,
        "aperture_margin_m": margin,
        "aperture_margin_sigma_m": margin_sigma,
        "decision": decision,
        "calibration_source": source,
        "calibration_id": calib_id,
        "calibration_timestamp_s": calib_stamp,
        "valid_angle_range_rad": valid_range,
        "bar_observation_gap_calls": gap_calls,
        "bar_track_match": track_match,
        "measurement_timestamp_s": stamp,
        "unavailable_reason": {
            "left_pad_angle_rad": None if left is not None else "finger_telemetry_missing",
            "right_pad_angle_rad": None if right is not None else "finger_telemetry_missing",
            "commanded_total_aperture_rad": None if commanded is not None else "commanded_aperture_unavailable",
            "aperture_command_residual_rad": residual_reason,
            "handle_center_m": centre_reason,
            "bar_axis_unit": axis_reason,
            "bar_radius_m": radius_reason,
            "required_pad_gap_m": required_reason,
            "required_pad_gap_sigma_m": required_sigma_reason,
            "pad_gap_m": pad_reason,
            "pad_gap_sigma_m": pad_reason,
            "aperture_margin_m": margin_reason,
            "aperture_margin_sigma_m": margin_sigma_reason,
            "calibration_id": None if calib_id is not None else calib_stage_reason,
            "calibration_timestamp_s": None if calib_stamp is not None else calib_stage_reason,
            "valid_angle_range_rad": valid_range_reason,
            "bar_observation_gap_calls": None if gap_calls is not None else "bar_observation_age_unknown",
            "bar_track_match": track_match_reason,
            "measurement_timestamp_s": None if stamp is not None else "timestamp_missing",
        },
    }
