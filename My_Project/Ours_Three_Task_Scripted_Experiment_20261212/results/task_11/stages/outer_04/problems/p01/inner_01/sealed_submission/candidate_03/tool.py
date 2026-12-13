import math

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
    numbers = []
    for item in items:
        number = _f(item)
        if number is None:
            return None
        numbers.append(number)
    return numbers


def _unit(value):
    numbers = _seq(value, 4)
    if numbers is None:
        return None
    norm = math.hypot(math.hypot(numbers[0], numbers[1]), math.hypot(numbers[2], numbers[3]))
    if not norm > 0.0 or not math.isfinite(norm):
        return None
    return [numbers[0] / norm, numbers[1] / norm, numbers[2] / norm, numbers[3] / norm]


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


def _transform(x_value, y_value, z_value, yaw_value):
    cosine = math.cos(yaw_value)
    sine = math.sin(yaw_value)
    return [[cosine, -sine, 0.0, x_value],
            [sine, cosine, 0.0, y_value],
            [0.0, 0.0, 1.0, z_value],
            [0.0, 0.0, 0.0, 1.0]]


def _inverse(matrix):
    transposed = [[matrix[j][i] for j in range(3)] for i in range(3)]
    translation = [-sum(transposed[i][j] * matrix[j][3] for j in range(3)) for i in range(3)]
    return [[transposed[0][0], transposed[0][1], transposed[0][2], translation[0]],
            [transposed[1][0], transposed[1][1], transposed[1][2], translation[1]],
            [transposed[2][0], transposed[2][1], transposed[2][2], translation[2]],
            [0.0, 0.0, 0.0, 1.0]]


def _apply(matrix, point):
    return [matrix[i][0] * point[0] + matrix[i][1] * point[1] + matrix[i][2] * point[2] + matrix[i][3]
            for i in range(3)]


def _rotz(angle, point):
    cosine = math.cos(angle)
    sine = math.sin(angle)
    return [cosine * point[0] - sine * point[1],
            sine * point[0] + cosine * point[1],
            point[2]]


def _solve2(a, b, c, d, e, f):
    determinant = a * d - b * c
    if determinant == 0.0 or not math.isfinite(determinant):
        return None, None
    return ((e * d - b * f) / determinant, (a * f - e * c) / determinant)


def _axis(quaternion):
    w, x, y, z = quaternion
    return (1.0 - 2.0 * (y * y + z * z),
            2.0 * (x * y + w * z),
            2.0 * (x * z - w * y))


def _mul(a, b):
    aw, ax, ay, az = a
    bw, bx, by, bz = b
    return (aw * bw - ax * bx - ay * by - az * bz,
            aw * bx + ax * bw + ay * bz - az * by,
            aw * by - ax * bz + ay * bw + az * bx,
            aw * bz + ax * by - ay * bx + az * bw)


def _log(reference, other):
    relative = _mul((reference[0], -reference[1], -reference[2], -reference[3]), tuple(other))
    if relative[0] < 0.0:
        relative = (-relative[0], -relative[1], -relative[2], -relative[3])
    vector_norm = math.hypot(math.hypot(relative[1], relative[2]), relative[3])
    angle = 2.0 * math.atan2(vector_norm, relative[0])
    if vector_norm > 0.0:
        scale = angle / vector_norm
        return (relative[1] * scale, relative[2] * scale, relative[3] * scale), angle
    return (0.0, 0.0, 0.0), angle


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
            base_p = (bx_m, by_m, bz_m)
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
    if j4_range is None or j4_range[0] > j4_range[1]:
        j4_range = [0.0, 0.46]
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
        dp = (meas_p[0] - req_p[0], meas_p[1] - req_p[1], meas_p[2] - req_p[2])
        norm = math.hypot(math.hypot(dp[0], dp[1]), dp[2])

    approach = None
    depth = None
    if dep_reason is None:
        approach = _axis(req_q)
        depth = approach[0] * dp[0] + approach[1] * dp[1] + approach[2] * dp[2]

    roll = None
    pitch = None
    yaw = None
    total = None
    if ori_reason is None:
        rotation_vector, total = _log(req_q, meas_q)
        roll, pitch, yaw = rotation_vector

    world_from_base = None
    base_from_world = None
    measured_in_base = None
    requested_in_base = None
    base_frame = None
    if bf_reason is None:
        world_from_base = _transform(base_p[0], base_p[1], base_p[2], base_yaw)
        base_from_world = _inverse(world_from_base)
        measured_in_base = _apply(base_from_world, meas_p)
        requested_in_base = _apply(base_from_world, req_p)
        base_frame = (measured_in_base[0] - requested_in_base[0],
                      measured_in_base[1] - requested_in_base[1],
                      measured_in_base[2] - requested_in_base[2])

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
                     and not (joint4 is None and abs(dp[2]) > pos_lim))
    if plan_possible:
        inside = (norm <= pos_lim and abs(depth) <= dep_lim and abs(roll) <= roll_lim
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
            step_des = _rotz(0.0, measured_in_base)
        else:
            dyaw_des = -yaw
            j_des = -dp[2]
            step_des = _rotz(dyaw_des, measured_in_base)
            w_base = (requested_in_base[0] - step_des[0],
                      requested_in_base[1] - step_des[1],
                      requested_in_base[2] - step_des[2] - j_des)
            df_des, dl_des = _solve2(1.0, 0.0, 0.0, 1.0, w_base[0], w_base[1])
            if df_des is None or dl_des is None:
                df_des = w_base[0]
                dl_des = w_base[1]
            dyaw = _clip(dyaw_des, -y_cap, y_cap)
            y_clipped = abs(dyaw_des) > y_cap
            if joint4 is None:
                j4_target = None
                j4_delta = None
                j4_unclipped = None
                j = 0.0
            else:
                j4_unclipped = joint4 + j_des
                j4_target = _clip(j4_unclipped, j4_range[0], j4_range[1])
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

        predicted_in_base = (df + step_des[0],
                             dl + step_des[1],
                             step_des[2] + j)
        predicted_world = _apply(world_from_base, predicted_in_base)
        dp_new = (predicted_world[0] - req_p[0],
                  predicted_world[1] - req_p[1],
                  predicted_world[2] - req_p[2])
        pred_norm = math.hypot(math.hypot(dp_new[0], dp_new[1]), dp_new[2])
        pred_depth = approach[0] * dp_new[0] + approach[1] * dp_new[1] + approach[2] * dp_new[2]
        pred_bf = (predicted_in_base[0] - requested_in_base[0],
                   predicted_in_base[1] - requested_in_base[1],
                   predicted_in_base[2] - requested_in_base[2])
        q_step = (math.cos(0.5 * dyaw), 0.0, 0.0, math.sin(0.5 * dyaw))
        q_pred = _mul(q_step, tuple(meas_q))
        pred_vector, pred_total = _log(req_q, q_pred)
        pred_roll, pred_pitch, pred_yaw = pred_vector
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
                    need = j4_unclipped if j4_unclipped is not None else dp_new[2]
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
