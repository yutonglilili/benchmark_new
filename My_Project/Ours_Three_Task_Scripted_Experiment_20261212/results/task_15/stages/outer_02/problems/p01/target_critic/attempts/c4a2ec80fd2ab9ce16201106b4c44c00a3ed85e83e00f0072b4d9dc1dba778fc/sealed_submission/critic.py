import math

REACH_MIN_M = 0.10
REACH_MAX_M = 0.65
ARM_MAX_ABOVE_BASE_M = 0.35
TCP_MIN_ABOVE_BASE_M = 0.02
JOINT4_MAX_M = 0.46
JOINT4_RANGE_TOL_M = 0.001
MIN_APPROACH_HORIZONTAL = 0.5
EPS = 1e-9

ENVELOPE_LIMITS = ('beyond_max_reach', 'inside_min_reach',
                   'below_min_tcp_height', 'joint4_headroom_insufficient')


def classify_case(case, api):
    return {'evaluation_status': 'quality',
            'reason': 'Commanded world-frame Lift2 TCP pose with public base, joint4, payload, inset-depth, correction-budget and pose-probe inputs; the published envelope rules, measured radius and height, remaining joint4 travel in metres, status, binding limit, correction and every per-quantity unavailable reason are recomputed from those public inputs.'}


def _field(value, name, default=None):
    if value is None:
        return default
    getter = getattr(value, 'get', None)
    if callable(getter):
        try:
            found = getter(name, default)
        except TypeError:
            found = getter(name)
        return default if found is None else found
    return getattr(value, name, default)


def _case_inputs(case):
    inputs = _field(case, 'inputs')
    if inputs is None:
        inputs = case
    if not isinstance(inputs, dict):
        try:
            inputs = dict(inputs)
        except (TypeError, ValueError):
            return {}
    return inputs


def _finite(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    return number


def _series(value, size):
    if value is None:
        return None
    try:
        items = list(value)
    except TypeError:
        return None
    if len(items) != size or isinstance(value, (str, bytes)):
        return None
    numbers = []
    for item in items:
        number = _finite(item)
        if number is None:
            return None
        numbers.append(number)
    return numbers


def _base_pose(value):
    if value is None:
        return None
    pose = {}
    for key in ('x', 'y', 'z', 'yaw_rad'):
        number = _finite(_field(value, key))
        if number is None:
            return None
        pose[key] = number
    return pose


def _probe(value):
    if value is None:
        return None
    status = _field(value, 'status')
    if not isinstance(status, str) or status not in ('found', 'not_found', 'unavailable'):
        return None
    return {'status': status,
            'raw_position_error_m': _field(value, 'position_error_m'),
            'raw_orientation_error_deg': _field(value, 'orientation_error_deg')}


def _residuals(probe):
    if probe is None or probe['status'] != 'found':
        return None, 'pose_probe_unavailable', None, 'pose_probe_unavailable'
    resolved = []
    for raw in (probe['raw_position_error_m'], probe['raw_orientation_error_deg']):
        if raw is None:
            resolved.extend([None, 'probe_residual_not_reported'])
            continue
        number = _finite(raw)
        if number is None:
            resolved.extend([None, 'probe_residual_invalid'])
        else:
            resolved.extend([number, None])
    return resolved[0], resolved[1], resolved[2], resolved[3]


def _approach_axis(quaternion_xyzw):
    if quaternion_xyzw is None:
        return None
    x, y, z, w = quaternion_xyzw
    norm = math.sqrt(x * x + y * y + z * z + w * w)
    if not math.isfinite(norm) or norm <= 0.0:
        return None
    x, y, z, w = x / norm, y / norm, z / norm, w / norm
    return [1.0 - 2.0 * (y * y + z * z),
            2.0 * (x * y + z * w),
            2.0 * (x * z - y * w)]


def _verdict(inputs):
    position = _series(_field(inputs, 'target_position_world_m'), 3)
    quaternion = _series(_field(inputs, 'target_quaternion_xyzw'), 4)
    base = _base_pose(_field(inputs, 'base'))
    probe = _probe(_field(inputs, 'pose_probe'))
    joint4 = _finite(_field(inputs, 'joint4_position_m'))
    payload = _field(inputs, 'payload_held')
    if not isinstance(payload, bool):
        payload = None
    inset = _finite(_field(inputs, 'commanded_inset_depth_m'))
    limits = _field(inputs, 'correction_limits')
    base_budget = _finite(_field(limits, 'base_translation_max_m'))
    min_inset = _finite(_field(limits, 'min_inset_depth_m'))

    if joint4 is None:
        remaining = None
        remaining_reason = 'joint_state_unavailable'
    elif joint4 < -JOINT4_RANGE_TOL_M or joint4 > JOINT4_MAX_M + JOINT4_RANGE_TOL_M:
        remaining = None
        remaining_reason = 'joint4_out_of_range'
    else:
        remaining = max(0.0, JOINT4_MAX_M - joint4)
        remaining_reason = None

    cos_yaw = 0.0
    sin_yaw = 0.0
    rel_x = 0.0
    rel_y = 0.0
    forward = None
    lateral = None
    radius = None
    height = None
    if position is not None and base is not None:
        rel_x = position[0] - base['x']
        rel_y = position[1] - base['y']
        cos_yaw = math.cos(base['yaw_rad'])
        sin_yaw = math.sin(base['yaw_rad'])
        forward = cos_yaw * rel_x + sin_yaw * rel_y
        lateral = -sin_yaw * rel_x + cos_yaw * rel_y
        radius = math.hypot(forward, lateral)
        height = position[2] - base['z']

    if radius is None:
        if position is None:
            radius_reason = 'target_position_unavailable'
        else:
            radius_reason = 'base_pose_unavailable'
        height_reason = radius_reason
    else:
        radius_reason = None
        height_reason = None

    binding = None
    if radius is not None:
        if radius > REACH_MAX_M + EPS:
            binding = 'beyond_max_reach'
        elif radius < REACH_MIN_M - EPS:
            binding = 'inside_min_reach'
        elif height < TCP_MIN_ABOVE_BASE_M - EPS:
            binding = 'below_min_tcp_height'
        elif remaining is not None and height > ARM_MAX_ABOVE_BASE_M + remaining + EPS:
            binding = 'joint4_headroom_insufficient'

    correction = None
    if binding in ('beyond_max_reach', 'inside_min_reach') and radius is not None and radius > EPS:
        bound = REACH_MAX_M if binding == 'beyond_max_reach' else REACH_MIN_M
        delta = radius - bound
        unit_forward = forward / radius
        unit_lateral = lateral / radius
        base_candidate = {
            'kind': 'base_translation',
            'base_translation_robot_m': [unit_forward * delta, unit_lateral * delta],
            'retract_along_approach_m': None,
            'resulting_target_position_world_m': [position[0], position[1], position[2]],
            'resulting_radius_m': bound,
            'within_limits': base_budget is not None and abs(delta) <= base_budget + EPS,
        }
        retract_candidate = None
        if binding == 'beyond_max_reach':
            axis = _approach_axis(quaternion)
            if axis is not None:
                horizontal = math.hypot(axis[0], axis[1])
                dot = rel_x * axis[0] + rel_y * axis[1]
                if horizontal >= MIN_APPROACH_HORIZONTAL - EPS and dot > EPS:
                    quad_a = horizontal * horizontal
                    quad_b = -2.0 * dot
                    quad_c = rel_x * rel_x + rel_y * rel_y - REACH_MAX_M * REACH_MAX_M
                    discriminant = quad_b * quad_b - 4.0 * quad_a * quad_c
                    if discriminant >= 0.0:
                        root = math.sqrt(discriminant)
                        roots = [(-quad_b - root) / (2.0 * quad_a),
                                 (-quad_b + root) / (2.0 * quad_a)]
                        positive = [value for value in roots if value > EPS]
                        if positive:
                            depth = min(positive)
                            retracted = [position[0] - depth * axis[0],
                                         position[1] - depth * axis[1],
                                         position[2] - depth * axis[2]]
                            new_rel_x = retracted[0] - base['x']
                            new_rel_y = retracted[1] - base['y']
                            new_forward = cos_yaw * new_rel_x + sin_yaw * new_rel_y
                            new_lateral = -sin_yaw * new_rel_x + cos_yaw * new_rel_y
                            budget = None
                            if inset is not None and min_inset is not None:
                                budget = max(0.0, inset - min_inset)
                            retract_candidate = {
                                'kind': 'approach_retract',
                                'base_translation_robot_m': None,
                                'retract_along_approach_m': depth,
                                'resulting_target_position_world_m': retracted,
                                'resulting_radius_m': math.hypot(new_forward, new_lateral),
                                'within_limits': budget is not None and depth <= budget + EPS,
                            }
        ordered = ([retract_candidate, base_candidate] if payload is True
                   else [base_candidate, retract_candidate])
        ordered = [candidate for candidate in ordered if candidate is not None]
        for candidate in ordered:
            if candidate['within_limits']:
                correction = candidate
                break
        if correction is None and ordered:
            correction = ordered[0]

    fully_measured = (position is not None and quaternion is not None
                      and base is not None and remaining is not None)
    probe_found = probe is not None and probe['status'] == 'found'
    probe_failed = probe is not None and probe['status'] == 'not_found'
    if binding is not None:
        status = ('correction_required'
                  if correction is not None and correction['within_limits'] else 'infeasible')
    elif fully_measured and probe_found:
        status = 'feasible'
    elif fully_measured and probe_failed:
        status = 'infeasible'
    else:
        status = 'unknown'

    if binding is not None:
        binding_limit = binding
    elif status == 'infeasible' and probe_failed:
        binding_limit = 'pose_probe_not_found'
    else:
        binding_limit = None

    if status == 'feasible':
        reachable_pose = {'position_world_m': [position[0], position[1], position[2]],
                          'quaternion_xyzw': [quaternion[0], quaternion[1],
                                              quaternion[2], quaternion[3]]}
        reachable_reason = None
    else:
        reachable_pose = None
        if position is None or quaternion is None:
            reachable_reason = 'target_pose_unavailable'
        elif base is None:
            reachable_reason = 'base_pose_unavailable'
        elif binding in ENVELOPE_LIMITS:
            reachable_reason = 'envelope_violation'
        elif remaining is None:
            reachable_reason = 'joint_state_unavailable'
        elif probe is None or probe['status'] == 'unavailable':
            reachable_reason = 'pose_probe_unavailable'
        else:
            reachable_reason = 'pose_probe_not_found'

    residual_position, residual_position_reason, residual_orientation, residual_orientation_reason = _residuals(probe)

    return {
        'status': status,
        'binding_limit': binding_limit,
        'joint4_travel_remaining_m': remaining,
        'target_radius_m': radius,
        'tcp_height_above_base_m': height,
        'reachable_pose': reachable_pose,
        'residual_position_error_m': residual_position,
        'residual_orientation_error_deg': residual_orientation,
        'correction': correction,
        'unavailable_reason': {
            'target_radius_m': radius_reason,
            'tcp_height_above_base_m': height_reason,
            'joint4_travel_remaining_m': remaining_reason,
            'reachable_pose': reachable_reason,
            'residual_position_error_m': residual_position_reason,
            'residual_orientation_error_deg': residual_orientation_reason,
            'correction': 'no_admissible_correction' if correction is None else None,
        },
    }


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
