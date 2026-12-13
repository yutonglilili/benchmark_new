import math


def run(inputs):
    STROKE_TOL_RAD = 1e-9
    RANGE_TOL_RAD = 1e-12
    QUANTIZATION_DIVISOR = 6.0
    MIN_SAMPLES = 2
    MAX_GAP_CALLS = 8

    def as_float(value):
        if value is None or isinstance(value, bool):
            return None
        if not isinstance(value, (int, float)):
            return None
        number = float(value)
        if not math.isfinite(number):
            return None
        return number

    def as_vector(value):
        if not isinstance(value, (list, tuple)) or len(value) != 3:
            return None
        out = []
        for item in value:
            number = as_float(item)
            if number is None:
                return None
            out.append(number)
        return out

    def as_text(value):
        if isinstance(value, str) and value:
            return value
        return None

    left = as_float(inputs.get("left_pad_angle_rad"))
    right = as_float(inputs.get("right_pad_angle_rad"))
    closed_limit = as_float(inputs.get("closed_limit_rad"))
    open_limit = as_float(inputs.get("open_limit_rad"))
    resolution = as_float(inputs.get("finger_telemetry_resolution_rad"))
    stamp = as_float(inputs.get("measurement_timestamp_s"))
    commanded = as_float(inputs.get("commanded_total_aperture_rad"))
    centre_in = as_vector(inputs.get("handle_center_m"))
    axis_in = as_vector(inputs.get("bar_axis_unit"))
    radius_in = as_float(inputs.get("bar_radius_m"))
    radius_sigma_in = as_float(inputs.get("bar_radius_sigma_m"))
    gap_calls_in = inputs.get("bar_observation_gap_calls")
    if isinstance(gap_calls_in, bool) or not isinstance(gap_calls_in, int):
        gap_calls_in = None
    status = inputs.get("bar_observation_status")
    track_in = as_text(inputs.get("bar_track_id"))
    expected_track = as_text(inputs.get("expected_bar_track_id"))
    calib_id_in = as_text(inputs.get("calibration_id"))
    calib_stamp_in = as_float(inputs.get("calibration_timestamp_s"))
    samples_in = inputs.get("calibration_samples_rad_m")

    fit_state = "not_public"
    gain = None
    gain_sigma = None
    sample_min = None
    sample_max = None
    if samples_in is not None:
        points = []
        if isinstance(samples_in, (list, tuple)):
            for pair in samples_in:
                if not isinstance(pair, (list, tuple)) or len(pair) != 2:
                    continue
                px = as_float(pair[0])
                py = as_float(pair[1])
                if px is None or py is None or px < 0.0 or py < 0.0:
                    continue
                points.append((px, py))
        count = len(points)
        sxx = 0.0
        for px, _py in points:
            sxx += px * px
        if count < MIN_SAMPLES or sxx <= 0.0:
            fit_state = "insufficient"
        else:
            sxy = 0.0
            for px, py in points:
                sxy += px * py
            gain = sxy / sxx
            rss = 0.0
            for px, py in points:
                residual = py - gain * px
                rss += residual * residual
            gain_sigma = math.sqrt(rss / ((count - 1) * sxx))
            sample_min = min(px for px, _py in points)
            sample_max = max(px for px, _py in points)
            fit_state = "usable"

    theta = None
    pad_gap = None
    pad_gap_sigma = None
    pad_reason = None
    if left is None or right is None:
        pad_reason = "finger_telemetry_missing"
    else:
        theta = left + right
        if (closed_limit is None or open_limit is None
                or left < closed_limit - STROKE_TOL_RAD
                or left > open_limit + STROKE_TOL_RAD
                or right < closed_limit - STROKE_TOL_RAD
                or right > open_limit + STROKE_TOL_RAD):
            pad_reason = "angle_outside_declared_limits"
        elif fit_state == "not_public":
            pad_reason = "gripper_calibration_not_public"
        elif fit_state == "insufficient":
            pad_reason = "calibration_insufficient_samples"
        elif calib_id_in is None or calib_stamp_in is None:
            pad_reason = "calibration_provenance_missing"
        elif theta < sample_min - RANGE_TOL_RAD or theta > sample_max + RANGE_TOL_RAD:
            pad_reason = "angle_outside_calibrated_range"
        else:
            pad_gap = gain * theta
            variance = (theta * gain_sigma) ** 2
            if resolution is not None:
                variance += (gain * resolution / math.sqrt(QUANTIZATION_DIVISOR)) ** 2
            pad_gap_sigma = math.sqrt(variance)

    axis_norm_sq = None
    if axis_in is not None:
        axis_norm_sq = axis_in[0] * axis_in[0] + axis_in[1] * axis_in[1] + axis_in[2] * axis_in[2]

    bar_reason = None
    if status == "too_old":
        bar_reason = "bar_observation_stale"
    elif status == "invalidated":
        bar_reason = "bar_observation_invalidated"
    elif status == "missing" or status == "order_unavailable":
        bar_reason = "bar_geometry_missing"
    elif gap_calls_in is not None and gap_calls_in > MAX_GAP_CALLS:
        bar_reason = "bar_observation_stale"
    elif track_in is not None and expected_track is not None and track_in != expected_track:
        bar_reason = "bar_track_mismatch"
    elif radius_in is None or radius_in <= 0.0:
        bar_reason = "bar_geometry_missing"

    if bar_reason is not None:
        centre_out = None
        centre_reason = bar_reason
        axis_out = None
        axis_reason = bar_reason
        radius_out = None
        radius_reason = bar_reason
        required_gap = None
        required_reason = bar_reason
        required_sigma = None
        required_sigma_reason = bar_reason
    else:
        radius_out = radius_in
        radius_reason = None
        required_gap = 2.0 * radius_in
        required_reason = None
        if radius_sigma_in is None:
            required_sigma = None
            required_sigma_reason = "cross_section_uncertainty_missing"
        else:
            required_sigma = 2.0 * radius_sigma_in
            required_sigma_reason = None
        if centre_in is None:
            centre_out = None
            centre_reason = "bar_geometry_missing"
        else:
            centre_out = list(centre_in)
            centre_reason = None
        if axis_in is None or axis_norm_sq == 0.0:
            axis_out = None
            axis_reason = "bar_geometry_missing"
        else:
            axis_out = list(axis_in)
            axis_reason = None

    margin = None
    margin_sigma = None
    if pad_gap is None:
        margin_reason = pad_reason
        margin_sigma_reason = pad_reason
    elif bar_reason is not None:
        margin_reason = bar_reason
        margin_sigma_reason = bar_reason
    else:
        margin = pad_gap - required_gap
        margin_reason = None
        if required_sigma is None:
            margin_sigma_reason = "cross_section_uncertainty_missing"
        else:
            margin_sigma = math.sqrt(pad_gap_sigma * pad_gap_sigma + required_sigma * required_sigma)
            margin_sigma_reason = None

    if margin is None:
        decision = "unknown"
    elif margin > 0.0:
        if margin_sigma is not None and margin > margin_sigma:
            decision = "admit"
        else:
            decision = "marginal"
    else:
        decision = "too_narrow"

    if theta is None:
        residual = None
        residual_reason = "finger_telemetry_missing"
    elif commanded is None:
        residual = None
        residual_reason = "commanded_aperture_unavailable"
    else:
        residual = theta - commanded
        residual_reason = None

    if fit_state == "not_public":
        calib_stage_reason = "gripper_calibration_not_public"
    elif fit_state == "insufficient":
        calib_stage_reason = "calibration_insufficient_samples"
    else:
        calib_stage_reason = "calibration_provenance_missing"

    calib_id_out = calib_id_in
    calib_id_reason = None if calib_id_in is not None else calib_stage_reason
    calib_stamp_out = calib_stamp_in
    calib_stamp_reason = None if calib_stamp_in is not None else calib_stage_reason

    if fit_state == "usable":
        valid_range = [sample_min, sample_max]
        valid_range_reason = None
    elif fit_state == "not_public":
        valid_range = None
        valid_range_reason = "gripper_calibration_not_public"
    else:
        valid_range = None
        valid_range_reason = "calibration_insufficient_samples"

    if fit_state == "usable" and calib_id_in is not None and calib_stamp_in is not None:
        calibration_source = "empirical_linear_fit"
    else:
        calibration_source = "none"

    gap_calls_out = gap_calls_in
    gap_calls_reason = None if gap_calls_in is not None else "bar_observation_age_unknown"

    if track_in is not None and expected_track is not None:
        track_match = track_in == expected_track
        track_match_reason = None
    else:
        track_match = None
        track_match_reason = "track_id_not_public"

    stamp_out = stamp
    stamp_reason = None if stamp is not None else "timestamp_missing"
    commanded_out = commanded
    commanded_reason = None if commanded is not None else "commanded_aperture_unavailable"

    return {
        "arm": inputs.get("arm"),
        "left_pad_angle_rad": left,
        "right_pad_angle_rad": right,
        "commanded_total_aperture_rad": commanded_out,
        "aperture_command_residual_rad": residual,
        "handle_center_m": centre_out,
        "bar_axis_unit": axis_out,
        "bar_radius_m": radius_out,
        "required_pad_gap_m": required_gap,
        "required_pad_gap_sigma_m": required_sigma,
        "pad_gap_m": pad_gap,
        "pad_gap_sigma_m": pad_gap_sigma,
        "aperture_margin_m": margin,
        "aperture_margin_sigma_m": margin_sigma,
        "decision": decision,
        "calibration_source": calibration_source,
        "calibration_id": calib_id_out,
        "calibration_timestamp_s": calib_stamp_out,
        "valid_angle_range_rad": valid_range,
        "bar_observation_gap_calls": gap_calls_out,
        "bar_track_match": track_match,
        "measurement_timestamp_s": stamp_out,
        "unavailable_reason": {
            "left_pad_angle_rad": None if left is not None else "finger_telemetry_missing",
            "right_pad_angle_rad": None if right is not None else "finger_telemetry_missing",
            "commanded_total_aperture_rad": commanded_reason,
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
            "calibration_id": calib_id_reason,
            "calibration_timestamp_s": calib_stamp_reason,
            "valid_angle_range_rad": valid_range_reason,
            "bar_observation_gap_calls": gap_calls_reason,
            "bar_track_match": track_match_reason,
            "measurement_timestamp_s": stamp_reason,
        },
    }
