import math

_LIMIT_TOL_RAD = 1e-9
_RANGE_TOL_RAD = 1e-12
_QUANT_DIVISOR = 6.0


def _finite(value):
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(out):
        return None
    return out


def _valid_samples(raw):
    pairs = []
    if not isinstance(raw, (list, tuple)):
        return pairs
    for item in raw:
        if not isinstance(item, (list, tuple)) or len(item) < 2:
            continue
        x = _finite(item[0])
        y = _finite(item[1])
        if x is None or y is None:
            continue
        if x < 0.0 or y < 0.0:
            continue
        pairs.append((x, y))
    return pairs


def _echo_arm(raw):
    try:
        arm = int(raw)
    except (TypeError, ValueError):
        return 0
    if isinstance(raw, bool):
        arm = int(raw)
    return arm if arm in (0, 1) else 0


def run(inputs):
    data = inputs if isinstance(inputs, dict) else {}

    arm = _echo_arm(data.get("arm"))
    left = _finite(data.get("left_pad_angle_rad"))
    right = _finite(data.get("right_pad_angle_rad"))
    closed = _finite(data.get("closed_limit_rad"))
    if closed is None:
        closed = 0.0
    opened = _finite(data.get("open_limit_rad"))
    if opened is None:
        opened = 0.044
    resolution = _finite(data.get("finger_telemetry_resolution_rad"))
    timestamp = _finite(data.get("measurement_timestamp_s"))
    diameter = _finite(data.get("measured_bar_diameter_m"))
    diameter_sigma = _finite(data.get("measured_bar_diameter_sigma_m"))

    raw_samples = data.get("calibration_samples_rad_m")
    samples_public = raw_samples is not None
    pairs = _valid_samples(raw_samples)
    count = len(pairs)
    sxx = sum(x * x for x, _ in pairs)
    sxy = sum(x * y for x, y in pairs)

    theta = None if (left is None or right is None) else left + right

    # (a)-(e) availability precedence for pad_gap_m and pad_gap_sigma_m, first match wins
    pair_reason = None
    if left is None or right is None:
        pair_reason = "finger_telemetry_missing"
    elif (left < closed - _LIMIT_TOL_RAD) or (left > opened + _LIMIT_TOL_RAD) \
            or (right < closed - _LIMIT_TOL_RAD) or (right > opened + _LIMIT_TOL_RAD):
        pair_reason = "angle_outside_declared_limits"
    elif not samples_public:
        pair_reason = "gripper_calibration_not_public"
    elif count < 2 or sxx <= 0.0:
        pair_reason = "calibration_insufficient_samples"
    else:
        xs = [x for x, _ in pairs]
        if theta < min(xs) - _RANGE_TOL_RAD or theta > max(xs) + _RANGE_TOL_RAD:
            pair_reason = "angle_outside_calibrated_range"

    # zero-intercept gain and its standard error from the residual scatter
    if samples_public and count >= 2 and sxx > 0.0:
        calibration_source = "empirical_linear_fit"
        gain = sxy / sxx
        rss = sum((y - gain * x) ** 2 for x, y in pairs)
        sigma_gain = math.sqrt(rss / ((count - 1) * sxx))
    else:
        calibration_source = "none"
        gain = None
        sigma_gain = None

    if not samples_public:
        valid_range = None
        valid_range_reason = "gripper_calibration_not_public"
    elif count < 2 or sxx <= 0.0:
        valid_range = None
        valid_range_reason = "calibration_insufficient_samples"
    else:
        xs = [x for x, _ in pairs]
        valid_range = [min(xs), max(xs)]
        valid_range_reason = None

    if pair_reason is None:
        pad_gap = gain * theta
        variance = (theta * sigma_gain) ** 2
        if resolution is not None:
            variance += (gain * resolution / math.sqrt(_QUANT_DIVISOR)) ** 2
        pad_gap_sigma = math.sqrt(variance)
    else:
        pad_gap = None
        pad_gap_sigma = None

    # measured circular cross-section: required pad gap equals the diameter
    if diameter is None:
        required_gap = None
        required_gap_reason = "object_cross_section_missing"
        required_sigma = None
        required_sigma_reason = "object_cross_section_missing"
    else:
        required_gap = diameter
        required_gap_reason = None
        if diameter_sigma is None:
            required_sigma = None
            required_sigma_reason = "cross_section_uncertainty_missing"
        else:
            required_sigma = diameter_sigma
            required_sigma_reason = None

    if pair_reason is not None:
        margin = None
        margin_sigma = None
        margin_reason = pair_reason
        margin_sigma_reason = pair_reason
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
        "required_pad_gap_m": required_gap,
        "required_pad_gap_sigma_m": required_sigma,
        "aperture_margin_m": margin,
        "aperture_margin_sigma_m": margin_sigma,
        "decision": decision,
        "measurement_timestamp_s": timestamp,
        "unavailable_reason": {
            "left_pad_angle_rad": None if left is not None else "finger_telemetry_missing",
            "right_pad_angle_rad": None if right is not None else "finger_telemetry_missing",
            "pad_gap_m": pair_reason,
            "pad_gap_sigma_m": pair_reason,
            "valid_angle_range_rad": valid_range_reason,
            "required_pad_gap_m": required_gap_reason,
            "required_pad_gap_sigma_m": required_sigma_reason,
            "aperture_margin_m": margin_reason,
            "aperture_margin_sigma_m": margin_sigma_reason,
            "measurement_timestamp_s": None if timestamp is not None else "timestamp_missing",
        },
    }
