import math


STROKE_TOL = 1e-9
RANGE_TOL = 1e-12
VAR_DIVISOR = 6.0
MIN_SAMPLES = 2
MAX_GAP_CALLS = 8


def _number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def _vector3(value):
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        return None
    out = []
    for item in value:
        number = _number(item)
        if number is None:
            return None
        out.append(number)
    return out


def _label(value):
    if isinstance(value, str) and value:
        return value
    return None


def _q(value, reason):
    if value is not None:
        return {"value": value, "reason": None}
    return {"value": None, "reason": reason}


def _calibration(samples):
    record = {"state": "absent", "gain": None, "sigma": None, "low": None, "high": None}
    if samples is None:
        return record
    pts = []
    if isinstance(samples, (list, tuple)):
        for pair in samples:
            if not isinstance(pair, (list, tuple)) or len(pair) != 2:
                continue
            x = _number(pair[0])
            y = _number(pair[1])
            if x is None or y is None:
                continue
            if x < 0.0 or y < 0.0:
                continue
            pts.append((x, y))
    sxx = 0.0
    for x, _y in pts:
        sxx += x * x
    if len(pts) < MIN_SAMPLES or sxx <= 0.0:
        record["state"] = "unfit"
        return record
    sxy = 0.0
    for x, y in pts:
        sxy += x * y
    gain = sxy / sxx
    rss = 0.0
    for x, y in pts:
        residual = y - gain * x
        rss += residual * residual
    record["state"] = "fit"
    record["gain"] = gain
    record["sigma"] = math.sqrt(rss / ((len(pts) - 1) * sxx))
    record["low"] = min(pair[0] for pair in pts)
    record["high"] = max(pair[0] for pair in pts)
    return record


def _gap_quantities(inputs, cal):
    left = _number(inputs.get("left_pad_angle_rad"))
    right = _number(inputs.get("right_pad_angle_rad"))
    resolution = _number(inputs.get("finger_telemetry_resolution_rad"))
    low_limit = _number(inputs.get("closed_limit_rad"))
    high_limit = _number(inputs.get("open_limit_rad"))
    calib_id = _label(inputs.get("calibration_id"))
    calib_stamp = _number(inputs.get("calibration_timestamp_s"))
    out = {
        "left": left,
        "right": right,
        "theta": None,
        "commanded": _number(inputs.get("commanded_total_aperture_rad")),
    }
    if left is None or right is None:
        out["gap"] = _q(None, "finger_telemetry_missing")
        out["sigma"] = _q(None, "finger_telemetry_missing")
        return out
    theta = left + right
    out["theta"] = theta
    reason = None
    if (low_limit is None or high_limit is None
            or left < low_limit - STROKE_TOL or left > high_limit + STROKE_TOL
            or right < low_limit - STROKE_TOL or right > high_limit + STROKE_TOL):
        reason = "angle_outside_declared_limits"
    elif cal["state"] == "absent":
        reason = "gripper_calibration_not_public"
    elif cal["state"] == "unfit":
        reason = "calibration_insufficient_samples"
    elif calib_id is None or calib_stamp is None:
        reason = "calibration_provenance_missing"
    elif theta < cal["low"] - RANGE_TOL or theta > cal["high"] + RANGE_TOL:
        reason = "angle_outside_calibrated_range"
    if reason is not None:
        out["gap"] = _q(None, reason)
        out["sigma"] = _q(None, reason)
        return out
    variance = (theta * cal["sigma"]) ** 2
    if resolution is not None:
        variance += (cal["gain"] * resolution / math.sqrt(VAR_DIVISOR)) ** 2
    out["gap"] = _q(cal["gain"] * theta, None)
    out["sigma"] = _q(math.sqrt(variance), None)
    return out


def _bar_quantities(inputs):
    radius = _number(inputs.get("bar_radius_m"))
    radius_sigma = _number(inputs.get("bar_radius_sigma_m"))
    gap_calls = inputs.get("bar_observation_gap_calls")
    if isinstance(gap_calls, bool) or not isinstance(gap_calls, int):
        gap_calls = None
    track = _label(inputs.get("bar_track_id"))
    expected = _label(inputs.get("expected_bar_track_id"))
    centre = _vector3(inputs.get("handle_center_m"))
    axis = _vector3(inputs.get("bar_axis_unit"))
    status = inputs.get("bar_observation_status")

    reason = None
    if status == "too_old":
        reason = "bar_observation_stale"
    elif status == "invalidated":
        reason = "bar_observation_invalidated"
    elif status == "missing" or status == "order_unavailable":
        reason = "bar_geometry_missing"
    elif gap_calls is not None and gap_calls > MAX_GAP_CALLS:
        reason = "bar_observation_stale"
    elif track is not None and expected is not None and track != expected:
        reason = "bar_track_mismatch"
    elif radius is None or radius <= 0.0:
        reason = "bar_geometry_missing"

    out = {"gap_calls": gap_calls, "track": track, "expected": expected}
    if reason is not None:
        out["centre"] = _q(None, reason)
        out["axis"] = _q(None, reason)
        out["radius"] = _q(None, reason)
        out["required"] = _q(None, reason)
        out["required_sigma"] = _q(None, reason)
        return out
    out["radius"] = _q(radius, None)
    out["required"] = _q(2.0 * radius, None)
    if radius_sigma is None:
        out["required_sigma"] = _q(None, "cross_section_uncertainty_missing")
    else:
        out["required_sigma"] = _q(2.0 * radius_sigma, None)
    if centre is None:
        out["centre"] = _q(None, "bar_geometry_missing")
    else:
        out["centre"] = _q(list(centre), None)
    if axis is None:
        out["axis"] = _q(None, "bar_geometry_missing")
    else:
        norm_sq = axis[0] * axis[0] + axis[1] * axis[1] + axis[2] * axis[2]
        if norm_sq > 0.0:
            out["axis"] = _q(list(axis), None)
        else:
            out["axis"] = _q(None, "bar_geometry_missing")
    return out


def _combine(gap, gap_sigma, required, required_sigma):
    if gap["value"] is None:
        return _q(None, gap["reason"]), _q(None, gap["reason"]), "unknown"
    if required["value"] is None:
        return _q(None, required["reason"]), _q(None, required["reason"]), "unknown"
    margin_value = gap["value"] - required["value"]
    if gap_sigma["value"] is None:
        sigma = _q(None, gap_sigma["reason"])
    elif required_sigma["value"] is None:
        sigma = _q(None, required_sigma["reason"])
    else:
        sigma = _q(math.sqrt(gap_sigma["value"] ** 2 + required_sigma["value"] ** 2), None)
    if margin_value > 0.0 and sigma["value"] is not None and margin_value > sigma["value"]:
        decision = "admit"
    elif margin_value > 0.0:
        decision = "marginal"
    else:
        decision = "too_narrow"
    return _q(margin_value, None), sigma, decision


def run(inputs):
    cal = _calibration(inputs.get("calibration_samples_rad_m"))
    gap = _gap_quantities(inputs, cal)
    bar = _bar_quantities(inputs)
    margin, margin_sigma, decision = _combine(gap["gap"], gap["sigma"], bar["required"], bar["required_sigma"])

    calib_id = _label(inputs.get("calibration_id"))
    calib_stamp = _number(inputs.get("calibration_timestamp_s"))
    if cal["state"] == "absent":
        stage_reason = "gripper_calibration_not_public"
    elif cal["state"] == "unfit":
        stage_reason = "calibration_insufficient_samples"
    else:
        stage_reason = "calibration_provenance_missing"

    if cal["state"] == "fit":
        valid_range = _q([cal["low"], cal["high"]], None)
    elif cal["state"] == "absent":
        valid_range = _q(None, "gripper_calibration_not_public")
    else:
        valid_range = _q(None, "calibration_insufficient_samples")

    if cal["state"] == "fit" and calib_id is not None and calib_stamp is not None:
        source = "empirical_linear_fit"
    else:
        source = "none"

    stamp = _number(inputs.get("measurement_timestamp_s"))
    theta = gap["theta"]
    commanded = gap["commanded"]
    if theta is None:
        residual = _q(None, "finger_telemetry_missing")
    elif commanded is None:
        residual = _q(None, "commanded_aperture_unavailable")
    else:
        residual = _q(theta - commanded, None)

    if bar["track"] is not None and bar["expected"] is not None:
        track_match = _q(bar["track"] == bar["expected"], None)
    else:
        track_match = _q(None, "track_id_not_public")

    return {
        "arm": inputs.get("arm"),
        "left_pad_angle_rad": gap["left"],
        "right_pad_angle_rad": gap["right"],
        "commanded_total_aperture_rad": commanded,
        "aperture_command_residual_rad": residual["value"],
        "handle_center_m": bar["centre"]["value"],
        "bar_axis_unit": bar["axis"]["value"],
        "bar_radius_m": bar["radius"]["value"],
        "required_pad_gap_m": bar["required"]["value"],
        "required_pad_gap_sigma_m": bar["required_sigma"]["value"],
        "pad_gap_m": gap["gap"]["value"],
        "pad_gap_sigma_m": gap["sigma"]["value"],
        "aperture_margin_m": margin["value"],
        "aperture_margin_sigma_m": margin_sigma["value"],
        "decision": decision,
        "calibration_source": source,
        "calibration_id": calib_id,
        "calibration_timestamp_s": calib_stamp,
        "valid_angle_range_rad": valid_range["value"],
        "bar_observation_gap_calls": bar["gap_calls"],
        "bar_track_match": track_match["value"],
        "measurement_timestamp_s": stamp,
        "unavailable_reason": {
            "left_pad_angle_rad": None if gap["left"] is not None else "finger_telemetry_missing",
            "right_pad_angle_rad": None if gap["right"] is not None else "finger_telemetry_missing",
            "commanded_total_aperture_rad": None if commanded is not None else "commanded_aperture_unavailable",
            "aperture_command_residual_rad": residual["reason"],
            "handle_center_m": bar["centre"]["reason"],
            "bar_axis_unit": bar["axis"]["reason"],
            "bar_radius_m": bar["radius"]["reason"],
            "required_pad_gap_m": bar["required"]["reason"],
            "required_pad_gap_sigma_m": bar["required_sigma"]["reason"],
            "pad_gap_m": gap["gap"]["reason"],
            "pad_gap_sigma_m": gap["sigma"]["reason"],
            "aperture_margin_m": margin["reason"],
            "aperture_margin_sigma_m": margin_sigma["reason"],
            "calibration_id": None if calib_id is not None else stage_reason,
            "calibration_timestamp_s": None if calib_stamp is not None else stage_reason,
            "valid_angle_range_rad": valid_range["reason"],
            "bar_observation_gap_calls": None if bar["gap_calls"] is not None else "bar_observation_age_unknown",
            "bar_track_match": track_match["reason"],
            "measurement_timestamp_s": None if stamp is not None else "timestamp_missing",
        },
    }
