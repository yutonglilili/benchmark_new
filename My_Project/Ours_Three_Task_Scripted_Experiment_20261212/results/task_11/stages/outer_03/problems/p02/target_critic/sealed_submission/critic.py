import math
import numpy as np

POSITION_M = 0.020
ORIENTATION_RAD = 0.20944
ROLL_RAD = 0.34907
PITCH_RAD = 0.55851
YAW_RAD = 0.08727
SEAT_DEPTH_M = 0.020
SEAT_CENTRE_SLACK_M = 0.020

DEFAULT_LIMITS = {
    'position_m': POSITION_M,
    'orientation_rad': ORIENTATION_RAD,
    'roll_rad': ROLL_RAD,
    'pitch_rad': PITCH_RAD,
    'yaw_rad': YAW_RAD,
    'seat_depth_m': SEAT_DEPTH_M,
}
AXIS_KEYS = ('roll_rad', 'pitch_rad', 'yaw_rad')
TERM_ORDER = ('position', 'seat_depth', 'orientation', 'roll', 'pitch', 'yaw')
POSE_KEYS = ('status', 'refined_pose', 'refined_target', 'position_residual_m',
             'orientation_residual_rad', 'wrist_offset_rad', 'seat_depth_m',
             'achievable_position_residual_m', 'achievable_orientation_residual_rad',
             'target_shift_m', 'target_shift_rad', 'terms', 'limiting_term',
             'limiting_margin', 'action', 'reposition_delta_world_m')
ALL_KEYS = ('status', 'nominal_solved', 'joint_target', 'joint_target_source',
            'refined_pose', 'refined_target', 'position_residual_m',
            'orientation_residual_rad', 'wrist_offset_rad', 'seat_depth_m',
            'achievable_position_residual_m', 'achievable_orientation_residual_rad',
            'target_shift_m', 'target_shift_rad', 'terms', 'limiting_term',
            'limiting_margin', 'action', 'reposition_delta_world_m')


def classify_case(case, api):
    return {'evaluation_status': 'quality',
            'reason': 'recorded read-only seat request and measured lift2_tcp pose with the published per-axis limits; the decision is deterministic rigid-pose arithmetic, so no missing independent reference is needed'}


def _finite_vector(value, size):
    if value is None:
        return None
    try:
        flat = np.asarray(value, dtype=float).reshape(-1)
    except Exception:
        return None
    if flat.size != size:
        return None
    vals = [float(x) for x in flat]
    if not all(math.isfinite(x) for x in vals):
        return None
    return np.asarray(vals, dtype=float)


def _pose(value):
    if not isinstance(value, dict):
        return None
    pos = _finite_vector(value.get('position_m'), 3)
    quat = _finite_vector(value.get('quaternion_wxyz'), 4)
    if pos is None or quat is None:
        return None
    norm = float(np.linalg.norm(quat))
    if not math.isfinite(norm) or norm <= 0.0:
        return None
    quat = quat / norm
    if quat[0] < 0.0:
        quat = -quat
    arm = value.get('arm', None)
    if arm is not None:
        try:
            arm = int(arm)
        except Exception:
            arm = None
    return pos, quat, arm


def _limit(limits, key):
    default = DEFAULT_LIMITS[key]
    if not isinstance(limits, dict):
        return default
    try:
        value = float(limits.get(key))
    except Exception:
        return default
    if not math.isfinite(value) or value <= 0.0:
        return default
    return value


def _rotation(quat):
    w, x, y, z = [float(c) for c in quat]
    return np.asarray([
        [1.0 - 2.0 * (y * y + z * z), 2.0 * (x * y - w * z), 2.0 * (x * z + w * y)],
        [2.0 * (x * y + w * z), 1.0 - 2.0 * (x * x + z * z), 2.0 * (y * z - w * x)],
        [2.0 * (x * z - w * y), 2.0 * (y * z + w * x), 1.0 - 2.0 * (x * x + y * y)],
    ], dtype=float)


def _quat_mul(a, b):
    aw, ax, ay, az = [float(c) for c in a]
    bw, bx, by, bz = [float(c) for c in b]
    return np.asarray([
        aw * bw - ax * bx - ay * by - az * bz,
        aw * bx + ax * bw + ay * bz - az * by,
        aw * by - ax * bz + ay * bw + az * bx,
        aw * bz + ax * by - ay * bx + az * bw,
    ], dtype=float)


def _quat_exp(vec):
    theta = float(np.linalg.norm(vec))
    if theta <= 1e-15:
        return np.asarray([1.0, 0.5 * float(vec[0]), 0.5 * float(vec[1]), 0.5 * float(vec[2])], dtype=float)
    half = 0.5 * theta
    scale = math.sin(half) / theta
    return np.asarray([math.cos(half), scale * float(vec[0]), scale * float(vec[1]), scale * float(vec[2])], dtype=float)


def _log(quat):
    vec4 = np.asarray([float(c) for c in quat], dtype=float)
    norm = float(np.linalg.norm(vec4))
    if not math.isfinite(norm) or norm <= 0.0:
        return np.zeros(3)
    vec4 = vec4 / norm
    if vec4[0] < 0.0:
        vec4 = -vec4
    vec = vec4[1:]
    nvec = float(np.linalg.norm(vec))
    if nvec <= 1e-15:
        return np.zeros(3)
    angle = 2.0 * math.atan2(nvec, float(vec4[0]))
    return (angle / nvec) * vec


def _complete_joint(value):
    return _finite_vector(value, 20)


def _case_inputs(case):
    inputs = getattr(case, 'inputs', None)
    if inputs is None and isinstance(case, dict):
        inputs = case.get('inputs')
    if inputs is None:
        return {}
    return inputs


def expected_output(case, api):
    inputs = _case_inputs(case)
    limits = inputs.get('limits')
    lim = {}
    for key in DEFAULT_LIMITS:
        lim[key] = _limit(limits, key)

    result = {}
    reason = {}
    for key in ALL_KEYS:
        result[key] = None
        reason[key] = None

    requested = _complete_joint(inputs.get('requested_joint_target'))
    measured_joints = _complete_joint(inputs.get('measured_joint_positions'))
    if requested is not None:
        result['nominal_solved'] = True
        result['joint_target'] = [float(x) for x in requested]
        result['joint_target_source'] = 'requested_ik'
    else:
        reason['nominal_solved'] = 'target_unavailable'
        if measured_joints is not None:
            result['joint_target'] = [float(x) for x in measured_joints]
            result['joint_target_source'] = 'measured_state'
        else:
            reason['joint_target'] = 'target_unavailable'
            reason['joint_target_source'] = 'target_unavailable'

    seat = _pose(inputs.get('seat_request'))
    attained = _pose(inputs.get('measured_pose'))

    blocked = None
    if seat is None or attained is None:
        blocked = 'pose_unavailable'
    elif seat[2] is not None and attained[2] is not None and seat[2] != attained[2]:
        blocked = 'arm_mismatch'
    if blocked is not None:
        for key in POSE_KEYS:
            result[key] = None
            reason[key] = blocked
        result['unavailable_reason'] = reason
        return result

    p_req, q_req, arm_req = seat
    p_meas, q_meas, arm_meas = attained

    rotation = _rotation(q_req)
    axes = [rotation[:, 0], rotation[:, 1], rotation[:, 2]]
    delta = p_meas - p_req
    distance = float(np.linalg.norm(delta))
    rotvec = _log(_quat_mul(np.asarray([q_req[0], -q_req[1], -q_req[2], -q_req[3]], dtype=float), q_meas))
    ori = float(np.linalg.norm(rotvec))
    seat_depth = float(np.dot(delta, axes[0]))
    wrist = {}
    for idx, key in enumerate(AXIS_KEYS):
        wrist[key] = float(np.dot(rotvec, axes[idx]))

    nominal = (
        distance <= lim['position_m']
        and abs(seat_depth) <= lim['seat_depth_m']
        and ori <= lim['orientation_rad']
        and abs(wrist['roll_rad']) <= lim['roll_rad']
        and abs(wrist['pitch_rad']) <= lim['pitch_rad']
        and abs(wrist['yaw_rad']) <= lim['yaw_rad']
    )

    if nominal:
        target_pos = p_req.copy()
        target_quat = q_req.copy()
        shift_m = 0.0
        shift_rad = {'roll_rad': 0.0, 'pitch_rad': 0.0, 'yaw_rad': 0.0}
        delta_shift = delta.copy()
        rotvec_refined = rotvec.copy()
    else:
        slack = min(SEAT_CENTRE_SLACK_M, distance)
        if distance > 0.0:
            delta_p = (slack / distance) * delta
        else:
            delta_p = np.zeros(3)
        target_pos = p_req + delta_p
        delta_shift = p_meas - target_pos
        fraction = 1.0
        for idx, key in enumerate(AXIS_KEYS):
            comp = abs(float(rotvec[idx]))
            if comp > 0.0:
                fraction = min(fraction, lim[key] / comp)
        fraction = min(1.0, max(0.0, fraction))
        applied = fraction * rotvec
        target_quat = _quat_mul(q_req, _quat_exp(applied))
        qnorm = float(np.linalg.norm(target_quat))
        if qnorm > 0.0:
            target_quat = target_quat / qnorm
        if target_quat[0] < 0.0:
            target_quat = -target_quat
        rotvec_refined = (1.0 - fraction) * rotvec
        shift_m = float(np.linalg.norm(delta_p))
        shift_rad = {}
        for idx, key in enumerate(AXIS_KEYS):
            shift_rad[key] = float(applied[idx])

    target_rotation = _rotation(target_quat)
    target_axes = [target_rotation[:, 0], target_rotation[:, 1], target_rotation[:, 2]]
    residuals = {
        'position': float(np.linalg.norm(delta_shift)),
        'seat_depth': abs(float(np.dot(delta_shift, target_axes[0]))),
        'orientation': float(np.linalg.norm(rotvec_refined)),
        'roll': abs(float(np.dot(rotvec_refined, target_axes[0]))),
        'pitch': abs(float(np.dot(rotvec_refined, target_axes[1]))),
        'yaw': abs(float(np.dot(rotvec_refined, target_axes[2]))),
    }
    term_limits = {
        'position': lim['position_m'],
        'seat_depth': lim['seat_depth_m'],
        'orientation': lim['orientation_rad'],
        'roll': lim['roll_rad'],
        'pitch': lim['pitch_rad'],
        'yaw': lim['yaw_rad'],
    }
    terms = {}
    for key in TERM_ORDER:
        terms[key] = {'margin': float(term_limits[key] - residuals[key]),
                      'pass': bool(residuals[key] <= term_limits[key])}
    best_key = TERM_ORDER[0]
    best_ratio = None
    for key in TERM_ORDER:
        ratio = residuals[key] / term_limits[key]
        if best_ratio is None or ratio > best_ratio:
            best_ratio = ratio
            best_key = key

    if nominal:
        status = 'nominal_feasible'
        action = 'close_now'
    elif all(residuals[key] <= term_limits[key] for key in TERM_ORDER):
        status = 'refined_feasible'
        action = 'close_and_verify'
    else:
        status = 'infeasible_within_cone'
        if best_key in ('position', 'seat_depth'):
            action = 'reposition'
        else:
            action = 'reaim'

    result['position_residual_m'] = float(distance)
    result['orientation_residual_rad'] = float(ori)
    result['wrist_offset_rad'] = {key: float(wrist[key]) for key in AXIS_KEYS}
    result['seat_depth_m'] = float(seat_depth)
    result['achievable_position_residual_m'] = float(residuals['position'])
    result['achievable_orientation_residual_rad'] = float(residuals['orientation'])
    result['target_shift_m'] = float(shift_m)
    result['target_shift_rad'] = {key: float(shift_rad[key]) for key in AXIS_KEYS}
    result['terms'] = terms
    result['limiting_term'] = best_key
    result['limiting_margin'] = float(term_limits[best_key] - residuals[best_key])
    result['reposition_delta_world_m'] = [float(x) for x in (p_req - p_meas)]

    refined_pose = {'position_m': [float(x) for x in p_meas],
                    'quaternion_wxyz': [float(x) for x in q_meas],
                    'arm': arm_meas}
    refined_target = {'position_m': [float(x) for x in target_pos],
                      'quaternion_wxyz': [float(x) for x in target_quat],
                      'arm': arm_req}
    if status == 'infeasible_within_cone':
        refined_pose = None
        refined_target = None
        reason['refined_pose'] = 'no_admissible_pose'
        reason['refined_target'] = 'no_admissible_pose'

    result['refined_pose'] = refined_pose
    result['refined_target'] = refined_target
    result['status'] = status
    result['action'] = action

    if status in ('nominal_feasible', 'refined_feasible') and result['joint_target'] is None:
        result['status'] = None
        result['refined_pose'] = None
        result['refined_target'] = None
        result['action'] = None
        reason['status'] = 'target_unavailable'
        reason['refined_pose'] = 'target_unavailable'
        reason['refined_target'] = 'target_unavailable'
        reason['action'] = 'target_unavailable'

    result['unavailable_reason'] = reason
    return result


# Host-generated deterministic comparison; scientific settings in critic.json.
from types import SimpleNamespace as _HostCase
from critic_math import compare_expected as _host_compare
from validation import validate_output as _host_validate_output
_HOST_OUTPUT_SCHEMA = {'normal': {'type': 'object', 'additionalProperties': False, 'required': ['status', 'nominal_solved', 'joint_target', 'joint_target_source', 'refined_pose', 'refined_target', 'position_residual_m', 'orientation_residual_rad', 'wrist_offset_rad', 'seat_depth_m', 'achievable_position_residual_m', 'achievable_orientation_residual_rad', 'target_shift_m', 'target_shift_rad', 'terms', 'limiting_term', 'limiting_margin', 'action', 'reposition_delta_world_m', 'unavailable_reason'], 'properties': {'status': {'enum': ['nominal_feasible', 'refined_feasible', 'infeasible_within_cone', None]}, 'nominal_solved': {'type': ['boolean', 'null']}, 'joint_target': {'type': ['array', 'null'], 'items': {'type': 'number'}, 'minItems': 20, 'maxItems': 20}, 'joint_target_source': {'enum': ['requested_ik', 'measured_state', None]}, 'refined_pose': {'type': ['object', 'null'], 'additionalProperties': False, 'required': ['position_m', 'quaternion_wxyz', 'arm'], 'properties': {'position_m': {'type': 'array', 'items': {'type': 'number'}, 'minItems': 3, 'maxItems': 3}, 'quaternion_wxyz': {'type': 'array', 'items': {'type': 'number'}, 'minItems': 4, 'maxItems': 4}, 'arm': {'type': ['integer', 'null']}}}, 'refined_target': {'type': ['object', 'null'], 'additionalProperties': False, 'required': ['position_m', 'quaternion_wxyz', 'arm'], 'properties': {'position_m': {'type': 'array', 'items': {'type': 'number'}, 'minItems': 3, 'maxItems': 3}, 'quaternion_wxyz': {'type': 'array', 'items': {'type': 'number'}, 'minItems': 4, 'maxItems': 4}, 'arm': {'type': ['integer', 'null']}}}, 'position_residual_m': {'type': ['number', 'null']}, 'orientation_residual_rad': {'type': ['number', 'null']}, 'wrist_offset_rad': {'type': ['object', 'null'], 'additionalProperties': False, 'required': ['roll_rad', 'pitch_rad', 'yaw_rad'], 'properties': {'roll_rad': {'type': 'number'}, 'pitch_rad': {'type': 'number'}, 'yaw_rad': {'type': 'number'}}}, 'seat_depth_m': {'type': ['number', 'null']}, 'achievable_position_residual_m': {'type': ['number', 'null']}, 'achievable_orientation_residual_rad': {'type': ['number', 'null']}, 'target_shift_m': {'type': ['number', 'null']}, 'target_shift_rad': {'type': ['object', 'null'], 'additionalProperties': False, 'required': ['roll_rad', 'pitch_rad', 'yaw_rad'], 'properties': {'roll_rad': {'type': 'number'}, 'pitch_rad': {'type': 'number'}, 'yaw_rad': {'type': 'number'}}}, 'terms': {'type': ['object', 'null'], 'additionalProperties': False, 'required': ['position', 'seat_depth', 'orientation', 'roll', 'pitch', 'yaw'], 'properties': {'position': {'type': 'object', 'additionalProperties': False, 'required': ['margin', 'pass'], 'properties': {'margin': {'type': 'number'}, 'pass': {'type': 'boolean'}}}, 'seat_depth': {'type': 'object', 'additionalProperties': False, 'required': ['margin', 'pass'], 'properties': {'margin': {'type': 'number'}, 'pass': {'type': 'boolean'}}}, 'orientation': {'type': 'object', 'additionalProperties': False, 'required': ['margin', 'pass'], 'properties': {'margin': {'type': 'number'}, 'pass': {'type': 'boolean'}}}, 'roll': {'type': 'object', 'additionalProperties': False, 'required': ['margin', 'pass'], 'properties': {'margin': {'type': 'number'}, 'pass': {'type': 'boolean'}}}, 'pitch': {'type': 'object', 'additionalProperties': False, 'required': ['margin', 'pass'], 'properties': {'margin': {'type': 'number'}, 'pass': {'type': 'boolean'}}}, 'yaw': {'type': 'object', 'additionalProperties': False, 'required': ['margin', 'pass'], 'properties': {'margin': {'type': 'number'}, 'pass': {'type': 'boolean'}}}}}, 'limiting_term': {'enum': ['position', 'seat_depth', 'orientation', 'roll', 'pitch', 'yaw', None]}, 'limiting_margin': {'type': ['number', 'null']}, 'action': {'enum': ['close_now', 'close_and_verify', 'reposition', 'reaim', None]}, 'reposition_delta_world_m': {'type': ['array', 'null'], 'items': {'type': 'number'}, 'minItems': 3, 'maxItems': 3}, 'unavailable_reason': {'type': 'object', 'additionalProperties': {'enum': ['pose_unavailable', 'arm_mismatch', 'no_admissible_pose', 'target_unavailable', None]}, 'required': ['status', 'nominal_solved', 'joint_target', 'joint_target_source', 'refined_pose', 'refined_target', 'position_residual_m', 'orientation_residual_rad', 'wrist_offset_rad', 'seat_depth_m', 'achievable_position_residual_m', 'achievable_orientation_residual_rad', 'target_shift_m', 'target_shift_rad', 'terms', 'limiting_term', 'limiting_margin', 'action', 'reposition_delta_world_m']}}}, 'rejection': None}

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
