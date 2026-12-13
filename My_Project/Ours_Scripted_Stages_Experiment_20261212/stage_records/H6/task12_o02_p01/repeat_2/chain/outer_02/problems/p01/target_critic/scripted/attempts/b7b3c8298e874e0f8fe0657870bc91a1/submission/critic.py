import math

OPEN = 0.0435
CLOSED = 0.0015
SANE_LO = -1e-06
SANE_HI = 0.05
GAP_TOL = 1e-06
TCP_SIGMA = 0.002
CMD_SIGMA = 0.0
PART_YAW_SIGMA_DEG = 1.5
PART_CENTRE_SIGMA_M = 0.005
HINGE_MIN_ROT_DEG = 5.0
HINGE_MAX_DZ_M = 0.02
HINGE_MIN_CHORD_M = 0.005
FIELDS = ('engagement', 'not_decided_reason', 'aperture_change_rad',
          'commanded_displacement_m', 'commanded_displacement_uncertainty_m',
          'achieved_displacement_m', 'achieved_displacement_uncertainty_m',
          'displacement_ratio', 'displacement_ratio_uncertainty',
          'joint_rotation_deg', 'joint_rotation_uncertainty_deg',
          'hinge_radius_m', 'hinge_radius_uncertainty_m')
REQUIRED = ('arm', 'aperture_start_rad', 'aperture_end_rad', 'aperture_start_gap',
            'tcp_reference', 'motion_command', 'part_start', 'part_end')


def _num(value):
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _vec(value, size):
    if value is None:
        return None
    try:
        items = list(value)
    except TypeError:
        return None
    if len(items) != size:
        return None
    out = [_num(item) for item in items]
    if any(item is None for item in out):
        return None
    return out


def _gap(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number) or number != math.floor(number):
        return None
    return int(number) if number >= 0 else None


def _record(value, pos_keys, quat_keys):
    if not isinstance(value, dict):
        return None, None, None
    pos = None
    for key in pos_keys:
        pos = _vec(value.get(key), 3)
        if pos is not None:
            break
    quat = None
    for key in quat_keys:
        quat = _vec(value.get(key), 4)
        if quat is not None:
            break
    return _gap(value.get('gap_public_calls')), pos, quat


def _distance(a, b):
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b)))


def _yaw_deg(quat_wxyz):
    w, x, y, z = quat_wxyz
    norm = math.sqrt(w * w + x * x + y * y + z * z)
    if norm == 0.0:
        return None
    w, x, y, z = w / norm, x / norm, y / norm, z / norm
    return math.degrees(math.atan2(2.0 * (w * z + x * y), 1.0 - 2.0 * (y * y + z * z)))


def _wrap_deg(angle):
    wrapped = ((angle + 180.0) % 360.0) - 180.0
    if wrapped <= -180.0 + 1e-12:
        wrapped = 180.0
    return wrapped


def _quat_angle_deg(a, b):
    na = math.sqrt(sum(c * c for c in a))
    nb = math.sqrt(sum(c * c for c in b))
    if na == 0.0 or nb == 0.0:
        return None
    dot = sum(x * y for x, y in zip(a, b)) / (na * nb)
    return math.degrees(2.0 * math.acos(max(-1.0, min(1.0, abs(dot)))))


def classify_case(case, api):
    inputs = getattr(case, 'inputs', None)
    if (not isinstance(inputs, dict) or any(key not in inputs for key in REQUIRED)
            or inputs.get('arm') != 0):
        return {'evaluation_status': 'unscorable',
                'reason': 'not a complete public Lift2 arm-0 telemetry window'}
    return {'evaluation_status': 'quality',
            'reason': 'public arm-0 aperture/tcp/command/part window; grade and every measured-or-null quantity are decidable from case.inputs'}


def expected_output(case, api):
    inputs = getattr(case, 'inputs', None)
    inputs = inputs if isinstance(inputs, dict) else {}
    out = {field: None for field in FIELDS}
    out['aperture_change_rad'] = {'left': None, 'right': None}
    start = _vec(inputs.get('aperture_start_rad'), 2)
    end = _vec(inputs.get('aperture_end_rad'), 2)
    start_gap = _gap(inputs.get('aperture_start_gap'))
    ref_gap, ref_pos, _ = _record(inputs.get('tcp_reference'), ('position_world',), ('quaternion_xyzw',))
    end_gap, end_pos, _ = _record(inputs.get('tcp_end'), ('position_world',), ('quaternion_xyzw',))
    cmd_gap, cmd_pos, _ = _record(inputs.get('motion_command'), ('target_position_world',), ('target_quaternion_wxyz',))
    commanded = None
    commanded_sigma = None
    achieved = None
    achieved_sigma = None
    if ref_pos is not None and cmd_pos is not None and ref_gap is not None and cmd_gap is not None:
        if ref_gap >= cmd_gap - GAP_TOL:
            commanded = _distance(ref_pos, cmd_pos)
            commanded_sigma = math.hypot(TCP_SIGMA, CMD_SIGMA)
    if ref_pos is not None and end_pos is not None and ref_gap is not None and end_gap is not None:
        if ref_gap > end_gap + GAP_TOL:
            achieved = _distance(end_pos, ref_pos)
            achieved_sigma = math.hypot(TCP_SIGMA, TCP_SIGMA)
    if commanded is not None:
        out['commanded_displacement_m'] = commanded
        out['commanded_displacement_uncertainty_m'] = commanded_sigma
    if achieved is not None:
        out['achieved_displacement_m'] = achieved
        out['achieved_displacement_uncertainty_m'] = achieved_sigma
    if commanded is not None and achieved is not None and commanded > 0.0:
        ratio = achieved / commanded
        out['displacement_ratio'] = ratio
        out['displacement_ratio_uncertainty'] = math.hypot(achieved_sigma / commanded,
                                                           ratio * commanded_sigma / commanded)
    s_gap, s_pos, s_quat = _record(inputs.get('part_start'), ('center_world',), ('quaternion_wxyz',))
    e_gap, e_pos, e_quat = _record(inputs.get('part_end'), ('center_world',), ('quaternion_wxyz',))
    if all(v is not None for v in (s_gap, e_gap, s_pos, e_pos, s_quat, e_quat)):
        if s_gap > e_gap + GAP_TOL:
            yaw_start = _yaw_deg(s_quat)
            yaw_end = _yaw_deg(e_quat)
            full_angle = _quat_angle_deg(s_quat, e_quat)
            if yaw_start is not None and yaw_end is not None and full_angle is not None:
                rotation = _wrap_deg(yaw_end - yaw_start)
                tilt = max(0.0, full_angle - abs(rotation))
                rotation_sigma = math.hypot(math.sqrt(2.0) * PART_YAW_SIGMA_DEG, 0.25 * tilt)
                out['joint_rotation_deg'] = rotation
                out['joint_rotation_uncertainty_deg'] = rotation_sigma
                chord = math.hypot(e_pos[0] - s_pos[0], e_pos[1] - s_pos[1])
                dz = abs(e_pos[2] - s_pos[2])
                theta = math.radians(abs(rotation))
                if (abs(rotation) >= HINGE_MIN_ROT_DEG and dz <= HINGE_MAX_DZ_M
                        and chord >= HINGE_MIN_CHORD_M and theta < math.pi):
                    half = theta / 2.0
                    sin_half = math.sin(half)
                    radius = chord / (2.0 * sin_half)
                    chord_sigma = math.sqrt(2.0) * PART_CENTRE_SIGMA_M
                    out['hinge_radius_m'] = radius
                    out['hinge_radius_uncertainty_m'] = math.hypot(
                        chord_sigma / (2.0 * sin_half),
                        radius * math.cos(half) / (2.0 * sin_half) * math.radians(rotation_sigma))
    if start is None or end is None or start_gap is None:
        out['engagement'] = 'insufficient_evidence'
        out['not_decided_reason'] = 'aperture_unavailable'
    elif any(v < SANE_LO or v > SANE_HI for v in start + end) or start_gap <= GAP_TOL:
        out['engagement'] = 'insufficient_evidence'
        out['not_decided_reason'] = 'contradictory_evidence'
    else:
        out['aperture_change_rad'] = {'left': end[0] - start[0], 'right': end[1] - start[1]}
        if cmd_gap is None or cmd_pos is None:
            out['engagement'] = 'insufficient_evidence'
            out['not_decided_reason'] = 'no_motion_commanded'
        elif all(v <= CLOSED for v in end):
            out['engagement'] = 'empty_closed'
        elif any(CLOSED < s < OPEN and e >= OPEN for s, e in zip(start, end)):
            out['engagement'] = 'slipping'
        elif all(v >= OPEN for v in end):
            out['engagement'] = 'insufficient_evidence'
            out['not_decided_reason'] = 'contradictory_evidence'
        elif sum(1 for v in end if v >= OPEN) == 1:
            out['engagement'] = 'one_pad_only'
        elif sum(1 for v in end if v <= CLOSED) == 1:
            out['engagement'] = 'slipping' if all(s > CLOSED for s in start) else 'one_pad_only'
        else:
            out['engagement'] = 'engaged_on_part'
    return out


# Host-generated deterministic comparison; scientific settings in critic.json.
from types import SimpleNamespace as _HostCase
from critic_math import compare_expected as _host_compare
from validation import validate_output as _host_validate_output
_HOST_OUTPUT_SCHEMA = {'normal': {'additionalProperties': False, 'properties': {'achieved_displacement_m': {'minimum': 0, 'type': ['number', 'null']}, 'achieved_displacement_uncertainty_m': {'minimum': 0, 'type': ['number', 'null']}, 'aperture_change_rad': {'additionalProperties': False, 'properties': {'left': {'type': ['number', 'null']}, 'right': {'type': ['number', 'null']}}, 'required': ['left', 'right'], 'type': 'object'}, 'commanded_displacement_m': {'minimum': 0, 'type': ['number', 'null']}, 'commanded_displacement_uncertainty_m': {'minimum': 0, 'type': ['number', 'null']}, 'displacement_ratio': {'minimum': 0, 'type': ['number', 'null']}, 'displacement_ratio_uncertainty': {'minimum': 0, 'type': ['number', 'null']}, 'engagement': {'enum': ['engaged_on_part', 'one_pad_only', 'empty_closed', 'slipping', 'insufficient_evidence']}, 'hinge_radius_m': {'minimum': 0, 'type': ['number', 'null']}, 'hinge_radius_uncertainty_m': {'minimum': 0, 'type': ['number', 'null']}, 'joint_rotation_deg': {'type': ['number', 'null']}, 'joint_rotation_uncertainty_deg': {'minimum': 0, 'type': ['number', 'null']}, 'not_decided_reason': {'enum': [None, 'no_motion_commanded', 'aperture_unavailable', 'part_not_observable', 'contradictory_evidence']}}, 'required': ['engagement', 'not_decided_reason', 'aperture_change_rad', 'commanded_displacement_m', 'commanded_displacement_uncertainty_m', 'achieved_displacement_m', 'achieved_displacement_uncertainty_m', 'displacement_ratio', 'displacement_ratio_uncertainty', 'joint_rotation_deg', 'joint_rotation_uncertainty_deg', 'hinge_radius_m', 'hinge_radius_uncertainty_m'], 'type': 'object'}, 'rejection': None}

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
