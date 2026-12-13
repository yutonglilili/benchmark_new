import math

CLOSED_LIMIT_RAD = 0.0015
OPEN_LIMIT_RAD = 0.0435
APERTURE_MIN_RAD = -1e-6
APERTURE_MAX_RAD = 0.05
POSE_SIGMA_M = 1.5e-3
ROTATION_SIGMA_DEG = 1.5
ROTATION_RESOLUTION_DEG = 2.0
OPENING_TOL_RAD = 5e-3


def classify_case(case, api):
    return {'evaluation_status': 'quality',
            'reason': 'In-domain public telemetry window: the per-pad aperture pair with its public-call gaps, the commanded TCP target and the measured TCP and part samples are the independent evidence; every required quantity is derived from them and never from a candidate output.'}


def _vec(value, size):
    try:
        items = list(value)
    except TypeError:
        return None
    if len(items) != size:
        return None
    out = []
    for item in items:
        try:
            number = float(item)
        except (TypeError, ValueError):
            return None
        if not math.isfinite(number):
            return None
        out.append(number)
    return out


def _gap(value):
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return value
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number) or not number.is_integer():
        return None
    return int(number)


def _position_sample(entry, key):
    if not isinstance(entry, dict):
        return None, None
    position = _vec(entry.get(key), 3)
    gap = _gap(entry.get('gap_public_calls'))
    if position is None or gap is None:
        return None, None
    return position, gap


def _yaw_deg(quaternion_wxyz):
    q = _vec(quaternion_wxyz, 4)
    if q is None:
        return None
    w, x, y, z = q
    norm = math.sqrt(w * w + x * x + y * y + z * z)
    if not math.isfinite(norm) or norm == 0.0:
        return None
    w, x, y, z = w / norm, x / norm, y / norm, z / norm
    return math.degrees(math.atan2(2.0 * (w * z + x * y), 1.0 - 2.0 * (y * y + z * z)))


def _part_sample(entry):
    if not isinstance(entry, dict):
        return None, None
    yaw = _yaw_deg(entry.get('quaternion_wxyz'))
    gap = _gap(entry.get('gap_public_calls'))
    if yaw is None or gap is None:
        return None, None
    return yaw, gap


def _wrap_deg(angle):
    return (angle + 180.0) % 360.0 - 180.0


def _distance(a, b):
    total = 0.0
    for left, right in zip(a, b):
        total += (left - right) ** 2
    return math.sqrt(total)


def _pad_class(aperture):
    if aperture <= CLOSED_LIMIT_RAD:
        return 'closed'
    if aperture >= OPEN_LIMIT_RAD:
        return 'open'
    return 'loaded'


def _inputs(case):
    value = getattr(case, 'inputs', None)
    if value is None and isinstance(case, dict):
        value = case.get('inputs')
    return value if isinstance(value, dict) else {}


def expected_output(case, api):
    inputs = _inputs(case)
    start = _vec(inputs.get('aperture_start_rad'), 2)
    end = _vec(inputs.get('aperture_end_rad'), 2)
    start_gap = _gap(inputs.get('aperture_start_gap'))
    reference, reference_gap = _position_sample(inputs.get('tcp_reference'), 'position_world')
    end_pose, end_gap = _position_sample(inputs.get('tcp_end'), 'position_world')
    command = inputs.get('motion_command')
    command_gap = None
    target = None
    if isinstance(command, dict):
        command_gap = _gap(command.get('gap_public_calls'))
        target = _vec(command.get('target_position_world'), 3)
        if command_gap is None or target is None:
            command_gap, target = None, None
    part_start_yaw, part_start_gap = _part_sample(inputs.get('part_start'))
    part_end_yaw, part_end_gap = _part_sample(inputs.get('part_end'))

    if start is not None and end is not None:
        aperture_change = {'left': end[0] - start[0], 'right': end[1] - start[1]}
    else:
        aperture_change = None

    attributable = (start_gap is not None and start_gap > 0 and command_gap is not None
                    and 1 <= command_gap <= start_gap)

    if start is None or end is None or start_gap is None or start_gap <= 0:
        engagement = 'insufficient_evidence'
        not_decided = 'aperture_unavailable'
    elif any(value < APERTURE_MIN_RAD or value > APERTURE_MAX_RAD for value in start + end):
        engagement = 'insufficient_evidence'
        not_decided = 'contradictory_evidence'
    elif not attributable:
        engagement = 'insufficient_evidence'
        not_decided = 'no_motion_commanded'
    else:
        end_classes = [_pad_class(value) for value in end]
        start_loaded = any(_pad_class(value) == 'loaded' for value in start)
        loaded = end_classes.count('loaded')
        opened = (sum(end) - sum(start)) > OPENING_TOL_RAD
        if loaded == 2:
            engagement, not_decided = 'engaged_on_part', None
        elif loaded == 1:
            engagement, not_decided = 'one_pad_only', None
        elif start_loaded:
            engagement, not_decided = 'slipping', None
        elif opened:
            engagement, not_decided = 'insufficient_evidence', 'contradictory_evidence'
        elif end_classes.count('closed') == 2:
            engagement, not_decided = 'empty_closed', None
        elif end_classes.count('open') == 2:
            engagement, not_decided = 'insufficient_evidence', 'no_closure_observed'
        else:
            engagement, not_decided = 'insufficient_evidence', 'contradictory_evidence'

    commanded = None
    commanded_sigma = None
    commanded_reason = None
    if command_gap is None or target is None:
        commanded_reason = 'no_commanded_target'
    elif reference is None or reference_gap is None:
        commanded_reason = 'no_measured_tcp_reference'
    elif start_gap is None or command_gap > start_gap:
        commanded_reason = 'command_outside_window'
    elif reference_gap > start_gap:
        commanded_reason = 'tcp_reference_outside_window'
    elif reference_gap < command_gap:
        commanded_reason = 'tcp_reference_after_command'
    else:
        commanded = _distance(target, reference)
        commanded_sigma = POSE_SIGMA_M

    achieved = None
    achieved_sigma = None
    achieved_reason = None
    if reference is None or reference_gap is None:
        achieved_reason = 'missing_start_tcp_sample'
    elif end_pose is None or end_gap is None:
        achieved_reason = 'missing_end_tcp_sample'
    elif end_gap >= reference_gap:
        achieved_reason = 'unordered_tcp_samples'
    else:
        achieved = _distance(end_pose, reference)
        achieved_sigma = math.sqrt(2.0) * POSE_SIGMA_M

    ratio = None
    ratio_sigma = None
    ratio_reason = None
    if commanded is None:
        ratio_reason = 'no_commanded_displacement'
    elif achieved is None:
        ratio_reason = 'no_achieved_displacement'
    elif commanded == 0.0:
        ratio_reason = 'zero_commanded_displacement'
    else:
        ratio = achieved / commanded
        ratio_sigma = math.hypot(achieved_sigma / commanded,
                                 (achieved / commanded) * (commanded_sigma / commanded))

    rotation = None
    rotation_sigma = None
    rotation_reason = None
    if part_start_yaw is None:
        rotation_reason = 'no_part_observation'
    elif part_end_yaw is None:
        rotation_reason = 'single_part_observation'
    elif part_end_gap >= part_start_gap:
        rotation_reason = 'unordered_part_observations'
    else:
        rotation = _wrap_deg(part_end_yaw - part_start_yaw)
        rotation_sigma = math.sqrt(2.0) * ROTATION_SIGMA_DEG

    hinge = None
    hinge_sigma = None
    hinge_reason = None
    if rotation is None:
        hinge_reason = 'joint_rotation_unavailable'
    elif abs(rotation) < ROTATION_RESOLUTION_DEG:
        hinge_reason = 'rotation_below_resolution'
    elif achieved is None:
        hinge_reason = 'achieved_displacement_unavailable'
    elif achieved == 0.0:
        hinge_reason = 'zero_achieved_displacement'
    else:
        half = math.radians(abs(rotation)) / 2.0
        chord = 2.0 * math.sin(half)
        hinge = achieved / chord
        hinge_sigma = math.hypot(achieved_sigma / chord,
                                 abs(achieved) * abs(math.cos(half))
                                 / (2.0 * math.sin(half) ** 2) * math.radians(rotation_sigma))

    return {
        'engagement': engagement,
        'not_decided_reason': not_decided,
        'aperture_change_rad': aperture_change,
        'commanded_displacement_m': commanded,
        'commanded_displacement_uncertainty_m': commanded_sigma,
        'commanded_displacement_reason': commanded_reason,
        'achieved_displacement_m': achieved,
        'achieved_displacement_uncertainty_m': achieved_sigma,
        'achieved_displacement_reason': achieved_reason,
        'displacement_ratio': ratio,
        'displacement_ratio_uncertainty': ratio_sigma,
        'displacement_ratio_reason': ratio_reason,
        'joint_rotation_deg': rotation,
        'joint_rotation_uncertainty_deg': rotation_sigma,
        'joint_rotation_reason': rotation_reason,
        'hinge_radius_m': hinge,
        'hinge_radius_uncertainty_m': hinge_sigma,
        'hinge_radius_reason': hinge_reason,
    }


# Host-generated deterministic comparison; scientific settings in critic.json.
from types import SimpleNamespace as _HostCase
from critic_math import compare_expected as _host_compare
from validation import validate_output as _host_validate_output
_HOST_OUTPUT_SCHEMA = {'normal': {'type': 'object', 'additionalProperties': False, 'required': ['engagement', 'not_decided_reason', 'aperture_change_rad', 'commanded_displacement_m', 'commanded_displacement_uncertainty_m', 'commanded_displacement_reason', 'achieved_displacement_m', 'achieved_displacement_uncertainty_m', 'achieved_displacement_reason', 'displacement_ratio', 'displacement_ratio_uncertainty', 'displacement_ratio_reason', 'joint_rotation_deg', 'joint_rotation_uncertainty_deg', 'joint_rotation_reason', 'hinge_radius_m', 'hinge_radius_uncertainty_m', 'hinge_radius_reason'], 'properties': {'engagement': {'type': 'string', 'enum': ['engaged_on_part', 'one_pad_only', 'empty_closed', 'slipping', 'insufficient_evidence']}, 'not_decided_reason': {'type': ['string', 'null'], 'enum': [None, 'no_motion_commanded', 'no_closure_observed', 'aperture_unavailable', 'contradictory_evidence']}, 'aperture_change_rad': {'type': ['object', 'null'], 'additionalProperties': False, 'required': ['left', 'right'], 'properties': {'left': {'type': 'number'}, 'right': {'type': 'number'}}}, 'commanded_displacement_m': {'type': ['number', 'null'], 'minimum': 0}, 'commanded_displacement_uncertainty_m': {'type': ['number', 'null'], 'minimum': 0}, 'commanded_displacement_reason': {'type': ['string', 'null'], 'enum': [None, 'no_commanded_target', 'no_measured_tcp_reference', 'command_outside_window', 'tcp_reference_outside_window', 'tcp_reference_after_command']}, 'achieved_displacement_m': {'type': ['number', 'null'], 'minimum': 0}, 'achieved_displacement_uncertainty_m': {'type': ['number', 'null'], 'minimum': 0}, 'achieved_displacement_reason': {'type': ['string', 'null'], 'enum': [None, 'missing_start_tcp_sample', 'missing_end_tcp_sample', 'unordered_tcp_samples']}, 'displacement_ratio': {'type': ['number', 'null'], 'minimum': 0}, 'displacement_ratio_uncertainty': {'type': ['number', 'null'], 'minimum': 0}, 'displacement_ratio_reason': {'type': ['string', 'null'], 'enum': [None, 'no_commanded_displacement', 'no_achieved_displacement', 'zero_commanded_displacement']}, 'joint_rotation_deg': {'type': ['number', 'null']}, 'joint_rotation_uncertainty_deg': {'type': ['number', 'null'], 'minimum': 0}, 'joint_rotation_reason': {'type': ['string', 'null'], 'enum': [None, 'no_part_observation', 'single_part_observation', 'unordered_part_observations']}, 'hinge_radius_m': {'type': ['number', 'null'], 'minimum': 0}, 'hinge_radius_uncertainty_m': {'type': ['number', 'null'], 'minimum': 0}, 'hinge_radius_reason': {'type': ['string', 'null'], 'enum': [None, 'joint_rotation_unavailable', 'rotation_below_resolution', 'achieved_displacement_unavailable', 'zero_achieved_displacement']}}}, 'rejection': None}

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
