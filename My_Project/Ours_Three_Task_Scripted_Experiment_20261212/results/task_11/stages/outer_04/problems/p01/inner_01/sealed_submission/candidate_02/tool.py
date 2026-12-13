import math

import numpy as np

_REQUIRED_CLEARANCE_M = 0.05
_DEF = {'position_m': 0.020, 'seat_depth_m': 0.020, 'roll_rad': 0.34907, 'pitch_rad': 0.55851, 'yaw_rad': 0.08727}
_DEF_CAPS = {'forward_m': 0.28, 'lateral_m': 0.24, 'delta_yaw_rad': 0.3}
_SIGMA = {'position_m': None, 'orientation_rad': None, 'joint4_m': None, 'reason': 'measurement_sigma_unavailable'}
_MOTION_EPS = 1e-12


def _f(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _seq(value, size):
    if value is None:
        return None
    try:
        items = list(value)
    except TypeError:
        return None
    if len(items) != size:
        return None
    numbers = np.empty(size, dtype=float)
    for index, item in enumerate(items):
        number = _f(item)
        if number is None:
            return None
        numbers[index] = number
    return numbers


def _unit(value):
    numbers = _seq(value, 4)
    if numbers is None:
        return None
    norm = float(np.linalg.norm(numbers))
    if not math.isfinite(norm) or not norm > 0.0:
        return None
    return numbers / norm


def _arm(value):
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    number = _f(value)
    if number is None or not float(number).is_integer():
        return None
    return int(number)


def _pos(value, fallback):
    number = _f(value)
    if number is None or not number > 0.0:
        return fallback
    return number


def _clip(value, low, high):
    if value < low:
        return low
    if value > high:
        return high
    return value


def _rotation(quaternion):
    w, x, y, z = float(quaternion[0]), float(quaternion[1]), float(quaternion[2]), float(quaternion[3])
    return np.array([[1.0 - 2.0 * (y * y + z * z), 2.0 * (x * y - w * z), 2.0 * (x * z + w * y)],
                     [2.0 * (x * y + w * z), 1.0 - 2.0 * (x * x + z * z), 2.0 * (y * z - w * x)],
                     [2.0 * (x * z - w * y), 2.0 * (y * z + w * x), 1.0 - 2.0 * (x * x + y * y)]],
                    dtype=float)


def _rotation_z(angle):
    cosine = math.cos(angle)
    sine = math.sin(angle)
    return np.array([[cosine, -sine, 0.0], [sine, cosine, 0.0], [0.0, 0.0, 1.0]], dtype=float)


def _matrix_log(rotation):
    cosine = 0.5 * (float(rotation[0, 0]) + float(rotation[1, 1]) + float(rotation[2, 2]) - 1.0)
    cosine = max(-1.0, min(1.0, cosine))
    skew = 0.5 * np.array([rotation[2, 1] - rotation[1, 2],
                           rotation[0, 2] - rotation[2, 0],
                           rotation[1, 0] - rotation[0, 1]], dtype=float)
    sine = float(np.linalg.norm(skew))
    angle = math.atan2(sine, cosine)
    if sine > 1e-12:
        return skew * (angle / sine), angle
    if cosine > 0.0:
        return np.zeros(3, dtype=float), angle
    symmetric = 0.5 * (rotation + np.eye(3, dtype=float))
    index = int(np.argmax([symmetric[0, 0], symmetric[1, 1], symmetric[2, 2]]))
    axis = symmetric[:, index]
    axis_norm = float(np.linalg.norm(axis))
    if axis_norm > 0.0:
        axis = axis / axis_norm
    else:
        axis = np.zeros(3, dtype=float)
        axis[index] = 1.0
    return axis * angle, angle


def run(inputs):
    data = inputs if isinstance(inputs, dict) else {}
    req_raw = data.get('requested_seat_pose')
    req = req_raw if isinstance(req_raw, dict) else None
    meas_raw = data.get('measured_tcp_pose')
    meas = meas_raw if isinstance(meas_raw, dict) else {}
    base_raw = data.get('base')
    base = base_raw if isinstance(base_raw, dict) else None
    lim_raw = data.get('limits')
    lim = lim_raw if isinstance(lim_raw, dict) else {}
    cap_raw = data.get('caps')
    cap = cap_raw if isinstance(cap_raw, dict) else {}

    req_p = _seq(req.get('position_m'), 3) if req is not None else None
    req_q = _unit(req.get('quaternion_wxyz')) if req is not None else None
    req_arm = _arm(req.get('arm')) if req is not None else None
    meas_p = _seq(meas.get('position_m'), 3)
    meas_q = _unit(meas.get('quaternion_wxyz'))
    meas_arm = _arm(meas.get('arm'))
    mismatch = req_arm is not None and meas_arm is not None and req_arm != meas_arm

    base_p = None
    base_yaw = None
    if base is not None:
        bx_m = _f(base.get('x_m'))
        by_m = _f(base.get('y_m'))
        bz_m = _f(base.get('z_m'))
        yaw_m = _f(base.get('yaw_rad'))
        if None not in (bx_m, by_m, bz_m, yaw_m):
            base_p = np.array([bx_m, by_m, bz_m], dtype=float)
            base_yaw = yaw_m

    joint4 = _f(data.get('joint4_m'))
    clearance = _f(data.get('surface_clearance_m'))
    standoff = _f(data.get('min_standoff_m'))

    pos_lim = _pos(lim.get('position_m'), _DEF['position_m'])
    dep_lim = _pos(lim.get('seat_depth_m'), _DEF['seat_depth_m'])
    roll_lim = _pos(lim.get('roll_rad'), _DEF['roll_rad'])
    pitch_lim = _pos(lim.get('pitch_rad'), _DEF['pitch_rad'])
    yaw_lim = _pos(lim.get('yaw_rad'), _DEF['yaw_rad'])
    j4_range = _seq(lim.get('joint4_range_m'), 2)
    if j4_range is None or float(j4_range[0]) > float(j4_range[1]):
        j4_range = np.array([0.0, 0.46], dtype=float)
    f_cap = _pos(cap.get('forward_m'), _DEF_CAPS['forward_m'])
    l_cap = _pos(cap.get('lateral_m'), _DEF_CAPS['lateral_m'])
    y_cap = _pos(cap.get('delta_yaw_rad'), _DEF_CAPS['delta_yaw_rad'])

    def why(req_missing, meas_missing, meas_reason, needs_base=False):
        if mismatch:
            return 'arm_mismatch'
        if req_missing:
            return 'requested_seat_pose_unavailable'
        if meas_missing:
            return meas_reason
        if needs_base and (base_p is None or base_yaw is None):
            return 'base_pose_unavailable'
        return None

    pos_reason = why(req_p is None, meas_p is None, 'measured_tcp_position_unavailable')
    dep_reason = why(req_p is None or req_q is None, meas_p is None, 'measured_tcp_position_unavailable')
    ori_reason = why(req_q is None, meas_q is None, 'measured_tcp_orientation_unavailable')
    bf_reason = why(req_p is None, meas_p is None, 'measured_tcp_position_unavailable', True)

    dp = None
    norm = None
    if pos_reason is None:
        dp = meas_p - req_p
        norm = float(np.linalg.norm(dp))

    approach = None
    depth = None
    req_rotation = None
    meas_rotation = None
    if dep_reason is None:
        req_rotation = _rotation(req_q)
        approach = req_rotation[:, 0]
        depth = float(approach @ dp)

    roll = None
    pitch = None
    yaw = None
    total = None
    if ori_reason is None:
        meas_rotation = _rotation(meas_q)
        rotation_vector, total = _matrix_log(req_rotation.T @ meas_rotation)
        roll = float(rotation_vector[0])
        pitch = float(rotation_vector[1])
        yaw = float(rotation_vector[2])

    cos_yaw = None
    sin_yaw = None
    ax = None
    ay = None
    base_frame = None
    if bf_reason is None:
        cos_yaw = math.cos(base_yaw)
        sin_yaw = math.sin(base_yaw)
        ax = np.array([cos_yaw, sin_yaw, 0.0], dtype=float)
        ay = np.array([-sin_yaw, cos_yaw, 0.0], dtype=float)
        base_frame = (float(ax @ dp), float(ay @ dp), float(dp[2]))

    measured = {
        'position_world_m': {
            'x_m': None if dp is None else float(dp[0]),
            'y_m': None if dp is None else float(dp[1]),
            'z_m': None if dp is None else float(dp[2])},
        'position_norm_m': None if norm is None else float(norm),
        'seat_depth_m': None if depth is None else float(depth),
        'base_frame_m': {
            'forward_m': None if base_frame is None else float(base_frame[0]),
            'lateral_m': None if base_frame is None else float(base_frame[1]),
            'vertical_m': None if base_frame is None else float(base_frame[2])},
        'orientation_rad': {
            'roll_rad': None if roll is None else float(roll),
            'pitch_rad': None if pitch is None else float(pitch),
            'yaw_rad': None if yaw is None else float(yaw),
            'total_rad': None if total is None else float(total)},
    }

    reasons = {
        'position_norm_m': pos_reason,
        'seat_depth_m': dep_reason,
        'orientation_rad': ori_reason,
        'base_frame_m': bf_reason,
        'base_step': bf_reason,
        'joint4_target_m': None if joint4 is not None else 'joint_state_unavailable',
        'predicted_residual': bf_reason,
        'predicted_clearance_m': 'measured_clearance_unavailable' if clearance is None else 'plan_unavailable',
    }

    verdict = 'undetermined'
    actuator = 'none'
    step_f = None
    step_l = None
    step_y = None
    j4_target = None
    j4_delta = None
    predicted = None
    pred_clearance = None
    pred_inside = None
    binding = None

    plan_possible = (norm is not None and depth is not None and roll is not None
                     and base_frame is not None
                     and not (joint4 is None and abs(float(dp[2])) > pos_lim))
    if plan_possible:
        origin = base_p
        rel = meas_p - origin
        inside = bool(norm <= pos_lim and abs(depth) <= dep_lim and abs(roll) <= roll_lim
                      and abs(pitch) <= pitch_lim and abs(yaw) <= yaw_lim)
        df_des = 0.0
        dl_des = 0.0
        dyaw_des = 0.0
        df = 0.0
        dl = 0.0
        dyaw = 0.0
        j = 0.0
        j4_unclipped = joint4
        f_bound = False
        y_clipped = False
        if inside:
            verdict = 'already_inside'
            actuator = 'none'
            j4_target = joint4
            j4_delta = None if joint4 is None else 0.0
        else:
            dyaw_des = -yaw
            j_des = -float(dp[2])
            u = _rotation_z(dyaw_des) @ rel
            w = req_p - origin - u - np.array([0.0, 0.0, j_des], dtype=float)
            df_des = float(ax @ w)
            dl_des = float(ay @ w)
            dyaw = _clip(dyaw_des, -y_cap, y_cap)
            y_clipped = abs(dyaw_des) > y_cap
            if joint4 is None:
                j4_target = None
                j4_delta = None
                j4_unclipped = None
                j = 0.0
            else:
                j4_unclipped = joint4 + j_des
                j4_target = _clip(j4_unclipped, float(j4_range[0]), float(j4_range[1]))
                j = j4_target - joint4
                j4_delta = j
            if clearance is None:
                f_max = f_cap
                f_bound = False
            else:
                floor = standoff if standoff is not None else _REQUIRED_CLEARANCE_M
                f_max = max(0.0, min(f_cap, clearance - floor))
                f_bound = bool(df_des > f_max and f_max < f_cap)
            df = _clip(df_des, -f_cap, f_max)
            dl = _clip(dl_des, -l_cap, l_cap)
            moving = bool(abs(df) + abs(dl) + abs(dyaw) > _MOTION_EPS)
            lifting = bool(j4_target is not None and abs(j) > _MOTION_EPS)
            if moving and lifting:
                actuator = 'base_and_joint4'
            elif moving:
                actuator = 'base_step'
            elif lifting:
                actuator = 'joint4'
            else:
                actuator = 'none'
        step_f = df
        step_l = dl
        step_y = dyaw

        step_rotation = _rotation_z(dyaw) @ rel
        p_new = origin + df * ax + dl * ay + step_rotation + np.array([0.0, 0.0, j], dtype=float)
        dp_new = p_new - req_p
        pred_norm = float(np.linalg.norm(dp_new))
        pred_depth = float(approach @ dp_new)
        pred_bf = (float(ax @ dp_new), float(ay @ dp_new), float(dp_new[2]))
        predicted_relative = req_rotation.T @ (_rotation_z(dyaw) @ meas_rotation)
        pred_vector, pred_total = _matrix_log(predicted_relative)
        pred_roll = float(pred_vector[0])
        pred_pitch = float(pred_vector[1])
        pred_yaw = float(pred_vector[2])
        predicted = {
            'position_norm_m': float(pred_norm),
            'seat_depth_m': float(pred_depth),
            'base_frame_m': {'forward_m': float(pred_bf[0]),
                             'lateral_m': float(pred_bf[1]),
                             'vertical_m': float(pred_bf[2])},
            'orientation_rad': {'roll_rad': float(pred_roll),
                                'pitch_rad': float(pred_pitch),
                                'yaw_rad': float(pred_yaw),
                                'total_rad': float(pred_total)},
        }
        pred_inside = bool(pred_norm <= pos_lim and abs(pred_depth) <= dep_lim
                           and abs(pred_roll) <= roll_lim and abs(pred_pitch) <= pitch_lim
                           and abs(pred_yaw) <= yaw_lim)
        pred_clearance = None if clearance is None else float(clearance - df)
        if pred_clearance is not None:
            reasons['predicted_clearance_m'] = None
        if not inside:
            verdict = 'corrective_step' if pred_inside else 'infeasible'
        if verdict == 'infeasible':
            gates = (('position_norm', pred_norm, pos_lim, pred_norm),
                     ('seat_depth', abs(pred_depth), dep_lim, pred_depth),
                     ('roll', abs(pred_roll), roll_lim, pred_roll),
                     ('pitch', abs(pred_pitch), pitch_lim, pred_pitch),
                     ('yaw', abs(pred_yaw), yaw_lim, pred_yaw))
            gate_name = None
            gate_ratio = -1.0
            gate_value = 0.0
            gate_limit = 0.0
            for name, magnitude, limit, value in gates:
                if magnitude <= limit:
                    continue
                ratio = magnitude / limit
                if ratio > gate_ratio:
                    gate_ratio = ratio
                    gate_name = name
                    gate_value = value
                    gate_limit = limit
            if gate_name in ('roll', 'pitch'):
                binding = {'kind': 'orientation_not_closable', 'axis': gate_name,
                           'required': float(gate_value), 'allowed': float(gate_limit),
                           'unit': 'rad'}
            elif gate_name == 'yaw':
                binding = {'kind': 'per_call_step_bound' if y_clipped else 'orientation_not_closable',
                           'axis': 'yaw', 'required': float(dyaw_des),
                           'allowed': float(dyaw), 'unit': 'rad'}
            else:
                axis_name = 'forward'
                axis_size = abs(pred_bf[0])
                if abs(pred_bf[1]) > axis_size:
                    axis_name = 'lateral'
                    axis_size = abs(pred_bf[1])
                if abs(pred_bf[2]) > axis_size:
                    axis_name = 'vertical'
                if axis_name == 'forward':
                    if standoff is not None and f_bound:
                        kind = 'minimum_standoff'
                    elif f_bound:
                        kind = 'measured_clearance'
                    else:
                        kind = 'per_call_step_bound'
                    binding = {'kind': kind, 'axis': 'forward',
                               'required': float(df_des), 'allowed': float(df),
                               'unit': 'm'}
                elif axis_name == 'lateral':
                    binding = {'kind': 'per_call_step_bound', 'axis': 'lateral',
                               'required': float(dl_des), 'allowed': float(dl),
                               'unit': 'm'}
                else:
                    need = j4_unclipped if j4_unclipped is not None else float(dp_new[2])
                    have = j4_target if j4_target is not None else 0.0
                    binding = {'kind': 'joint4_range', 'axis': 'vertical',
                               'required': float(need), 'allowed': float(have),
                               'unit': 'm'}

    return {
        'verdict': verdict,
        'actuator': actuator,
        'measured_residual': measured,
        'base_step': {
            'forward_m': None if step_f is None else float(step_f),
            'lateral_m': None if step_l is None else float(step_l),
            'delta_yaw_rad': None if step_y is None else float(step_y)},
        'joint4_target_m': None if j4_target is None else float(j4_target),
        'joint4_delta_m': None if j4_delta is None else float(j4_delta),
        'predicted_residual': predicted,
        'predicted_clearance_m': pred_clearance,
        'predicted_inside': pred_inside,
        'binding_constraint': binding,
        'residual_sigma': dict(_SIGMA),
        'unavailable_reason': reasons,
        'motion_commanded': False,
    }
