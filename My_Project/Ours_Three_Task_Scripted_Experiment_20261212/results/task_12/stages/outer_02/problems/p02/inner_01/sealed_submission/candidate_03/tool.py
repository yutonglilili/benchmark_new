import math

_STROKE_TOL = 1e-9
_CAL_RANGE_TOL = 1e-12
_QUANT_DIVISOR = 6.0


def _as_float(value):
    if isinstance(value, bool):
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(out):
        return None
    return out


def _clean_pairs(raw):
    kept = []
    if not isinstance(raw, (list, tuple)):
        return kept
    for entry in raw:
        if not isinstance(entry, (list, tuple)) or len(entry) != 2:
            continue
        angle = _as_float(entry[0])
        gap = _as_float(entry[1])
        if angle is None or gap is None:
            continue
        if angle < 0.0 or gap < 0.0:
            continue
        kept.append((angle, gap))
    return kept


def _arm(value):
    if isinstance(value, bool):
        return int(value)
    try:
        out = int(value)
    except (TypeError, ValueError):
        return 0
    return out if out in (0, 1) else 0


def _gap_stage(left, right, theta, closed, opened, published, fit):
    """First matching availability stage for pad_gap_m / pad_gap_sigma_m."""
    if left is None or right is None:
        return "finger_telemetry_missing"
    if (left < closed - _STROKE_TOL or left > opened + _STROKE_TOL
            or right < closed - _STROKE_TOL or right > opened + _STROKE_TOL):
        return "angle_outside_declared_limits"
    if not published:
        return "gripper_calibration_not_public"
    if fit["count"] < 2 or fit["sxx"] <= 0.0:
        return "calibration_insufficient_samples"
    if theta < fit["lo"] - _CAL_RANGE_TOL or theta > fit["hi"] + _CAL_RANGE_TOL:
        return "angle_outside_calibrated_range"
    return None


def run(inputs):
    data = inputs if isinstance(inputs, dict) else {}

    arm = _arm(data.get("arm"))
    left = _as_float(data.get("left_pad_angle_rad"))
    right = _as_float(data.get("right_pad_angle_rad"))
    closed = _as_float(data.get("closed_limit_rad"))
    if closed is None:
        closed = 0.0
    opened = _as_float(data.get("open_limit_rad"))
    if opened is None:
        opened = 0.044
    resolution = _as_float(data.get("finger_telemetry_resolution_rad"))
    timestamp = _as_float(data.get("measurement_timestamp_s"))
    diameter = _as_float(data.get("measured_bar_diameter_m"))
    diameter_sigma = _as_float(data.get("measured_bar_diameter_sigma_m"))

    raw = data.get("calibration_samples_rad_m")
    published = raw is not None
    samples = _clean_pairs(raw)

    count = len(samples)
    sxx = 0.0
    sxy = 0.0
    lo = None
    hi = None
    for angle, gap in samples:
        sxx += angle * angle
        sxy += angle * gap
        lo = angle if lo is None or angle < lo else lo
        hi = angle if hi is None or angle > hi else hi

    gain = None
    sigma_gain = None
    if count >= 2 and sxx > 0.0:
        gain = sxy / sxx
        rss = 0.0
        for angle, gap in samples:
            diff = gap - gain * angle
            rss += diff * diff
        sigma_gain = math.sqrt(rss / ((count - 1) * sxx))
    fit = {"count": count, "sxx": sxx, "gain": gain, "sigma_gain": sigma_gain, "lo": lo, "hi": hi}

    theta = None if (left is None or right is None) else left + right
    stage = _gap_stage(left, right, theta, closed, opened, published, fit)

    pad_gap = None
    pad_gap_sigma = None
    if stage is None:
        pad_gap = gain * theta
        quad = (theta * sigma_gain) ** 2
        if resolution is not None:
            quantised = gain * resolution / math.sqrt(_QUANT_DIVISOR)
            quad += quantised * quantised
        pad_gap_sigma = math.sqrt(quad)

    if published and count >= 2 and sxx > 0.0:
        calibration_source = "empirical_linear_fit"
        valid_range = [lo, hi]
        valid_range_reason = None
    elif not published:
        calibration_source = "none"
        valid_range = None
        valid_range_reason = "gripper_calibration_not_public"
    else:
        calibration_source = "none"
        valid_range = None
        valid_range_reason = "calibration_insufficient_samples"

    required_gap = diameter
    required_sigma = diameter_sigma
    if diameter is None:
        required_gap_reason = "object_cross_section_missing"
        required_sigma_reason = "object_cross_section_missing"
    else:
        required_gap_reason = None
        required_sigma_reason = None if diameter_sigma is not None else "cross_section_uncertainty_missing"

    if stage is not None:
        margin = None
        margin_sigma = None
        margin_reason = stage
        margin_sigma_reason = stage
    elif diameter is None:
        margin = None
        margin_sigma = None
        margin_reason = "object_cross_section_missing"
        margin_sigma_reason = "object_cross_section_missing"
    else:
        margin = pad_gap - diameter
        margin_reason = None
        if diameter_sigma is None:
            margin_sigma = None
            margin_sigma_reason = "cross_section_uncertainty_missing"
        else:
            margin_sigma = math.sqrt(pad_gap_sigma * pad_gap_sigma + diameter_sigma * diameter_sigma)
            margin_sigma_reason = None

    if margin is None:
        decision = "unknown"
    elif margin > 0.0:
        decision = "admit"
    else:
        decision = "too_narrow"

    return {
        "arm": arm,
        "left_pad_angle_rad": left,
        "right_pad_angle_rad": right,
        "pad_gap_m": pad_gap,
        "pad_gap_sigma_m": pad_gap_sigma,
        "calibration_source": calibration_source,
        "valid_angle_range_rad": valid_range,
        "required_pad_gap_m": required_gap,
        "required_pad_gap_sigma_m": required_sigma,
        "aperture_margin_m": margin,
        "aperture_margin_sigma_m": margin_sigma,
        "decision": decision,
        "measurement_timestamp_s": timestamp,
        "unavailable_reason": {
            "left_pad_angle_rad": None if left is not None else "finger_telemetry_missing",
            "right_pad_angle_rad": None if right is not None else "finger_telemetry_missing",
            "pad_gap_m": stage,
            "pad_gap_sigma_m": stage,
            "valid_angle_range_rad": valid_range_reason,
            "required_pad_gap_m": required_gap_reason,
            "required_pad_gap_sigma_m": required_sigma_reason,
            "aperture_margin_m": margin_reason,
            "aperture_margin_sigma_m": margin_sigma_reason,
            "measurement_timestamp_s": None if timestamp is not None else "timestamp_missing",
        },
    }
