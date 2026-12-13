import math

CLOSED_TOL_RAD = 0.001
OPEN_TOL_RAD = 0.0005
APERTURE_REASON = 'finger_telemetry_missing'
CONTACT_REASON = 'contact_telemetry_missing'
TIMESTAMP_REASON = 'timestamp_missing'
RESOLUTION_REASON = 'resolution_not_declared'
FALLBACK_CLOSED_RAD = 0.0
FALLBACK_OPEN_RAD = 0.044


def _number(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _flag(value):
    return value if isinstance(value, bool) else None


def _obstructed(angle, closed_rad, open_rad):
    return closed_rad + CLOSED_TOL_RAD < angle < open_rad - OPEN_TOL_RAD


def classify_case(case, api):
    return {'evaluation_status': 'quality',
            'reason': 'public get_current_joint_positions capture; aperture and measured contact decide the state'}


def expected_output(case, api):
    inputs = case.inputs
    left = _number(inputs.get('left_pad_angle_rad'))
    right = _number(inputs.get('right_pad_angle_rad'))
    closed_rad = _number(inputs.get('closed_limit_rad'))
    open_rad = _number(inputs.get('open_limit_rad'))
    if closed_rad is None:
        closed_rad = FALLBACK_CLOSED_RAD
    if open_rad is None:
        open_rad = FALLBACK_OPEN_RAD
    left_contact = _flag(inputs.get('left_pad_contact'))
    right_contact = _flag(inputs.get('right_pad_contact'))
    timestamp = _number(inputs.get('measurement_timestamp_s'))
    resolution = _number(inputs.get('finger_telemetry_resolution_rad'))
    if left is None or right is None:
        classification = 'unknown'
    else:
        obstructed = int(_obstructed(left, closed_rad, open_rad)) + int(_obstructed(right, closed_rad, open_rad))
        if obstructed == 0:
            classification = 'empty'
        elif obstructed == 1:
            classification = 'one_pad'
        elif left_contact is False or right_contact is False:
            classification = 'one_pad'
        else:
            classification = 'held'
    return {
        'arm': int(inputs['arm']),
        'left_pad_aperture_rad': left,
        'right_pad_aperture_rad': right,
        'left_pad_contact': left_contact,
        'right_pad_contact': right_contact,
        'finger_telemetry_resolution_rad': resolution,
        'classification': classification,
        'measurement_timestamp_s': timestamp,
        'unavailable_reason': {
            'left_pad_aperture_rad': None if left is not None else APERTURE_REASON,
            'right_pad_aperture_rad': None if right is not None else APERTURE_REASON,
            'left_pad_contact': None if left_contact is not None else CONTACT_REASON,
            'right_pad_contact': None if right_contact is not None else CONTACT_REASON,
            'finger_telemetry_resolution_rad': None if resolution is not None else RESOLUTION_REASON,
            'measurement_timestamp_s': None if timestamp is not None else TIMESTAMP_REASON,
            'classification': None if classification != 'unknown' else APERTURE_REASON,
        },
    }


# Host-generated deterministic comparison; scientific settings in critic.json.
from types import SimpleNamespace as _HostCase
from critic_math import compare_expected as _host_compare
from validation import validate_output as _host_validate_output
_HOST_OUTPUT_SCHEMA = {'normal': {'type': 'object', 'required': ['arm', 'left_pad_aperture_rad', 'right_pad_aperture_rad', 'left_pad_contact', 'right_pad_contact', 'finger_telemetry_resolution_rad', 'classification', 'measurement_timestamp_s', 'unavailable_reason'], 'properties': {'arm': {'type': 'integer', 'enum': [0, 1]}, 'left_pad_aperture_rad': {'type': ['number', 'null']}, 'right_pad_aperture_rad': {'type': ['number', 'null']}, 'left_pad_contact': {'type': ['boolean', 'null']}, 'right_pad_contact': {'type': ['boolean', 'null']}, 'finger_telemetry_resolution_rad': {'type': ['number', 'null']}, 'classification': {'type': 'string', 'enum': ['held', 'one_pad', 'empty', 'unknown']}, 'measurement_timestamp_s': {'type': ['number', 'null']}, 'unavailable_reason': {'type': 'object', 'required': ['left_pad_aperture_rad', 'right_pad_aperture_rad', 'left_pad_contact', 'right_pad_contact', 'finger_telemetry_resolution_rad', 'measurement_timestamp_s', 'classification'], 'properties': {'left_pad_aperture_rad': {'type': ['string', 'null'], 'enum': ['finger_telemetry_missing', None]}, 'right_pad_aperture_rad': {'type': ['string', 'null'], 'enum': ['finger_telemetry_missing', None]}, 'left_pad_contact': {'type': ['string', 'null'], 'enum': ['contact_telemetry_missing', None]}, 'right_pad_contact': {'type': ['string', 'null'], 'enum': ['contact_telemetry_missing', None]}, 'finger_telemetry_resolution_rad': {'type': ['string', 'null'], 'enum': ['resolution_not_declared', None]}, 'measurement_timestamp_s': {'type': ['string', 'null'], 'enum': ['timestamp_missing', None]}, 'classification': {'type': ['string', 'null'], 'enum': ['finger_telemetry_missing', None]}}, 'additionalProperties': False}}, 'additionalProperties': False}, 'rejection': None}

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
