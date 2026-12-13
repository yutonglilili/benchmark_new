import math

OPEN_LIMIT_RAD = 0.0435
CLOSED_LIMIT_RAD = 0.0015
APERTURE_SANE_LO = -1e-6
APERTURE_SANE_HI = 0.05
TCP_POSITION_SIGMA_M = 0.002
PART_ORIENT_SIGMA_DEG = 1.5
TILT_LEAK_FRACTION = 0.25


def _seq(value, n):
    if value is None or isinstance(value, (str, bytes, dict)):
        return None
    try:
        items = list(value)
    except TypeError:
        return None
    if len(items) != n:
        return None
    out = []
    for item in items:
        if isinstance(item, bool):
            return None
        try:
            v = float(item)
        except (TypeError, ValueError):
            return None
        if not math.isfinite(v):
            return None
        out.append(v)
    return out


def _gap(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(v) or v < 0.0:
        return None
    whole = round(v)
    if abs(v - whole) > 1e-9:
        return None
    return int(whole)


def _obj_gap(obj):
    if not isinstance(obj, dict):
        return None
    return _gap(obj.get('gap_public_calls'))


def _pad_state(value):
    if value >= OPEN_LIMIT_RAD:
        return 'open'
    if value <= CLOSED_LIMIT_RAD:
        return 'closed'
    return 'loaded'


def _at_limit(state):
    return state == 'open' or state == 'closed'


def _distance3(a, b):
    dx = a[0] - b[0]
    dy = a[1] - b[1]
    dz = a[2] - b[2]
    return math.sqrt(dx * dx + dy * dy + dz * dz)


def _quat_unit(value):
    q = _seq(value, 4)
    if q is None:
        return None
    norm = math.sqrt(q[0] * q[0] + q[1] * q[1] + q[2] * q[2] + q[3] * q[3])
    if not math.isfinite(norm) or norm <= 0.0:
        return None
    return [c / norm for c in q]


def _yaw_deg(q):
    w = q[0]
    x = q[1]
    y = q[2]
    z = q[3]
    return math.degrees(math.atan2(2.0 * (w * z + x * y), 1.0 - 2.0 * (y * y + z * z)))


def _wrap180(angle):
    residual = math.fmod(angle + 180.0, 360.0)
    if residual < 0.0:
        residual = residual + 360.0
    return residual - 180.0


def _expected(inputs):
    if not isinstance(inputs, dict):
        inputs = {}
    start = _seq(inputs.get('aperture_start_rad'), 2)
    end = _seq(inputs.get('aperture_end_rad'), 2)
    start_gap = _gap(inputs.get('aperture_start_gap'))
    sane = start is not None and end is not None
    if sane:
        for value in start + end:
            if value < APERTURE_SANE_LO or value > APERTURE_SANE_HI:
                sane = False
                break
    tcp_reference = inputs.get('tcp_reference')
    tcp_end = inputs.get('tcp_end')
    motion_command = inputs.get('motion_command')
    part_start = inputs.get('part_start')
    part_end = inputs.get('part_end')
    tcp_gap = _obj_gap(tcp_reference)
    cmd_gap = _obj_gap(motion_command)
    tcp_pos = _seq(tcp_reference.get('position_world'), 3) if isinstance(tcp_reference, dict) else None
    end_pos = _seq(tcp_end.get('position_world'), 3) if isinstance(tcp_end, dict) else None
    cmd_pos = _seq(motion_command.get('target_position_world'), 3) if isinstance(motion_command, dict) else None
    if not sane:
        engagement = 'insufficient_evidence'
        not_decided = 'aperture_unavailable'
    elif start_gap is None or start_gap < 1:
        engagement = 'insufficient_evidence'
        not_decided = 'contradictory_evidence'
    elif motion_command is None or cmd_gap is None or cmd_gap > start_gap:
        engagement = 'insufficient_evidence'
        not_decided = 'no_motion_commanded'
    else:
        start_state = [_pad_state(start[0]), _pad_state(start[1])]
        end_state = [_pad_state(end[0]), _pad_state(end[1])]
        released = False
        for index in range(2):
            if start_state[index] == 'loaded' and end_state[index] != 'loaded':
                released = True
        if released:
            engagement = 'slipping'
            not_decided = None
        elif end_state[0] == 'open' and end_state[1] == 'open':
            engagement = 'insufficient_evidence'
            not_decided = 'gripper_open_no_closure'
        elif end_state[0] == 'loaded' and end_state[1] == 'loaded':
            engagement = 'engaged_on_part'
            not_decided = None
        elif end_state[0] == 'closed' and end_state[1] == 'closed':
            engagement = 'empty_closed'
            not_decided = None
        elif (_at_limit(end_state[0]) and end_state[1] == 'loaded') or (_at_limit(end_state[1]) and end_state[0] == 'loaded'):
            engagement = 'one_pad_only'
            not_decided = None
        else:
            engagement = 'insufficient_evidence'
            not_decided = 'contradictory_evidence'
    if sane:
        change = {'left': end[0] - start[0], 'right': end[1] - start[1]}
        change_reason = None
    else:
        change = {'left': None, 'right': None}
        change_reason = 'aperture_unavailable'
    commanded = None
    commanded_sigma = None
    commanded_reason = None
    if (tcp_pos is None or cmd_pos is None or tcp_gap is None or cmd_gap is None
            or start_gap is None or tcp_gap > start_gap or cmd_gap > start_gap):
        commanded_reason = 'no_tcp_reference'
    elif tcp_gap > cmd_gap:
        commanded = _distance3(tcp_pos, cmd_pos)
        commanded_sigma = TCP_POSITION_SIGMA_M
    else:
        commanded_reason = 'reference_not_before_command'
    achieved = None
    achieved_sigma = None
    achieved_reason = None
    end_gap = _obj_gap(tcp_end)
    if (tcp_pos is None or end_pos is None or tcp_gap is None or end_gap is None
            or start_gap is None or tcp_gap > start_gap or end_gap > start_gap):
        achieved_reason = 'single_tcp_sample'
    elif end_gap < tcp_gap:
        achieved = _distance3(tcp_pos, end_pos)
        achieved_sigma = TCP_POSITION_SIGMA_M * math.sqrt(2.0)
    else:
        achieved_reason = 'single_tcp_sample'
    ratio = None
    ratio_sigma = None
    ratio_reason = None
    if achieved is None:
        ratio_reason = 'achieved_displacement_unavailable'
    elif commanded is None:
        ratio_reason = 'commanded_displacement_unavailable'
    elif commanded <= 0.0:
        ratio_reason = 'zero_commanded_displacement'
    else:
        ratio = achieved / commanded
        ratio_sigma = math.sqrt((achieved_sigma / commanded) ** 2 + (ratio * commanded_sigma / commanded) ** 2)
    rotation = None
    rotation_sigma = None
    rotation_reason = None
    part_start_gap = _obj_gap(part_start)
    part_end_gap = _obj_gap(part_end)
    q_start = _quat_unit(part_start.get('quaternion_wxyz')) if isinstance(part_start, dict) else None
    q_end = _quat_unit(part_end.get('quaternion_wxyz')) if isinstance(part_end, dict) else None
    if (q_start is None or q_end is None or part_start_gap is None or part_end_gap is None
            or part_end_gap >= part_start_gap):
        rotation_reason = 'single_part_observation'
    else:
        rotation = _wrap180(_yaw_deg(q_end) - _yaw_deg(q_start))
        dot = abs(q_start[0] * q_end[0] + q_start[1] * q_end[1] + q_start[2] * q_end[2] + q_start[3] * q_end[3])
        dot = min(1.0, max(-1.0, dot))
        total = math.degrees(2.0 * math.acos(dot))
        tilt = max(0.0, total - abs(rotation))
        rotation_sigma = math.sqrt((math.sqrt(2.0) * PART_ORIENT_SIGMA_DEG) ** 2 + (TILT_LEAK_FRACTION * tilt) ** 2)
    return {
        'engagement': engagement,
        'not_decided_reason': not_decided,
        'aperture_change_rad': change,
        'commanded_displacement_m': commanded,
        'commanded_displacement_uncertainty_m': commanded_sigma,
        'achieved_displacement_m': achieved,
        'achieved_displacement_uncertainty_m': achieved_sigma,
        'displacement_ratio': ratio,
        'displacement_ratio_uncertainty': ratio_sigma,
        'joint_rotation_deg': rotation,
        'joint_rotation_uncertainty_deg': rotation_sigma,
        'hinge_radius_m': None,
        'hinge_radius_uncertainty_m': None,
        'unavailable_reason': {
            'aperture_change_rad': change_reason,
            'commanded_displacement_m': commanded_reason,
            'achieved_displacement_m': achieved_reason,
            'displacement_ratio': ratio_reason,
            'joint_rotation_deg': rotation_reason,
            'hinge_radius_m': 'part_center_not_tracked_point',
        },
    }


def _case_inputs(case):
    if isinstance(case, dict):
        value = case.get('inputs')
    else:
        value = getattr(case, 'inputs', None)
    return value if isinstance(value, dict) else {}


def classify_case(case, api):
    expected = expected_output(case, api)
    measured = []
    for name in ('commanded_displacement_m', 'achieved_displacement_m', 'displacement_ratio', 'joint_rotation_deg', 'hinge_radius_m'):
        if expected[name] is not None:
            measured.append(name)
    detail = ', '.join(measured) if measured else 'only the aperture change'
    return {
        'evaluation_status': 'quality',
        'reason': 'in-domain public telemetry window; the frozen rule table returns engagement=%s with not_decided_reason=%s and measures %s; the interface has no rejection branch, so command-at-start and open-limit windows are graded rather than refused' % (expected['engagement'], expected['not_decided_reason'], detail),
    }


def expected_output(case, api):
    return _expected(_case_inputs(case))


# Host-generated deterministic comparison; scientific settings in critic.json.
from types import SimpleNamespace as _HostCase
from critic_math import compare_expected as _host_compare
from validation import validate_output as _host_validate_output
_HOST_OUTPUT_SCHEMA = {'normal': {'type': 'object', 'additionalProperties': False, 'required': ['engagement', 'not_decided_reason', 'aperture_change_rad', 'commanded_displacement_m', 'commanded_displacement_uncertainty_m', 'achieved_displacement_m', 'achieved_displacement_uncertainty_m', 'displacement_ratio', 'displacement_ratio_uncertainty', 'joint_rotation_deg', 'joint_rotation_uncertainty_deg', 'hinge_radius_m', 'hinge_radius_uncertainty_m', 'unavailable_reason'], 'properties': {'engagement': {'enum': ['engaged_on_part', 'one_pad_only', 'empty_closed', 'slipping', 'insufficient_evidence']}, 'not_decided_reason': {'enum': [None, 'no_motion_commanded', 'aperture_unavailable', 'contradictory_evidence', 'gripper_open_no_closure']}, 'aperture_change_rad': {'type': 'object', 'additionalProperties': False, 'required': ['left', 'right'], 'properties': {'left': {'type': ['number', 'null']}, 'right': {'type': ['number', 'null']}}}, 'commanded_displacement_m': {'type': ['number', 'null'], 'minimum': 0}, 'commanded_displacement_uncertainty_m': {'type': ['number', 'null'], 'minimum': 0}, 'achieved_displacement_m': {'type': ['number', 'null'], 'minimum': 0}, 'achieved_displacement_uncertainty_m': {'type': ['number', 'null'], 'minimum': 0}, 'displacement_ratio': {'type': ['number', 'null'], 'minimum': 0}, 'displacement_ratio_uncertainty': {'type': ['number', 'null'], 'minimum': 0}, 'joint_rotation_deg': {'type': ['number', 'null']}, 'joint_rotation_uncertainty_deg': {'type': ['number', 'null'], 'minimum': 0}, 'hinge_radius_m': {'type': ['number', 'null'], 'minimum': 0}, 'hinge_radius_uncertainty_m': {'type': ['number', 'null'], 'minimum': 0}, 'unavailable_reason': {'type': 'object', 'additionalProperties': False, 'required': ['aperture_change_rad', 'commanded_displacement_m', 'achieved_displacement_m', 'displacement_ratio', 'joint_rotation_deg', 'hinge_radius_m'], 'properties': {'aperture_change_rad': {'enum': [None, 'aperture_unavailable', 'no_tcp_reference', 'reference_not_before_command', 'single_tcp_sample', 'commanded_displacement_unavailable', 'achieved_displacement_unavailable', 'zero_commanded_displacement', 'single_part_observation', 'part_center_not_tracked_point']}, 'commanded_displacement_m': {'enum': [None, 'aperture_unavailable', 'no_tcp_reference', 'reference_not_before_command', 'single_tcp_sample', 'commanded_displacement_unavailable', 'achieved_displacement_unavailable', 'zero_commanded_displacement', 'single_part_observation', 'part_center_not_tracked_point']}, 'achieved_displacement_m': {'enum': [None, 'aperture_unavailable', 'no_tcp_reference', 'reference_not_before_command', 'single_tcp_sample', 'commanded_displacement_unavailable', 'achieved_displacement_unavailable', 'zero_commanded_displacement', 'single_part_observation', 'part_center_not_tracked_point']}, 'displacement_ratio': {'enum': [None, 'aperture_unavailable', 'no_tcp_reference', 'reference_not_before_command', 'single_tcp_sample', 'commanded_displacement_unavailable', 'achieved_displacement_unavailable', 'zero_commanded_displacement', 'single_part_observation', 'part_center_not_tracked_point']}, 'joint_rotation_deg': {'enum': [None, 'aperture_unavailable', 'no_tcp_reference', 'reference_not_before_command', 'single_tcp_sample', 'commanded_displacement_unavailable', 'achieved_displacement_unavailable', 'zero_commanded_displacement', 'single_part_observation', 'part_center_not_tracked_point']}, 'hinge_radius_m': {'enum': [None, 'aperture_unavailable', 'no_tcp_reference', 'reference_not_before_command', 'single_tcp_sample', 'commanded_displacement_unavailable', 'achieved_displacement_unavailable', 'zero_commanded_displacement', 'single_part_observation', 'part_center_not_tracked_point']}}}}}, 'rejection': None}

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
