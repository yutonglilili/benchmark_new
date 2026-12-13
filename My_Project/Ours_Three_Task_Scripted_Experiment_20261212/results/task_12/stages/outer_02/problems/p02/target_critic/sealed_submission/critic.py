import math

LIMIT_TOL_RAD = 1e-9
RANGE_TOL_RAD = 1e-12
MIN_SAMPLES = 2


def _num(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _inputs(case):
    value = getattr(case, 'inputs', None)
    if value is None and isinstance(case, dict):
        value = case.get('inputs')
    if not isinstance(value, dict):
        raise ValueError('case inputs unavailable')
    return value


def _valid_samples(samples):
    valid = []
    if isinstance(samples, (list, tuple)):
        for pair in samples:
            try:
                x = _num(pair[0])
                y = _num(pair[1])
            except (TypeError, IndexError, KeyError):
                continue
            if x is not None and y is not None and x >= 0.0 and y >= 0.0:
                valid.append((x, y))
    return valid


def classify_case(case, api):
    return {'evaluation_status': 'quality',
            'reason': 'measured finger telemetry plus one measured bar cross-section; every reported measure is decided by the published empirical calibration and availability precedence'}


def expected_output(case, api):
    inputs = _inputs(case)
    arm = int(inputs['arm'])
    left = _num(inputs.get('left_pad_angle_rad'))
    right = _num(inputs.get('right_pad_angle_rad'))
    closed = float(inputs['closed_limit_rad'])
    opened = float(inputs['open_limit_rad'])
    resolution = _num(inputs.get('finger_telemetry_resolution_rad'))
    stamp = _num(inputs.get('measurement_timestamp_s'))
    diameter = _num(inputs.get('measured_bar_diameter_m'))
    diameter_sigma = _num(inputs.get('measured_bar_diameter_sigma_m'))
    samples = inputs.get('calibration_samples_rad_m')

    valid = _valid_samples(samples)
    count = len(valid)
    sxx = math.fsum(x * x for x, _ in valid)
    sxy = math.fsum(x * y for x, y in valid)
    fitted = samples is not None and count >= MIN_SAMPLES and sxx > 0.0

    if samples is None:
        angle_range, range_reason = None, 'gripper_calibration_not_public'
    elif count == 0:
        angle_range, range_reason = None, 'calibration_insufficient_samples'
    else:
        angle_range = [min(x for x, _ in valid), max(x for x, _ in valid)]
        range_reason = None

    theta = None if (left is None or right is None) else left + right

    gap_reason = None
    if left is None or right is None:
        gap_reason = 'finger_telemetry_missing'
    elif (left < closed - LIMIT_TOL_RAD or right < closed - LIMIT_TOL_RAD
          or left > opened + LIMIT_TOL_RAD or right > opened + LIMIT_TOL_RAD):
        gap_reason = 'angle_outside_declared_limits'
    elif samples is None:
        gap_reason = 'gripper_calibration_not_public'
    elif not fitted:
        gap_reason = 'calibration_insufficient_samples'
    elif (theta < angle_range[0] - RANGE_TOL_RAD
          or theta > angle_range[1] + RANGE_TOL_RAD):
        gap_reason = 'angle_outside_calibrated_range'

    gap = None
    gap_sigma = None
    if gap_reason is None:
        gain = sxy / sxx
        rss = math.fsum((y - gain * x) ** 2 for x, y in valid)
        sigma_gain = math.sqrt(max(rss, 0.0) / (count - 1) / sxx)
        gap = gain * theta
        variance = (theta * sigma_gain) ** 2
        if resolution is not None:
            variance += (gain * resolution / math.sqrt(6.0)) ** 2
        gap_sigma = math.sqrt(variance)

    if diameter is None:
        required_value = None
        required_sigma = None
        required_reason = 'object_cross_section_missing'
        required_sigma_reason = 'object_cross_section_missing'
    else:
        required_value = diameter
        required_sigma = diameter_sigma
        required_reason = None
        required_sigma_reason = (None if diameter_sigma is not None
                                 else 'cross_section_uncertainty_missing')

    if gap_reason is not None:
        margin_reason = gap_reason
    elif diameter is None:
        margin_reason = 'object_cross_section_missing'
    else:
        margin_reason = None
    margin = None if margin_reason is not None else gap - diameter

    sigma_reason = margin_reason if margin_reason is not None else required_sigma_reason
    if sigma_reason is not None:
        margin_sigma = None
    else:
        margin_sigma = math.sqrt(gap_sigma ** 2 + required_sigma ** 2)

    if margin is None:
        decision = 'unknown'
    elif margin > 0.0:
        decision = 'admit'
    else:
        decision = 'too_narrow'

    return {
        'arm': arm,
        'left_pad_angle_rad': left,
        'right_pad_angle_rad': right,
        'pad_gap_m': gap,
        'pad_gap_sigma_m': gap_sigma,
        'calibration_source': 'empirical_linear_fit' if fitted else 'none',
        'valid_angle_range_rad': angle_range,
        'required_pad_gap_m': required_value,
        'required_pad_gap_sigma_m': required_sigma,
        'aperture_margin_m': margin,
        'aperture_margin_sigma_m': margin_sigma,
        'decision': decision,
        'measurement_timestamp_s': stamp,
        'unavailable_reason': {
            'left_pad_angle_rad': None if left is not None else 'finger_telemetry_missing',
            'right_pad_angle_rad': None if right is not None else 'finger_telemetry_missing',
            'pad_gap_m': gap_reason,
            'pad_gap_sigma_m': gap_reason,
            'valid_angle_range_rad': range_reason,
            'required_pad_gap_m': required_reason,
            'required_pad_gap_sigma_m': required_sigma_reason,
            'aperture_margin_m': margin_reason,
            'aperture_margin_sigma_m': sigma_reason,
            'measurement_timestamp_s': None if stamp is not None else 'timestamp_missing',
        },
    }


# Host-generated deterministic comparison; scientific settings in critic.json.
from types import SimpleNamespace as _HostCase
from critic_math import compare_expected as _host_compare
from validation import validate_output as _host_validate_output
_HOST_OUTPUT_SCHEMA = {'normal': {'type': 'object', 'additionalProperties': False, 'required': ['arm', 'left_pad_angle_rad', 'right_pad_angle_rad', 'pad_gap_m', 'pad_gap_sigma_m', 'calibration_source', 'valid_angle_range_rad', 'required_pad_gap_m', 'required_pad_gap_sigma_m', 'aperture_margin_m', 'aperture_margin_sigma_m', 'decision', 'measurement_timestamp_s', 'unavailable_reason'], 'properties': {'arm': {'enum': [0, 1]}, 'left_pad_angle_rad': {'type': ['number', 'null']}, 'right_pad_angle_rad': {'type': ['number', 'null']}, 'pad_gap_m': {'type': ['number', 'null']}, 'pad_gap_sigma_m': {'type': ['number', 'null']}, 'calibration_source': {'enum': ['empirical_linear_fit', 'none']}, 'valid_angle_range_rad': {'type': ['array', 'null'], 'minItems': 2, 'maxItems': 2, 'items': {'type': 'number'}}, 'required_pad_gap_m': {'type': ['number', 'null']}, 'required_pad_gap_sigma_m': {'type': ['number', 'null']}, 'aperture_margin_m': {'type': ['number', 'null']}, 'aperture_margin_sigma_m': {'type': ['number', 'null']}, 'decision': {'enum': ['admit', 'too_narrow', 'unknown']}, 'measurement_timestamp_s': {'type': ['number', 'null']}, 'unavailable_reason': {'type': 'object', 'additionalProperties': False, 'required': ['left_pad_angle_rad', 'right_pad_angle_rad', 'pad_gap_m', 'pad_gap_sigma_m', 'valid_angle_range_rad', 'required_pad_gap_m', 'required_pad_gap_sigma_m', 'aperture_margin_m', 'aperture_margin_sigma_m', 'measurement_timestamp_s'], 'properties': {'left_pad_angle_rad': {'enum': ['finger_telemetry_missing', None]}, 'right_pad_angle_rad': {'enum': ['finger_telemetry_missing', None]}, 'pad_gap_m': {'enum': ['finger_telemetry_missing', 'angle_outside_declared_limits', 'gripper_calibration_not_public', 'calibration_insufficient_samples', 'angle_outside_calibrated_range', None]}, 'pad_gap_sigma_m': {'enum': ['finger_telemetry_missing', 'angle_outside_declared_limits', 'gripper_calibration_not_public', 'calibration_insufficient_samples', 'angle_outside_calibrated_range', None]}, 'valid_angle_range_rad': {'enum': ['gripper_calibration_not_public', 'calibration_insufficient_samples', None]}, 'required_pad_gap_m': {'enum': ['object_cross_section_missing', None]}, 'required_pad_gap_sigma_m': {'enum': ['object_cross_section_missing', 'cross_section_uncertainty_missing', None]}, 'aperture_margin_m': {'enum': ['finger_telemetry_missing', 'angle_outside_declared_limits', 'gripper_calibration_not_public', 'calibration_insufficient_samples', 'angle_outside_calibrated_range', 'object_cross_section_missing', None]}, 'aperture_margin_sigma_m': {'enum': ['finger_telemetry_missing', 'angle_outside_declared_limits', 'gripper_calibration_not_public', 'calibration_insufficient_samples', 'angle_outside_calibrated_range', 'object_cross_section_missing', 'cross_section_uncertainty_missing', None]}, 'measurement_timestamp_s': {'enum': ['timestamp_missing', None]}}}}}, 'rejection': None}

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
