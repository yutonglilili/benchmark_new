import math

REACH_MIN_M = 0.10
REACH_MAX_M = 0.65
ARM_MAX_ABOVE_BASE_M = 0.35
TCP_MIN_ABOVE_BASE_M = 0.02
JOINT4_MAX_M = 0.46
JOINT4_RANGE_TOL_M = 0.001
MIN_APPROACH_HORIZONTAL = 0.5
EPS = 1e-9


def classify_case(case, api):
    return {
        'evaluation_status': 'quality',
        'reason': ('In-domain commanded world-frame TCP pose with measured base/joint4 fields: '
                   'the envelope verdict, the derived radius, TCP height, joint4 travel '
                   'remaining, the actionable correction and the closed unavailability '
                   'reasons are all computable from the public inputs alone.'),
    }


def _finite(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(out):
        return None
    return out


def _vector(value, length):
    if value is None:
        return None
    try:
        items = list(value)
    except TypeError:
        return None
    if len(items) != length:
        return None
    out = []
    for item in items:
        number = _finite(item)
        if number is None:
            return None
        out.append(number)
    return out


def _mapping(value):
    if hasattr(value, 'get'):
        return value
    return {}


def _base_pose(value):
    base = _mapping(value)
    x = _finite(base.get('x'))
    y = _finite(base.get('y'))
    z = _finite(base.get('z'))
    yaw = _finite(base.get('yaw_rad'))
    if x is None or y is None or z is None or yaw is None:
        return None
    return {'x': x, 'y': y, 'z': z, 'yaw_rad': yaw}


def _approach_axis(quaternion):
    if quaternion is None:
        return None
    norm = math.sqrt(sum(component * component for component in quaternion))
    if not math.isfinite(norm) or norm <= 1e-12:
        return None
    x, y, z, w = (component / norm for component in quaternion)
    return (1.0 - 2.0 * (y * y + z * z),
            2.0 * (x * y + z * w),
            2.0 * (x * z - y * w))


def _probe_status(probe):
    status = _mapping(probe).get('status')
    if status in ('found', 'not_found', 'unavailable'):
        return status
    return None


def _residual(probe, key):
    status = _probe_status(probe)
    if status not in ('found', 'not_found'):
        return None, 'pose_probe_unavailable'
    raw = _mapping(probe).get(key)
    if raw is None:
        return None, 'probe_residual_not_reported'
    value = _finite(raw)
    if value is None or value < 0.0:
        return None, 'probe_residual_invalid'
    return value, None


def _base_translation_candidate(target, forward, lateral, radius, bound, base_max):
    if radius is None or radius <= EPS:
        return None
    delta = radius - bound
    unit_forward = forward / radius
    unit_lateral = lateral / radius
    within = base_max is not None and abs(delta) <= base_max + EPS
    return {
        'kind': 'base_translation',
        'base_translation_robot_m': [delta * unit_forward, delta * unit_lateral],
        'retract_along_approach_m': None,
        'resulting_target_position_world_m': list(target),
        'resulting_radius_m': bound,
        'within_limits': bool(within),
    }


def _retract_candidate(target, quaternion, relative_x, relative_y, radius, inset, min_inset):
    if radius is None or radius <= REACH_MAX_M:
        return None
    axis = _approach_axis(quaternion)
    if axis is None:
        return None
    ax, ay, az = axis
    horizontal_sq = ax * ax + ay * ay
    if horizontal_sq < MIN_APPROACH_HORIZONTAL * MIN_APPROACH_HORIZONTAL:
        return None
    projection = relative_x * ax + relative_y * ay
    if projection <= 0.0:
        return None
    distance_sq = relative_x * relative_x + relative_y * relative_y
    discriminant = projection * projection - horizontal_sq * (distance_sq - REACH_MAX_M * REACH_MAX_M)
    if discriminant < 0.0:
        return None
    retract = (projection - math.sqrt(discriminant)) / horizontal_sq
    if not math.isfinite(retract) or retract <= 0.0:
        return None
    resulting = [target[0] - retract * ax,
                 target[1] - retract * ay,
                 target[2] - retract * az]
    if inset is not None and min_inset is not None:
        budget = max(0.0, inset - min_inset)
        within = retract <= budget + EPS
    else:
        within = False
    return {
        'kind': 'approach_retract',
        'base_translation_robot_m': None,
        'retract_along_approach_m': retract,
        'resulting_target_position_world_m': resulting,
        'resulting_radius_m': REACH_MAX_M,
        'within_limits': bool(within),
    }


def _verdict(values):
    inputs = _mapping(values)
    target = _vector(inputs.get('target_position_world_m'), 3)
    quaternion = _vector(inputs.get('target_quaternion_xyzw'), 4)
    base = _base_pose(inputs.get('base'))
    joint4 = _finite(inputs.get('joint4_position_m'))
    inset = _finite(inputs.get('commanded_inset_depth_m'))
    limits = _mapping(inputs.get('correction_limits'))
    base_max = _finite(limits.get('base_translation_max_m'))
    min_inset = _finite(limits.get('min_inset_depth_m'))
    payload = inputs.get('payload_held')
    probe = inputs.get('pose_probe')
    probe_status = _probe_status(probe)

    if joint4 is None:
        joint4_reason = 'joint_state_unavailable'
        remaining = None
    elif joint4 < -JOINT4_RANGE_TOL_M - EPS or joint4 > JOINT4_MAX_M + JOINT4_RANGE_TOL_M + EPS:
        joint4_reason = 'joint4_out_of_range'
        remaining = None
    else:
        joint4_reason = None
        remaining = max(0.0, JOINT4_MAX_M - joint4)

    forward = None
    lateral = None
    radius = None
    height = None
    if target is None:
        radius_reason = 'target_position_unavailable'
        height_reason = 'target_position_unavailable'
    elif base is None:
        radius_reason = 'base_pose_unavailable'
        height_reason = 'base_pose_unavailable'
    else:
        delta_x = target[0] - base['x']
        delta_y = target[1] - base['y']
        cos_yaw = math.cos(base['yaw_rad'])
        sin_yaw = math.sin(base['yaw_rad'])
        forward = cos_yaw * delta_x + sin_yaw * delta_y
        lateral = -sin_yaw * delta_x + cos_yaw * delta_y
        radius = math.hypot(forward, lateral)
        height = target[2] - base['z']
        radius_reason = None
        height_reason = None

    violation = None
    if radius is not None:
        if radius > REACH_MAX_M + EPS:
            violation = 'beyond_max_reach'
        elif radius < REACH_MIN_M - EPS:
            violation = 'inside_min_reach'
        if violation is None and height is not None:
            if height < TCP_MIN_ABOVE_BASE_M - EPS:
                violation = 'below_min_tcp_height'
            elif remaining is not None and height > ARM_MAX_ABOVE_BASE_M + remaining + EPS:
                violation = 'joint4_headroom_insufficient'

    correction = None
    if violation in ('beyond_max_reach', 'inside_min_reach'):
        relative_x = target[0] - base['x']
        relative_y = target[1] - base['y']
        bound = REACH_MAX_M if violation == 'beyond_max_reach' else REACH_MIN_M
        built = {
            'base_translation': _base_translation_candidate(target, forward, lateral, radius, bound, base_max),
            'approach_retract': None,
        }
        if violation == 'beyond_max_reach':
            built['approach_retract'] = _retract_candidate(target, quaternion, relative_x, relative_y, radius, inset, min_inset)
        if payload is True:
            order = ('approach_retract', 'base_translation')
        else:
            order = ('base_translation', 'approach_retract')
        candidates = [built[kind] for kind in order if built.get(kind) is not None]
        for candidate in candidates:
            if candidate['within_limits']:
                correction = candidate
                break
        if correction is None and candidates:
            correction = candidates[0]

    envelope_known = radius is not None and remaining is not None
    if violation in ('beyond_max_reach', 'inside_min_reach'):
        status = 'correction_required' if (correction is not None and correction['within_limits']) else 'infeasible'
    elif violation is not None:
        status = 'infeasible'
    elif envelope_known and quaternion is not None and probe_status == 'found':
        status = 'feasible'
    elif envelope_known and probe_status == 'not_found':
        status = 'infeasible'
    else:
        status = 'unknown'

    if violation is not None:
        binding_limit = violation
    elif status == 'infeasible' and probe_status == 'not_found':
        binding_limit = 'pose_probe_not_found'
    else:
        binding_limit = None

    if status == 'feasible':
        reachable = {'position_world_m': list(target), 'quaternion_xyzw': list(quaternion)}
        reachable_reason = None
    else:
        reachable = None
        if target is None or quaternion is None:
            reachable_reason = 'target_pose_unavailable'
        elif base is None:
            reachable_reason = 'base_pose_unavailable'
        elif violation is not None:
            reachable_reason = 'envelope_violation'
        elif remaining is None:
            reachable_reason = 'joint_state_unavailable'
        elif probe_status not in ('found', 'not_found'):
            reachable_reason = 'pose_probe_unavailable'
        else:
            reachable_reason = 'pose_probe_not_found'

    residual_position, residual_position_reason = _residual(probe, 'position_error_m')
    residual_orientation, residual_orientation_reason = _residual(probe, 'orientation_error_deg')

    return {
        'status': status,
        'binding_limit': binding_limit,
        'joint4_travel_remaining_m': remaining,
        'target_radius_m': radius,
        'tcp_height_above_base_m': height,
        'reachable_pose': reachable,
        'residual_position_error_m': residual_position,
        'residual_orientation_error_deg': residual_orientation,
        'correction': correction,
        'unavailable_reason': {
            'target_radius_m': radius_reason,
            'tcp_height_above_base_m': height_reason,
            'joint4_travel_remaining_m': joint4_reason,
            'reachable_pose': reachable_reason,
            'residual_position_error_m': residual_position_reason,
            'residual_orientation_error_deg': residual_orientation_reason,
            'correction': None if correction is not None else 'no_admissible_correction',
        },
    }


def _case_inputs(case):
    if hasattr(case, 'inputs'):
        return case.inputs
    if hasattr(case, 'get'):
        return case.get('inputs', case)
    return case


def expected_output(case, api):
    return _verdict(_case_inputs(case))


# Host-generated deterministic comparison; scientific settings in critic.json.
from types import SimpleNamespace as _HostCase
from critic_math import compare_expected as _host_compare
from validation import validate_output as _host_validate_output
_HOST_OUTPUT_SCHEMA = {'normal': {'type': 'object', 'additionalProperties': False, 'required': ['status', 'binding_limit', 'joint4_travel_remaining_m', 'target_radius_m', 'tcp_height_above_base_m', 'reachable_pose', 'residual_position_error_m', 'residual_orientation_error_deg', 'correction', 'unavailable_reason'], 'properties': {'status': {'enum': ['feasible', 'correction_required', 'infeasible', 'unknown']}, 'binding_limit': {'enum': ['beyond_max_reach', 'inside_min_reach', 'below_min_tcp_height', 'joint4_headroom_insufficient', 'pose_probe_not_found', None]}, 'joint4_travel_remaining_m': {'type': ['number', 'null']}, 'target_radius_m': {'type': ['number', 'null']}, 'tcp_height_above_base_m': {'type': ['number', 'null']}, 'reachable_pose': {'type': ['object', 'null'], 'additionalProperties': False, 'required': ['position_world_m', 'quaternion_xyzw'], 'properties': {'position_world_m': {'type': 'array', 'items': {'type': 'number'}, 'minItems': 3, 'maxItems': 3}, 'quaternion_xyzw': {'type': 'array', 'items': {'type': 'number'}, 'minItems': 4, 'maxItems': 4}}}, 'residual_position_error_m': {'type': ['number', 'null']}, 'residual_orientation_error_deg': {'type': ['number', 'null']}, 'correction': {'type': ['object', 'null'], 'additionalProperties': False, 'required': ['kind', 'base_translation_robot_m', 'retract_along_approach_m', 'resulting_target_position_world_m', 'resulting_radius_m', 'within_limits'], 'properties': {'kind': {'enum': ['base_translation', 'approach_retract']}, 'base_translation_robot_m': {'type': ['array', 'null'], 'items': {'type': 'number'}, 'minItems': 2, 'maxItems': 2}, 'retract_along_approach_m': {'type': ['number', 'null']}, 'resulting_target_position_world_m': {'type': 'array', 'items': {'type': 'number'}, 'minItems': 3, 'maxItems': 3}, 'resulting_radius_m': {'type': 'number'}, 'within_limits': {'type': 'boolean'}}}, 'unavailable_reason': {'type': 'object', 'additionalProperties': False, 'required': ['target_radius_m', 'tcp_height_above_base_m', 'joint4_travel_remaining_m', 'reachable_pose', 'residual_position_error_m', 'residual_orientation_error_deg', 'correction'], 'properties': {'target_radius_m': {'enum': ['target_position_unavailable', 'base_pose_unavailable', None]}, 'tcp_height_above_base_m': {'enum': ['target_position_unavailable', 'base_pose_unavailable', None]}, 'joint4_travel_remaining_m': {'enum': ['joint_state_unavailable', 'joint4_out_of_range', None]}, 'reachable_pose': {'enum': ['target_pose_unavailable', 'base_pose_unavailable', 'envelope_violation', 'joint_state_unavailable', 'pose_probe_unavailable', 'pose_probe_not_found', None]}, 'residual_position_error_m': {'enum': ['pose_probe_unavailable', 'probe_residual_not_reported', 'probe_residual_invalid', None]}, 'residual_orientation_error_deg': {'enum': ['pose_probe_unavailable', 'probe_residual_not_reported', 'probe_residual_invalid', None]}, 'correction': {'enum': ['no_admissible_correction', None]}}}}}, 'rejection': None}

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
