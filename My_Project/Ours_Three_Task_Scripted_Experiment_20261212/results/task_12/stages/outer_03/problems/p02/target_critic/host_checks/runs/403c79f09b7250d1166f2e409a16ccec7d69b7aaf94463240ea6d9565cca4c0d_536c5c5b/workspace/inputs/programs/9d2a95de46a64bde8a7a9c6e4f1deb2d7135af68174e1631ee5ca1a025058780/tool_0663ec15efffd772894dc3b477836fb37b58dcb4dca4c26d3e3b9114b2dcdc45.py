import math

_LIMIT_TOL = 1e-9
_RANGE_TOL = 1e-12
_QUANT_VAR_DIVISOR = 6.0


def _num(value):
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if math.isfinite(out) else None


def _pairs(raw):
    out = []
    if not isinstance(raw, (list, tuple)):
        return out
    for item in raw:
        if not isinstance(item, (list, tuple)) or len(item) < 2:
            continue
        x = _num(item[0])
        y = _num(item[1])
        if x is None or y is None or x < 0.0 or y < 0.0:
            continue
        out.append((x, y))
    return out


def _fit(pairs):
    count = len(pairs)
    sxx = 0.0
    sxy = 0.0
    lo = None
    hi = None
    for x, y in pairs:
        sxx += x * x
        sxy += x * y
        if lo is None or x < lo:
            lo = x
        if hi is None or x > hi:
            hi = x
    usable = bool(count >= 2 and sxx > 0.0)
    gain = None
    sigma_gain = None
    if usable:
        gain = sxy / sxx
        rss = 0.0
        for x, y in pairs:
            residual = y - gain * x
            rss += residual * residual
        sigma_gain = math.sqrt(rss / ((count - 1) * sxx))
    return {
        "count": count,
        "sxx": sxx,
        "sxy": sxy,
        "gain": gain,
        "sigma_gain": sigma_gain,
        "lo": lo,
        "hi": hi,
        "usable": usable,
    }


def _arm_echo(raw):
    try:
        arm = int(raw)
    except (TypeError, ValueError):
        return 0
    return arm if arm in (0, 1) else 0


def run(inputs):
    data = inputs if isinstance(inputs, dict) else {}

    arm = _arm_echo(data.get("arm"))
    left = _num(data.get("left_pad_angle_rad"))
    right = _num(data.get("right_pad_angle_rad"))
    closed = _num(data.get("closed_limit_rad"))
    if closed is None:
        closed = 0.0
    opened = _num(data.get("open_limit_rad"))
    if opened is None:
        opened = 0.044
    resolution = _num(data.get("finger_telemetry_resolution_rad"))
    timestamp = _num(data.get("measurement_timestamp_s"))
    diameter = _num(data.get("measured_bar_diameter_m"))
    diameter_sigma = _num(data.get("measured_bar_diameter_sigma_m"))

    raw = data.get("calibration_samples_rad_m")
    published = raw is not None
    fit = _fit(_pairs(raw))
    theta = left + right if (left is not None and right is not None) else None

    # ordered availability contract for the metre gap and its sigma
    out_of_stroke = False
    if theta is not None:
        out_of_stroke = (left < closed - _LIMIT_TOL or left > opened + _LIMIT_TOL
                         or right < closed - _LIMIT_TOL or right > opened + _LIMIT_TOL)
    out_of_range = False
    if fit["usable"] and theta is not None:
        out_of_range = (theta < fit["lo"] - _RANGE_TOL or theta > fit["hi"] + _RANGE_TOL)

    gap_checks = (
        (theta is None, "finger_telemetry_missing"),
        (out_of_stroke, "angle_outside_declared_limits"),
        (not published, "gripper_calibration_not_public"),
        (not fit["usable"], "calibration_insufficient_samples"),
        (out_of_range, "angle_outside_calibrated_range"),
    )
    gap_reason = None
    for hit, reason in gap_checks:
        if hit:
            gap_reason = reason
            break

    if gap_reason is None:
        pad_gap = fit["gain"] * theta
        variance = (theta * fit["sigma_gain"]) ** 2
        if resolution is not None:
            variance += (fit["gain"] * resolution / math.sqrt(_QUANT_VAR_DIVISOR)) ** 2
        pad_gap_sigma = math.sqrt(variance)
    else:
        pad_gap = None
        pad_gap_sigma = None

    if fit["usable"]:
        calibration_source = "empirical_linear_fit"
        valid_range = [fit["lo"], fit["hi"]]
        valid_range_reason = None
    elif not published:
        calibration_source = "none"
        valid_range = None
        valid_range_reason = "gripper_calibration_not_public"
    else:
        calibration_source = "none"
        valid_range = None
        valid_range_reason = "calibration_insufficient_samples"

    cross_section = {
        "value": None,
        "value_reason": "object_cross_section_missing",
        "sigma": None,
        "sigma_reason": "object_cross_section_missing",
    }
    if diameter is not None:
        cross_section["value"] = diameter
        cross_section["value_reason"] = None
        if diameter_sigma is not None:
            cross_section["sigma"] = diameter_sigma
            cross_section["sigma_reason"] = None
        else:
            cross_section["sigma_reason"] = "cross_section_uncertainty_missing"

    if gap_reason is not None:
        margin = None
        margin_sigma = None
        margin_reason = gap_reason
        margin_sigma_reason = gap_reason
    elif diameter is None:
        margin = None
        margin_sigma = None
        margin_reason = "object_cross_section_missing"
        margin_sigma_reason = "object_cross_section_missing"
    elif diameter_sigma is None:
        margin = pad_gap - diameter
        margin_reason = None
        margin_sigma = None
        margin_sigma_reason = "cross_section_uncertainty_missing"
    else:
        margin = pad_gap - diameter
        margin_reason = None
        margin_sigma = math.sqrt(pad_gap_sigma ** 2 + diameter_sigma ** 2)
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
        "required_pad_gap_m": cross_section["value"],
        "required_pad_gap_sigma_m": cross_section["sigma"],
        "aperture_margin_m": margin,
        "aperture_margin_sigma_m": margin_sigma,
        "decision": decision,
        "measurement_timestamp_s": timestamp,
        "unavailable_reason": {
            "left_pad_angle_rad": None if left is not None else "finger_telemetry_missing",
            "right_pad_angle_rad": None if right is not None else "finger_telemetry_missing",
            "pad_gap_m": gap_reason,
            "pad_gap_sigma_m": gap_reason,
            "valid_angle_range_rad": valid_range_reason,
            "required_pad_gap_m": cross_section["value_reason"],
            "required_pad_gap_sigma_m": cross_section["sigma_reason"],
            "aperture_margin_m": margin_reason,
            "aperture_margin_sigma_m": margin_sigma_reason,
            "measurement_timestamp_s": None if timestamp is not None else "timestamp_missing",
        },
    }
