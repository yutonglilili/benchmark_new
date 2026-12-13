import math

MIN_CALIBRATION_SAMPLES = 2
STROKE_LIMIT_TOL_RAD = 1e-9
CALIBRATED_RANGE_TOL_RAD = 1e-12
QUANTIZATION_VARIANCE_DIVISOR = 6.0
MAX_BAR_OBSERVATION_GAP_CALLS = 8

REASON_KEYS = [
    "left_pad_angle_rad",
    "right_pad_angle_rad",
    "commanded_total_aperture_rad",
    "aperture_command_residual_rad",
    "handle_center_m",
    "bar_axis_unit",
    "bar_radius_m",
    "required_pad_gap_m",
    "required_pad_gap_sigma_m",
    "pad_gap_m",
    "pad_gap_sigma_m",
    "aperture_margin_m",
    "aperture_margin_sigma_m",
    "calibration_id",
    "calibration_timestamp_s",
    "valid_angle_range_rad",
    "bar_observation_gap_calls",
    "bar_track_match",
    "measurement_timestamp_s",
]


def _seq(value):
    if hasattr(value, "tolist"):
        try:
            return value.tolist()
        except Exception:
            return None
    return value


def _finite(value):
    if isinstance(value, bool):
        return False
    if isinstance(value, (int, float)):
        try:
            return math.isfinite(float(value))
        except (OverflowError, ValueError):
            return False
    return False


def _num(value):
    return float(value) if _finite(value) else None


def _vec(value, length):
    value = _seq(value)
    if not isinstance(value, (list, tuple)) or len(value) != length:
        return None
    if not all(_finite(item) for item in value):
        return None
    return [float(item) for item in value]


def _unit_vector(value):
    vec = _vec(value, 3)
    if vec is None:
        return None
    norm = math.sqrt(sum(item * item for item in vec))
    if not math.isfinite(norm) or norm <= 0.0:
        return None
    return vec


def _text(value):
    if isinstance(value, str) and value.strip():
        return value
    return None


def _case_inputs(case):
    inputs = getattr(case, "inputs", None)
    if inputs is None and isinstance(case, dict):
        inputs = case.get("inputs")
    if not isinstance(inputs, dict):
        raise KeyError("case inputs unavailable")
    return inputs


def _calibration_fit(samples):
    samples = _seq(samples)
    fit = {"present": isinstance(samples, (list, tuple)), "fitted": False,
           "k": None, "sigma_k": None, "xmin": None, "xmax": None}
    if not fit["present"]:
        return fit
    valid = []
    for pair in samples:
        pair = _seq(pair)
        if isinstance(pair, (list, tuple)) and len(pair) == 2:
            x, y = pair[0], pair[1]
            if _finite(x) and _finite(y):
                xf, yf = float(x), float(y)
                if xf >= 0.0 and yf >= 0.0:
                    valid.append((xf, yf))
    if len(valid) < MIN_CALIBRATION_SAMPLES:
        return fit
    sxx = sum(x * x for x, _ in valid)
    if sxx <= 0.0:
        return fit
    sxy = sum(x * y for x, y in valid)
    k = sxy / sxx
    rss = sum((y - k * x) ** 2 for x, y in valid)
    fit["fitted"] = True
    fit["k"] = k
    fit["sigma_k"] = math.sqrt(max(rss, 0.0) / ((len(valid) - 1) * sxx))
    xs = [x for x, _ in valid]
    fit["xmin"] = min(xs)
    fit["xmax"] = max(xs)
    return fit


def _evaluate(inputs):
    reasons = {key: None for key in REASON_KEYS}

    arm_raw = inputs.get("arm")
    arm = int(arm_raw) if _finite(arm_raw) and int(arm_raw) in (0, 1) else 0
    left = _num(inputs.get("left_pad_angle_rad"))
    right = _num(inputs.get("right_pad_angle_rad"))
    closed = _num(inputs.get("closed_limit_rad"))
    opened = _num(inputs.get("open_limit_rad"))
    closed = 0.0 if closed is None else closed
    opened = 0.0 if opened is None else opened
    resolution = _num(inputs.get("finger_telemetry_resolution_rad"))
    commanded = _num(inputs.get("commanded_total_aperture_rad"))
    stamp = _num(inputs.get("measurement_timestamp_s"))

    fit = _calibration_fit(inputs.get("calibration_samples_rad_m"))
    cal_id = _text(inputs.get("calibration_id"))
    cal_stamp = _num(inputs.get("calibration_timestamp_s"))

    theta = None
    pad_reason = None
    if left is None or right is None:
        pad_reason = "finger_telemetry_missing"
    else:
        theta = left + right
        low = closed - STROKE_LIMIT_TOL_RAD
        high = opened + STROKE_LIMIT_TOL_RAD
        if not (low <= left <= high and low <= right <= high):
            pad_reason = "angle_outside_declared_limits"

    if fit["present"] is False:
        cal_reason = "gripper_calibration_not_public"
    elif fit["fitted"] is False:
        cal_reason = "calibration_insufficient_samples"
    elif cal_id is None or cal_stamp is None:
        cal_reason = "calibration_provenance_missing"
    else:
        cal_reason = None

    pad_gap = None
    pad_sigma = None
    if pad_reason is None:
        if cal_reason is not None:
            pad_reason = cal_reason
        elif not (fit["xmin"] - CALIBRATED_RANGE_TOL_RAD <= theta <= fit["xmax"] + CALIBRATED_RANGE_TOL_RAD):
            pad_reason = "angle_outside_calibrated_range"
        else:
            pad_gap = fit["k"] * theta
            variance = (theta * fit["sigma_k"]) ** 2
            if resolution is not None:
                variance += (fit["k"] * resolution / math.sqrt(QUANTIZATION_VARIANCE_DIVISOR)) ** 2
            pad_sigma = math.sqrt(variance)
    if pad_gap is None:
        reasons["pad_gap_m"] = pad_reason
        reasons["pad_gap_sigma_m"] = pad_reason

    status_raw = inputs.get("bar_observation_status")
    status = status_raw if isinstance(status_raw, str) else "missing"
    gap_raw = inputs.get("bar_observation_gap_calls")
    if isinstance(gap_raw, int) and not isinstance(gap_raw, bool):
        gap_calls = int(gap_raw)
    elif _finite(gap_raw):
        gap_calls = int(round(float(gap_raw)))
    else:
        gap_calls = None
    radius = _num(inputs.get("bar_radius_m"))
    radius_sigma = _num(inputs.get("bar_radius_sigma_m"))
    center = _vec(inputs.get("handle_center_m"), 3)
    axis = _unit_vector(inputs.get("bar_axis_unit"))
    track = _text(inputs.get("bar_track_id"))
    expected_track = _text(inputs.get("expected_bar_track_id"))

    bar_reason = None
    if status == "too_old":
        bar_reason = "bar_observation_stale"
    elif status == "invalidated":
        bar_reason = "bar_observation_invalidated"
    elif status in ("missing", "order_unavailable"):
        bar_reason = "bar_geometry_missing"
    elif gap_calls is not None and gap_calls > MAX_BAR_OBSERVATION_GAP_CALLS:
        bar_reason = "bar_observation_stale"
    elif track is not None and expected_track is not None and track != expected_track:
        bar_reason = "bar_track_mismatch"
    elif radius is None or radius <= 0.0:
        bar_reason = "bar_geometry_missing"

    center_out = None
    axis_out = None
    radius_out = None
    required = None
    required_sigma = None
    if bar_reason is None:
        required = 2.0 * radius
        radius_out = radius
        if radius_sigma is None:
            reasons["required_pad_gap_sigma_m"] = "cross_section_uncertainty_missing"
        else:
            required_sigma = 2.0 * radius_sigma
        if center is None:
            reasons["handle_center_m"] = "bar_geometry_missing"
        else:
            center_out = center
        if axis is None:
            reasons["bar_axis_unit"] = "bar_geometry_missing"
        else:
            axis_out = axis
    else:
        reasons["handle_center_m"] = bar_reason
        reasons["bar_axis_unit"] = bar_reason
        reasons["bar_radius_m"] = bar_reason
        reasons["required_pad_gap_m"] = bar_reason
        reasons["required_pad_gap_sigma_m"] = bar_reason

    margin = None
    margin_sigma = None
    if pad_gap is None:
        reasons["aperture_margin_m"] = pad_reason
        reasons["aperture_margin_sigma_m"] = pad_reason
    elif required is None:
        reasons["aperture_margin_m"] = bar_reason
        reasons["aperture_margin_sigma_m"] = bar_reason
    else:
        margin = pad_gap - required
        if required_sigma is None:
            reasons["aperture_margin_sigma_m"] = "cross_section_uncertainty_missing"
        else:
            margin_sigma = math.sqrt(pad_sigma * pad_sigma + required_sigma * required_sigma)

    if margin is None:
        decision = "unknown"
    elif margin <= 0.0:
        decision = "too_narrow"
    elif margin_sigma is None or margin <= margin_sigma:
        decision = "marginal"
    else:
        decision = "admit"

    if left is None:
        reasons["left_pad_angle_rad"] = "finger_telemetry_missing"
    if right is None:
        reasons["right_pad_angle_rad"] = "finger_telemetry_missing"
    if commanded is None:
        reasons["commanded_total_aperture_rad"] = "commanded_aperture_unavailable"
    if left is None or right is None:
        residual = None
        reasons["aperture_command_residual_rad"] = "finger_telemetry_missing"
    elif commanded is None:
        residual = None
        reasons["aperture_command_residual_rad"] = "commanded_aperture_unavailable"
    else:
        residual = (left + right) - commanded

    if fit["present"] is False:
        calibration_id_out = None
        calibration_stamp_out = None
        valid_range = None
        calibration_source = "none"
        reasons["calibration_id"] = "gripper_calibration_not_public"
        reasons["calibration_timestamp_s"] = "gripper_calibration_not_public"
        reasons["valid_angle_range_rad"] = "gripper_calibration_not_public"
    elif fit["fitted"] is False:
        calibration_id_out = None
        calibration_stamp_out = None
        valid_range = None
        calibration_source = "none"
        reasons["calibration_id"] = "calibration_insufficient_samples"
        reasons["calibration_timestamp_s"] = "calibration_insufficient_samples"
        reasons["valid_angle_range_rad"] = "calibration_insufficient_samples"
    else:
        calibration_source = "empirical_linear_fit"
        valid_range = [fit["xmin"], fit["xmax"]]
        if cal_id is None:
            calibration_id_out = None
            calibration_source = "none"
            reasons["calibration_id"] = "calibration_provenance_missing"
        else:
            calibration_id_out = cal_id
        if cal_stamp is None:
            calibration_stamp_out = None
            calibration_source = "none"
            reasons["calibration_timestamp_s"] = "calibration_provenance_missing"
        else:
            calibration_stamp_out = cal_stamp

    if gap_calls is None:
        reasons["bar_observation_gap_calls"] = "bar_observation_age_unknown"
    if track is not None and expected_track is not None:
        track_match = track == expected_track
    else:
        track_match = None
        reasons["bar_track_match"] = "track_id_not_public"
    if stamp is None:
        reasons["measurement_timestamp_s"] = "timestamp_missing"

    return {
        "arm": arm,
        "left_pad_angle_rad": left,
        "right_pad_angle_rad": right,
        "commanded_total_aperture_rad": commanded,
        "aperture_command_residual_rad": residual,
        "handle_center_m": center_out,
        "bar_axis_unit": axis_out,
        "bar_radius_m": radius_out,
        "required_pad_gap_m": required,
        "required_pad_gap_sigma_m": required_sigma,
        "pad_gap_m": pad_gap,
        "pad_gap_sigma_m": pad_sigma,
        "aperture_margin_m": margin,
        "aperture_margin_sigma_m": margin_sigma,
        "decision": decision,
        "calibration_source": calibration_source,
        "calibration_id": calibration_id_out,
        "calibration_timestamp_s": calibration_stamp_out,
        "valid_angle_range_rad": valid_range,
        "bar_observation_gap_calls": gap_calls,
        "bar_track_match": track_match,
        "measurement_timestamp_s": stamp,
        "unavailable_reason": reasons,
    }


def classify_case(case, api):
    try:
        inputs = _case_inputs(case)
    except KeyError:
        return {"evaluation_status": "unscorable", "reason": "public inputs unavailable"}
    if not inputs:
        return {"evaluation_status": "unscorable", "reason": "public inputs unavailable"}
    return {"evaluation_status": "quality",
            "reason": "measured pad telemetry, one prior bar cloud and a declared per-gripper calibration are the independent evidence"}


def expected_output(case, api):
    return _evaluate(_case_inputs(case))


# Host-generated deterministic comparison; scientific settings in critic.json.
from types import SimpleNamespace as _HostCase
from critic_math import compare_expected as _host_compare
from validation import validate_output as _host_validate_output
_HOST_OUTPUT_SCHEMA = {'normal': {'type': 'object', 'additionalProperties': False, 'required': ['arm', 'left_pad_angle_rad', 'right_pad_angle_rad', 'commanded_total_aperture_rad', 'aperture_command_residual_rad', 'handle_center_m', 'bar_axis_unit', 'bar_radius_m', 'required_pad_gap_m', 'required_pad_gap_sigma_m', 'pad_gap_m', 'pad_gap_sigma_m', 'aperture_margin_m', 'aperture_margin_sigma_m', 'decision', 'calibration_source', 'calibration_id', 'calibration_timestamp_s', 'valid_angle_range_rad', 'bar_observation_gap_calls', 'bar_track_match', 'measurement_timestamp_s', 'unavailable_reason'], 'properties': {'arm': {'enum': [0, 1]}, 'left_pad_angle_rad': {'type': ['number', 'null']}, 'right_pad_angle_rad': {'type': ['number', 'null']}, 'commanded_total_aperture_rad': {'type': ['number', 'null']}, 'aperture_command_residual_rad': {'type': ['number', 'null']}, 'handle_center_m': {'type': ['array', 'null'], 'items': {'type': 'number'}, 'minItems': 3, 'maxItems': 3}, 'bar_axis_unit': {'type': ['array', 'null'], 'items': {'type': 'number'}, 'minItems': 3, 'maxItems': 3}, 'bar_radius_m': {'type': ['number', 'null']}, 'required_pad_gap_m': {'type': ['number', 'null']}, 'required_pad_gap_sigma_m': {'type': ['number', 'null']}, 'pad_gap_m': {'type': ['number', 'null']}, 'pad_gap_sigma_m': {'type': ['number', 'null']}, 'aperture_margin_m': {'type': ['number', 'null']}, 'aperture_margin_sigma_m': {'type': ['number', 'null']}, 'decision': {'enum': ['admit', 'marginal', 'too_narrow', 'unknown']}, 'calibration_source': {'enum': ['empirical_linear_fit', 'none']}, 'calibration_id': {'type': ['string', 'null']}, 'calibration_timestamp_s': {'type': ['number', 'null']}, 'valid_angle_range_rad': {'type': ['array', 'null'], 'items': {'type': 'number'}, 'minItems': 2, 'maxItems': 2}, 'bar_observation_gap_calls': {'type': ['integer', 'null'], 'minimum': 0}, 'bar_track_match': {'type': ['boolean', 'null']}, 'measurement_timestamp_s': {'type': ['number', 'null']}, 'unavailable_reason': {'type': 'object', 'additionalProperties': False, 'required': ['left_pad_angle_rad', 'right_pad_angle_rad', 'commanded_total_aperture_rad', 'aperture_command_residual_rad', 'handle_center_m', 'bar_axis_unit', 'bar_radius_m', 'required_pad_gap_m', 'required_pad_gap_sigma_m', 'pad_gap_m', 'pad_gap_sigma_m', 'aperture_margin_m', 'aperture_margin_sigma_m', 'calibration_id', 'calibration_timestamp_s', 'valid_angle_range_rad', 'bar_observation_gap_calls', 'bar_track_match', 'measurement_timestamp_s'], 'properties': {'left_pad_angle_rad': {'enum': ['finger_telemetry_missing', None]}, 'right_pad_angle_rad': {'enum': ['finger_telemetry_missing', None]}, 'commanded_total_aperture_rad': {'enum': ['commanded_aperture_unavailable', None]}, 'aperture_command_residual_rad': {'enum': ['finger_telemetry_missing', 'commanded_aperture_unavailable', None]}, 'handle_center_m': {'enum': ['bar_observation_stale', 'bar_observation_invalidated', 'bar_track_mismatch', 'bar_geometry_missing', None]}, 'bar_axis_unit': {'enum': ['bar_observation_stale', 'bar_observation_invalidated', 'bar_track_mismatch', 'bar_geometry_missing', None]}, 'bar_radius_m': {'enum': ['bar_observation_stale', 'bar_observation_invalidated', 'bar_track_mismatch', 'bar_geometry_missing', None]}, 'required_pad_gap_m': {'enum': ['bar_observation_stale', 'bar_observation_invalidated', 'bar_track_mismatch', 'bar_geometry_missing', None]}, 'required_pad_gap_sigma_m': {'enum': ['bar_observation_stale', 'bar_observation_invalidated', 'bar_track_mismatch', 'bar_geometry_missing', 'cross_section_uncertainty_missing', None]}, 'pad_gap_m': {'enum': ['finger_telemetry_missing', 'angle_outside_declared_limits', 'gripper_calibration_not_public', 'calibration_insufficient_samples', 'calibration_provenance_missing', 'angle_outside_calibrated_range', None]}, 'pad_gap_sigma_m': {'enum': ['finger_telemetry_missing', 'angle_outside_declared_limits', 'gripper_calibration_not_public', 'calibration_insufficient_samples', 'calibration_provenance_missing', 'angle_outside_calibrated_range', None]}, 'aperture_margin_m': {'enum': ['finger_telemetry_missing', 'angle_outside_declared_limits', 'gripper_calibration_not_public', 'calibration_insufficient_samples', 'calibration_provenance_missing', 'angle_outside_calibrated_range', 'bar_observation_stale', 'bar_observation_invalidated', 'bar_track_mismatch', 'bar_geometry_missing', None]}, 'aperture_margin_sigma_m': {'enum': ['finger_telemetry_missing', 'angle_outside_declared_limits', 'gripper_calibration_not_public', 'calibration_insufficient_samples', 'calibration_provenance_missing', 'angle_outside_calibrated_range', 'bar_observation_stale', 'bar_observation_invalidated', 'bar_track_mismatch', 'bar_geometry_missing', 'cross_section_uncertainty_missing', None]}, 'calibration_id': {'enum': ['gripper_calibration_not_public', 'calibration_insufficient_samples', 'calibration_provenance_missing', None]}, 'calibration_timestamp_s': {'enum': ['gripper_calibration_not_public', 'calibration_insufficient_samples', 'calibration_provenance_missing', None]}, 'valid_angle_range_rad': {'enum': ['gripper_calibration_not_public', 'calibration_insufficient_samples', None]}, 'bar_observation_gap_calls': {'enum': ['bar_observation_age_unknown', None]}, 'bar_track_match': {'enum': ['track_id_not_public', None]}, 'measurement_timestamp_s': {'enum': ['timestamp_missing', None]}}}}}, 'rejection': None}

def _host_measure(output, case, api):
    expected = expected_output(case, api)
    _host_validate_output(expected, _HOST_OUTPUT_SCHEMA)
    return _host_compare(output, expected, api.parameters['host_comparison'])

def evaluate(output, case, api):
    return _host_measure(output, case, api)

def check_effect(event, api):
    if not event.checkpoint.reached:
        return {'status':'unknown','measurements':{},'reason':'output checkpoint unavailable'}
    if len(event.subjects) != 1:
        raise ValueError('expected-output recipe requires one subject')
    subject = event.subjects[0]
    case = _HostCase(inputs=subject.inputs, context=event.public_context)
    measured = _host_measure(subject.output, case, api)
    return {'status':'pass' if measured['score'] >= api.parameters['host_comparison']['effect_min_quality'] else 'fail',
            'measurements':measured['measurements'],'reason':'all independent expected output fields'}
