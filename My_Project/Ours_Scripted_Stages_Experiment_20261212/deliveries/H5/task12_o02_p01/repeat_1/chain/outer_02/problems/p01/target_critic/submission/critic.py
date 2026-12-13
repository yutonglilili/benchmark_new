import math

OPEN_STOP_RAD = 0.0425
SHUT_STOP_RAD = 0.0015
APERTURE_MIN_RAD = -1e-6
APERTURE_MAX_RAD = 0.05
GAP_TOL = 1e-6
POSITION_SIGMA_M = 0.002
ROTATION_SIGMA_DEG = 1.5


def _finite(value):
    if isinstance(value, bool) or isinstance(value, (str, bytes, bytearray, list, tuple, dict)):
        return False
    try:
        number = float(value)
    except (TypeError, ValueError):
        return False
    return math.isfinite(number)


def _vector(value, size):
    if value is None or isinstance(value, (str, bytes, bytearray, dict)):
        return None
    try:
        items = list(value)
    except TypeError:
        return None
    if len(items) != size or not all(_finite(item) for item in items):
        return None
    return [float(item) for item in items]


def _gap(block):
    if not isinstance(block, dict):
        return None
    value = block.get('gap_public_calls')
    return float(value) if _finite(value) else None


def _distance(first, second):
    return math.sqrt(sum((a - b) ** 2 for a, b in zip(first, second)))


def _pad_pair(value):
    if value is None or isinstance(value, (str, bytes, bytearray, dict)):
        return [None, None]
    try:
        items = list(value)
    except TypeError:
        return [None, None]
    if len(items) != 2:
        return [None, None]
    return [float(item) if _finite(item) else None for item in items]


def _pad_state(reading):
    if reading is None:
        return None
    if reading >= OPEN_STOP_RAD:
        return 'FREE'
    if reading <= SHUT_STOP_RAD:
        return 'SHUT'
    return 'LOADED'


def _in_range(reading):
    return APERTURE_MIN_RAD <= reading <= APERTURE_MAX_RAD


def _target_position(inputs):
    command = inputs.get('motion_command')
    if not isinstance(command, dict):
        return None
    return _vector(command.get('target_position_world'), 3)


def _pose_position(block):
    if not isinstance(block, dict):
        return None
    return _vector(block.get('position_world'), 3)


def _inside_window(gap, start_gap):
    return -GAP_TOL <= gap <= start_gap + GAP_TOL


def _engagement(start, end, inputs, start_gap):
    readings = list(start) + list(end)
    if any(reading is None for reading in readings):
        return 'insufficient_evidence', 'aperture_unavailable'
    if any(not _in_range(reading) for reading in readings):
        return 'insufficient_evidence', 'contradictory_evidence'
    if start_gap is not None and start_gap == 0.0:
        return 'insufficient_evidence', 'no_window_interval'
    command_gap = _gap(inputs.get('motion_command'))
    ordered = (_target_position(inputs) is not None
               and command_gap is not None
               and start_gap is not None
               and _inside_window(command_gap, start_gap))
    if not ordered:
        return 'insufficient_evidence', 'no_motion_commanded'
    start_state = [_pad_state(reading) for reading in start]
    end_state = [_pad_state(reading) for reading in end]
    if any(before == 'LOADED' and after == 'FREE'
           for before, after in zip(start_state, end_state)):
        return 'slipping', None
    if all(state == 'SHUT' for state in end_state):
        return 'empty_closed', None
    if all(state == 'LOADED' for state in end_state):
        return 'engaged_on_part', None
    if sum(1 for state in end_state if state == 'LOADED') == 1:
        return 'one_pad_only', None
    return 'insufficient_evidence', 'no_closure_under_command'


def _aperture_change(start, end):
    if start is None or end is None:
        return None, 'aperture_reading_missing'
    if not _in_range(start) or not _in_range(end):
        return None, 'aperture_reading_out_of_range'
    return end - start, None


def _commanded_displacement(inputs, start_gap):
    target = _target_position(inputs)
    if target is None:
        return None, 'no_commanded_target'
    reference = _pose_position(inputs.get('tcp_reference'))
    if reference is None:
        return None, 'no_reference_pose'
    command_gap = _gap(inputs.get('motion_command'))
    reference_gap = _gap(inputs.get('tcp_reference'))
    if command_gap is None or reference_gap is None or start_gap is None:
        return None, 'window_gap_unknown'
    if not _inside_window(command_gap, start_gap) or not _inside_window(reference_gap, start_gap):
        return None, 'pose_outside_window'
    if reference_gap < command_gap - GAP_TOL:
        return None, 'reference_after_command'
    return _distance(reference, target), None


def _achieved_displacement(inputs, start_gap):
    reference = _pose_position(inputs.get('tcp_reference'))
    if reference is None:
        return None, 'no_reference_pose'
    end_position = _pose_position(inputs.get('tcp_end'))
    if end_position is None:
        return None, 'single_tcp_sample'
    reference_gap = _gap(inputs.get('tcp_reference'))
    end_gap = _gap(inputs.get('tcp_end'))
    if reference_gap is None or end_gap is None or start_gap is None:
        return None, 'window_gap_unknown'
    if not _inside_window(reference_gap, start_gap) or not _inside_window(end_gap, start_gap):
        return None, 'pose_outside_window'
    if abs(reference_gap - end_gap) <= GAP_TOL:
        return None, 'start_end_same_call'
    if reference_gap < end_gap:
        return None, 'single_tcp_sample'
    return _distance(reference, end_position), None


def _displacement_ratio(commanded, commanded_reason, achieved, achieved_reason):
    if commanded_reason is not None:
        return None, None, commanded_reason
    if not commanded > 0.0:
        return None, None, 'zero_commanded_displacement'
    if achieved_reason is not None:
        return None, None, achieved_reason
    commanded_sigma = math.sqrt(2.0) * POSITION_SIGMA_M
    achieved_sigma = math.sqrt(2.0) * POSITION_SIGMA_M
    value = achieved / commanded
    uncertainty = math.sqrt((achieved_sigma / commanded) ** 2
                            + (achieved * commanded_sigma / commanded ** 2) ** 2)
    return value, uncertainty, None


def _yaw_deg(wxyz):
    if wxyz is None:
        return None
    scale = math.sqrt(sum(component * component for component in wxyz))
    if not math.isfinite(scale) or scale == 0.0:
        return None
    w, x, y, z = [component / scale for component in wxyz]
    return math.degrees(math.atan2(2.0 * (w * z + x * y), 1.0 - 2.0 * (y * y + z * z)))


def _wrap_deg(angle):
    while angle > 180.0:
        angle -= 360.0
    while angle <= -180.0:
        angle += 360.0
    return angle


def _orientation_angle_deg(first, second):
    scale_first = math.sqrt(sum(component * component for component in first))
    scale_second = math.sqrt(sum(component * component for component in second))
    if scale_first == 0.0 or scale_second == 0.0:
        return None
    a = [component / scale_first for component in first]
    b = [component / scale_second for component in second]
    if sum(p * q for p, q in zip(a, b)) < 0.0:
        b = [-component for component in b]
    difference = math.sqrt(sum((p - q) ** 2 for p, q in zip(a, b)))
    total = math.sqrt(sum((p + q) ** 2 for p, q in zip(a, b)))
    return math.degrees(4.0 * math.atan2(difference, total))


def _part_quaternion(block):
    if not isinstance(block, dict):
        return None
    value = _vector(block.get('quaternion_wxyz'), 4)
    if value is None or all(component == 0.0 for component in value):
        return None
    return value


def _joint_rotation(inputs):
    early = inputs.get('part_start')
    late = inputs.get('part_end')
    if not isinstance(early, dict) or not isinstance(late, dict):
        return None, None, 'part_not_observable'
    quaternion_early = _part_quaternion(early)
    quaternion_late = _part_quaternion(late)
    if (quaternion_early is None or quaternion_late is None
            or _vector(early.get('center_world'), 3) is None
            or _vector(late.get('center_world'), 3) is None):
        return None, None, 'part_not_observable'
    gap_early = _gap(early)
    gap_late = _gap(late)
    if gap_early is None or gap_late is None or gap_early <= gap_late:
        return None, None, 'part_order_unknown'
    yaw_early = _yaw_deg(quaternion_early)
    yaw_late = _yaw_deg(quaternion_late)
    if yaw_early is None or yaw_late is None:
        return None, None, 'part_not_observable'
    rotation = _wrap_deg(yaw_late - yaw_early)
    separation = _orientation_angle_deg(quaternion_early, quaternion_late)
    if separation is None:
        return None, None, 'part_not_observable'
    tilt = max(0.0, separation - abs(rotation))
    uncertainty = math.sqrt((math.sqrt(2.0) * ROTATION_SIGMA_DEG) ** 2 + (0.25 * tilt) ** 2)
    return rotation, uncertainty, None


def classify_case(case, api=None):
    return {'evaluation_status': 'quality',
            'reason': ('in-domain public pinch window: the graded label, both per-pad aperture changes, '
                       'commanded and achieved travel with their uncertainties, the signed world-+Z '
                       'rotation with its uncertainty and every per-quantity unavailability are '
                       'recomputed from the supplied public readings and gaps, so both agreement and '
                       'the null-versus-measured-zero discipline are independently checkable; there '
                       'is no rejection branch because a non-attributable window is a reported unknown.')}


def expected_output(case, api=None):
    inputs = case.get('inputs') if isinstance(case, dict) else getattr(case, 'inputs', None)
    if not isinstance(inputs, dict):
        raise ValueError('case inputs must be an object')
    start = _pad_pair(inputs.get('aperture_start_rad'))
    end = _pad_pair(inputs.get('aperture_end_rad'))
    raw_start_gap = inputs.get('aperture_start_gap')
    start_gap = float(raw_start_gap) if _finite(raw_start_gap) else None
    engagement, reason = _engagement(start, end, inputs, start_gap)
    change_left, left_reason = _aperture_change(start[0], end[0])
    change_right, right_reason = _aperture_change(start[1], end[1])
    commanded, commanded_reason = _commanded_displacement(inputs, start_gap)
    achieved, achieved_reason = _achieved_displacement(inputs, start_gap)
    commanded_uncertainty = math.sqrt(2.0) * POSITION_SIGMA_M if commanded is not None else None
    achieved_uncertainty = math.sqrt(2.0) * POSITION_SIGMA_M if achieved is not None else None
    ratio, ratio_uncertainty, ratio_reason = _displacement_ratio(
        commanded, commanded_reason, achieved, achieved_reason)
    rotation, rotation_uncertainty, rotation_reason = _joint_rotation(inputs)
    hinge = None
    hinge_reason = rotation_reason if rotation_reason is not None else 'hinge_radius_not_identifiable'
    return {
        'engagement': engagement,
        'not_decided_reason': reason,
        'aperture_change_rad': {'left': change_left, 'right': change_right},
        'commanded_displacement_m': commanded,
        'commanded_displacement_uncertainty_m': commanded_uncertainty,
        'achieved_displacement_m': achieved,
        'achieved_displacement_uncertainty_m': achieved_uncertainty,
        'displacement_ratio': ratio,
        'displacement_ratio_uncertainty': ratio_uncertainty,
        'joint_rotation_deg': rotation,
        'joint_rotation_uncertainty_deg': rotation_uncertainty,
        'hinge_radius_m': hinge,
        'unavailable_reason': {
            'aperture_change_left': left_reason,
            'aperture_change_right': right_reason,
            'commanded_displacement_m': commanded_reason,
            'achieved_displacement_m': achieved_reason,
            'displacement_ratio': ratio_reason,
            'joint_rotation_deg': rotation_reason,
            'hinge_radius_m': hinge_reason,
        },
    }


# Host-generated deterministic comparison; scientific settings in critic.json.
from types import SimpleNamespace as _HostCase
from critic_math import compare_expected as _host_compare
from validation import validate_output as _host_validate_output
_HOST_OUTPUT_SCHEMA = {'normal': {'type': 'object', 'additionalProperties': False, 'required': ['engagement', 'not_decided_reason', 'aperture_change_rad', 'commanded_displacement_m', 'commanded_displacement_uncertainty_m', 'achieved_displacement_m', 'achieved_displacement_uncertainty_m', 'displacement_ratio', 'displacement_ratio_uncertainty', 'joint_rotation_deg', 'joint_rotation_uncertainty_deg', 'hinge_radius_m', 'unavailable_reason'], 'properties': {'engagement': {'enum': ['engaged_on_part', 'one_pad_only', 'empty_closed', 'slipping', 'insufficient_evidence']}, 'not_decided_reason': {'enum': [None, 'no_motion_commanded', 'no_closure_under_command', 'aperture_unavailable', 'contradictory_evidence', 'no_window_interval']}, 'aperture_change_rad': {'type': 'object', 'additionalProperties': False, 'required': ['left', 'right'], 'properties': {'left': {'type': ['number', 'null']}, 'right': {'type': ['number', 'null']}}}, 'commanded_displacement_m': {'minimum': 0, 'type': ['number', 'null']}, 'commanded_displacement_uncertainty_m': {'minimum': 0, 'type': ['number', 'null']}, 'achieved_displacement_m': {'minimum': 0, 'type': ['number', 'null']}, 'achieved_displacement_uncertainty_m': {'minimum': 0, 'type': ['number', 'null']}, 'displacement_ratio': {'minimum': 0, 'type': ['number', 'null']}, 'displacement_ratio_uncertainty': {'minimum': 0, 'type': ['number', 'null']}, 'joint_rotation_deg': {'type': ['number', 'null']}, 'joint_rotation_uncertainty_deg': {'minimum': 0, 'type': ['number', 'null']}, 'hinge_radius_m': {'minimum': 0, 'type': ['number', 'null']}, 'unavailable_reason': {'type': 'object', 'additionalProperties': False, 'required': ['aperture_change_left', 'aperture_change_right', 'commanded_displacement_m', 'achieved_displacement_m', 'displacement_ratio', 'joint_rotation_deg', 'hinge_radius_m'], 'properties': {'aperture_change_left': {'enum': [None, 'aperture_reading_missing', 'aperture_reading_out_of_range']}, 'aperture_change_right': {'enum': [None, 'aperture_reading_missing', 'aperture_reading_out_of_range']}, 'commanded_displacement_m': {'enum': [None, 'no_commanded_target', 'no_reference_pose', 'window_gap_unknown', 'pose_outside_window', 'reference_after_command']}, 'achieved_displacement_m': {'enum': [None, 'no_reference_pose', 'single_tcp_sample', 'start_end_same_call', 'window_gap_unknown', 'pose_outside_window']}, 'displacement_ratio': {'enum': [None, 'no_commanded_target', 'no_reference_pose', 'window_gap_unknown', 'pose_outside_window', 'reference_after_command', 'single_tcp_sample', 'start_end_same_call', 'zero_commanded_displacement']}, 'joint_rotation_deg': {'enum': [None, 'part_not_observable', 'part_order_unknown']}, 'hinge_radius_m': {'enum': [None, 'part_not_observable', 'part_order_unknown', 'hinge_radius_not_identifiable']}}}}}, 'rejection': None}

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
