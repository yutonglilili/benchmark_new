import math

import numpy as np

REQUIRED_CLEARANCE_M = 0.05
DEFAULT_LIMITS = {'position_m': 0.020, 'seat_depth_m': 0.020, 'roll_rad': 0.34907,
                  'pitch_rad': 0.55851, 'yaw_rad': 0.08727,
                  'joint4_range_m': (0.0, 0.46)}
DEFAULT_CAPS = {'forward_m': 0.28, 'lateral_m': 0.24, 'delta_yaw_rad': 0.30}
SIGMA = {'position_m': None, 'orientation_rad': None, 'joint4_m': None,
         'reason': 'measurement_sigma_unavailable'}


def _get(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _num(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        x = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(x):
        return None
    return x


def _vec(value, n):
    if value is None:
        return None
    try:
        arr = np.asarray(value, dtype=np.float64).reshape(-1)
    except (TypeError, ValueError):
        return None
    if arr.size != n or not bool(np.all(np.isfinite(arr))):
        return None
    return arr


def _arm(value):
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, np.integer)):
        return int(value)
    return None


def _unit(value):
    q = _vec(value, 4)
    if q is None:
        return None
    n = float(np.linalg.norm(q))
    if not math.isfinite(n) or n <= 0.0:
        return None
    return q / n


def _qmul(a, b):
    aw = float(a[0])
    ax = float(a[1])
    ay = float(a[2])
    az = float(a[3])
    bw = float(b[0])
    bx = float(b[1])
    by = float(b[2])
    bz = float(b[3])
    return np.array([aw * bw - ax * bx - ay * by - az * bz,
                     aw * bx + ax * bw + ay * bz - az * by,
                     aw * by - ax * bz + ay * bw + az * bx,
                     aw * bz + ax * by - ay * bx + az * bw])


def _rotvec(q_req, q_meas):
    qr = _unit(q_req)
    qm = _unit(q_meas)
    if qr is None or qm is None:
        return None
    rel = _qmul(np.array([qr[0], -qr[1], -qr[2], -qr[3]]), qm)
    n = float(np.linalg.norm(rel))
    if not math.isfinite(n) or n <= 0.0:
        return None
    rel = rel / n
    if rel[0] < 0.0:
        rel = -rel
    v = rel[1:]
    nv = float(np.linalg.norm(v))
    phi = 2.0 * math.atan2(nv, float(rel[0]))
    if nv > 0.0:
        return (phi / nv) * v
    return np.zeros(3)


def _approach_axis(q_req):
    q = _unit(q_req)
    if q is None:
        return None
    w = float(q[0])
    x = float(q[1])
    y = float(q[2])
    z = float(q[3])
    return np.array([1.0 - 2.0 * (y * y + z * z),
                     2.0 * (x * y + z * w),
                     2.0 * (x * z - y * w)])


def _rotz(angle):
    c = math.cos(float(angle))
    s = math.sin(float(angle))
    return np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]])


def _quat_z(angle):
    half = 0.5 * float(angle)
    return np.array([math.cos(half), 0.0, 0.0, math.sin(half)])


def _residual(norm, depth, frame, rv):
    return {'position_norm_m': float(norm),
            'seat_depth_m': float(depth),
            'base_frame_m': {'forward_m': float(frame[0]),
                             'lateral_m': float(frame[1]),
                             'vertical_m': float(frame[2])},
            'orientation_rad': {'roll_rad': float(rv[0]),
                                'pitch_rad': float(rv[1]),
                                'yaw_rad': float(rv[2]),
                                'total_rad': float(np.linalg.norm(rv))}}


def classify_case(case, api):
    inputs = _get(case, 'inputs', {})
    if not isinstance(inputs, dict):
        return {'evaluation_status': 'unscorable', 'reason': 'no decoded public inputs'}
    meas = _get(inputs, 'measured_tcp_pose', None)
    if not isinstance(meas, dict):
        return {'evaluation_status': 'unscorable', 'reason': 'no measured TCP pose field'}
    if _vec(_get(meas, 'position_m', None), 3) is None and _unit(_get(meas, 'quaternion_wxyz', None)) is None:
        return {'evaluation_status': 'unscorable', 'reason': 'measured TCP pose unusable'}
    return {'evaluation_status': 'quality',
            'reason': 'measured TCP pose, requested seat pose, base pose, joint4 and the consumer gates are public inputs; a null input is a declared unavailable reading, so the frozen residual arithmetic gives one independent expected output for every case'}


def expected_output(case, api):
    inputs = _get(case, 'inputs', {})
    if not isinstance(inputs, dict):
        inputs = {}
    meas = _get(inputs, 'measured_tcp_pose', None)
    meas = meas if isinstance(meas, dict) else {}
    req = _get(inputs, 'requested_seat_pose', None)
    req = req if isinstance(req, dict) else None
    base = _get(inputs, 'base', None)
    base = base if isinstance(base, dict) else None
    limits = _get(inputs, 'limits', None)
    limits = limits if isinstance(limits, dict) else {}
    caps = _get(inputs, 'caps', None)
    caps = caps if isinstance(caps, dict) else {}

    clearance = _num(_get(inputs, 'surface_clearance_m', None))
    standoff = _num(_get(inputs, 'min_standoff_m', None))
    joint4 = _num(_get(inputs, 'joint4_m', None))

    lim_pos = _num(_get(limits, 'position_m', None))
    lim_depth = _num(_get(limits, 'seat_depth_m', None))
    lim_roll = _num(_get(limits, 'roll_rad', None))
    lim_pitch = _num(_get(limits, 'pitch_rad', None))
    lim_yaw = _num(_get(limits, 'yaw_rad', None))
    jrange = _vec(_get(limits, 'joint4_range_m', None), 2)
    cap_fwd = _num(_get(caps, 'forward_m', None))
    cap_lat = _num(_get(caps, 'lateral_m', None))
    cap_yaw = _num(_get(caps, 'delta_yaw_rad', None))
    if lim_pos is None:
        lim_pos = DEFAULT_LIMITS['position_m']
    if lim_depth is None:
        lim_depth = DEFAULT_LIMITS['seat_depth_m']
    if lim_roll is None:
        lim_roll = DEFAULT_LIMITS['roll_rad']
    if lim_pitch is None:
        lim_pitch = DEFAULT_LIMITS['pitch_rad']
    if lim_yaw is None:
        lim_yaw = DEFAULT_LIMITS['yaw_rad']
    if jrange is None:
        jrange = np.array(DEFAULT_LIMITS['joint4_range_m'], dtype=np.float64)
    if cap_fwd is None:
        cap_fwd = DEFAULT_CAPS['forward_m']
    if cap_lat is None:
        cap_lat = DEFAULT_CAPS['lateral_m']
    if cap_yaw is None:
        cap_yaw = DEFAULT_CAPS['delta_yaw_rad']

    arm_req = _arm(_get(req, 'arm', None)) if req is not None else None
    arm_meas = _arm(_get(meas, 'arm', None))
    arm_mismatch = (arm_req is not None and arm_meas is not None and arm_req != arm_meas)

    p_meas = q_meas = p_req = q_req = None
    if not arm_mismatch:
        p_meas = _vec(_get(meas, 'position_m', None), 3)
        q_meas = _unit(_get(meas, 'quaternion_wxyz', None))
        if req is not None:
            p_req = _vec(_get(req, 'position_m', None), 3)
            q_req = _unit(_get(req, 'quaternion_wxyz', None))

    p_base = None
    yaw = None
    if base is not None:
        bx_m = _num(_get(base, 'x_m', None))
        by_m = _num(_get(base, 'y_m', None))
        bz_m = _num(_get(base, 'z_m', None))
        yaw_m = _num(_get(base, 'yaw_rad', None))
        if None not in (bx_m, by_m, bz_m, yaw_m):
            p_base = np.array([bx_m, by_m, bz_m])
            yaw = yaw_m
    base_ok = p_base is not None

    dp = None
    if p_meas is not None and p_req is not None:
        dp = p_meas - p_req
    pos_norm = float(np.linalg.norm(dp)) if dp is not None else None
    a_axis = _approach_axis(q_req)
    seat_depth = float(a_axis @ dp) if (dp is not None and a_axis is not None) else None
    rv = _rotvec(q_req, q_meas) if (q_req is not None and q_meas is not None) else None
    frame = None
    if dp is not None and base_ok:
        bx = np.array([math.cos(yaw), math.sin(yaw), 0.0])
        by = np.array([-math.sin(yaw), math.cos(yaw), 0.0])
        frame = np.array([float(bx @ dp), float(by @ dp), float(dp[2])])

    if arm_mismatch:
        pos_reason = 'arm_mismatch'
        depth_reason = 'arm_mismatch'
        ori_reason = 'arm_mismatch'
        frame_reason = 'arm_mismatch'
        plan_reason = 'arm_mismatch'
    else:
        pos_reason = ('requested_seat_pose_unavailable' if p_req is None
                      else 'measured_tcp_position_unavailable' if p_meas is None else None)
        depth_reason = ('requested_seat_pose_unavailable' if (p_req is None or q_req is None)
                        else 'measured_tcp_position_unavailable' if p_meas is None else None)
        ori_reason = ('requested_seat_pose_unavailable' if q_req is None
                      else 'measured_tcp_orientation_unavailable' if q_meas is None else None)
        frame_reason = ('requested_seat_pose_unavailable' if p_req is None
                        else 'measured_tcp_position_unavailable' if p_meas is None
                        else 'base_pose_unavailable' if not base_ok else None)
        plan_reason = ('requested_seat_pose_unavailable' if (p_req is None or q_req is None)
                       else 'measured_tcp_position_unavailable' if p_meas is None
                       else 'base_pose_unavailable' if not base_ok else None)

    measured_ok = (pos_norm is not None and seat_depth is not None
                   and rv is not None and frame is not None)
    plan_blocked = not measured_ok
    if not plan_blocked and joint4 is None and abs(float(dp[2])) > lim_pos:
        plan_blocked = True

    verdict = 'undetermined'
    actuator = 'none'
    step = {'forward_m': None, 'lateral_m': None, 'delta_yaw_rad': None}
    joint4_target = None
    joint4_delta = None
    pred = None
    pred_clearance = None
    pred_inside = None
    binding = None

    if not plan_blocked:
        bx = np.array([math.cos(yaw), math.sin(yaw), 0.0])
        by = np.array([-math.sin(yaw), math.cos(yaw), 0.0])
        dpx = float(dp[0])
        dpy = float(dp[1])
        dpz = float(dp[2])
        rvy = float(rv[2])
        dyaw_des = -rvy
        j_des = -dpz
        offset = p_meas - p_base
        u_des = _rotz(dyaw_des) @ offset
        w = p_req - p_base - u_des - np.array([0.0, 0.0, j_des])
        df_des = float(bx @ w)
        dl_des = float(by @ w)
        dyaw = float(np.clip(dyaw_des, -cap_yaw, cap_yaw))
        if joint4 is None:
            target_unclipped = None
            joint4_target = None
            j = 0.0
        else:
            target_unclipped = joint4 + j_des
            joint4_target = float(np.clip(target_unclipped, float(jrange[0]), float(jrange[1])))
            j = joint4_target - joint4
        if clearance is None:
            forward_max = cap_fwd
            clearance_bound = False
        else:
            floor = standoff if standoff is not None else REQUIRED_CLEARANCE_M
            forward_max = max(0.0, min(cap_fwd, clearance - floor))
            clearance_bound = bool(df_des > forward_max and forward_max < cap_fwd)
        df = float(np.clip(df_des, -cap_fwd, forward_max))
        dl = float(np.clip(dl_des, -cap_lat, cap_lat))

        inside_measured = (pos_norm <= lim_pos and abs(seat_depth) <= lim_depth
                           and abs(float(rv[0])) <= lim_roll
                           and abs(float(rv[1])) <= lim_pitch
                           and abs(rvy) <= lim_yaw)

        def predict(fwd, lat, dyaw_cmd, lift, uvec):
            p_new = p_base + fwd * bx + lat * by + uvec + np.array([0.0, 0.0, lift])
            dp_new = p_new - p_req
            rv_new = _rotvec(q_req, _qmul(_quat_z(dyaw_cmd), q_meas))
            frame_new = np.array([float(bx @ dp_new), float(by @ dp_new), float(dp_new[2])])
            resid = _residual(np.linalg.norm(dp_new), float(a_axis @ dp_new), frame_new, rv_new)
            inside = (resid['position_norm_m'] <= lim_pos
                      and abs(resid['seat_depth_m']) <= lim_depth
                      and abs(resid['orientation_rad']['roll_rad']) <= lim_roll
                      and abs(resid['orientation_rad']['pitch_rad']) <= lim_pitch
                      and abs(resid['orientation_rad']['yaw_rad']) <= lim_yaw)
            return resid, inside, dp_new, rv_new

        if inside_measured:
            dyaw = 0.0
            df = 0.0
            dl = 0.0
            j = 0.0
            if joint4 is not None:
                joint4_target = joint4
            pred, pred_inside, _dp_new, _rv_new = predict(0.0, 0.0, 0.0, 0.0, offset)
            verdict = 'already_inside'
            step = {'forward_m': 0.0, 'lateral_m': 0.0, 'delta_yaw_rad': 0.0}
            joint4_delta = 0.0 if joint4 is not None else None
            pred_clearance = clearance if clearance is not None else None
            binding = None
            actuator = 'none'
        else:
            u_cmd = _rotz(dyaw) @ offset
            pred, pred_inside, dp_new, rv_new = predict(df, dl, dyaw, j, u_cmd)
            step = {'forward_m': df, 'lateral_m': dl, 'delta_yaw_rad': dyaw}
            joint4_delta = j if joint4 is not None else None
            pred_clearance = float(clearance - df) if clearance is not None else None
            base_moved = abs(df) + abs(dl) + abs(dyaw) > 1e-12
            lifted = joint4_target is not None and abs(j) > 1e-12
            if base_moved and lifted:
                actuator = 'base_and_joint4'
            elif base_moved:
                actuator = 'base_step'
            elif lifted:
                actuator = 'joint4'
            else:
                actuator = 'none'
            if pred_inside:
                verdict = 'corrective_step'
                binding = None
            else:
                verdict = 'infeasible'
                gates = [('position_norm', pred['position_norm_m'], lim_pos),
                         ('seat_depth', abs(pred['seat_depth_m']), lim_depth),
                         ('roll', abs(float(rv_new[0])), lim_roll),
                         ('pitch', abs(float(rv_new[1])), lim_pitch),
                         ('yaw', abs(float(rv_new[2])), lim_yaw)]
                best = None
                best_ratio = -1.0
                for name, value, limit in gates:
                    if value > limit:
                        ratio = value / limit if limit > 0.0 else float('inf')
                        if ratio > best_ratio:
                            best_ratio = ratio
                            best = name
                if best == 'roll':
                    binding = {'kind': 'orientation_not_closable', 'axis': 'roll',
                               'required': float(rv_new[0]), 'allowed': float(lim_roll),
                               'unit': 'rad'}
                elif best == 'pitch':
                    binding = {'kind': 'orientation_not_closable', 'axis': 'pitch',
                               'required': float(rv_new[1]), 'allowed': float(lim_pitch),
                               'unit': 'rad'}
                elif best == 'yaw':
                    kind = 'per_call_step_bound' if dyaw != dyaw_des else 'orientation_not_closable'
                    binding = {'kind': kind, 'axis': 'yaw',
                               'required': float(dyaw_des), 'allowed': float(dyaw),
                               'unit': 'rad'}
                else:
                    comps = [('forward', float(pred['base_frame_m']['forward_m'])),
                             ('lateral', float(pred['base_frame_m']['lateral_m'])),
                             ('vertical', float(pred['base_frame_m']['vertical_m']))]
                    axis = 'forward'
                    best_abs = -1.0
                    for name, value in comps:
                        if abs(value) > best_abs:
                            best_abs = abs(value)
                            axis = name
                    if axis == 'forward':
                        if clearance_bound:
                            kind = 'minimum_standoff' if standoff is not None else 'measured_clearance'
                        else:
                            kind = 'per_call_step_bound'
                        binding = {'kind': kind, 'axis': 'forward',
                                   'required': float(df_des), 'allowed': float(df),
                                   'unit': 'm'}
                    elif axis == 'lateral':
                        binding = {'kind': 'per_call_step_bound', 'axis': 'lateral',
                                   'required': float(dl_des), 'allowed': float(dl),
                                   'unit': 'm'}
                    else:
                        req_v = (float(target_unclipped) if target_unclipped is not None
                                 else float(pred['base_frame_m']['vertical_m']))
                        all_v = float(joint4_target) if joint4_target is not None else 0.0
                        binding = {'kind': 'joint4_range', 'axis': 'vertical',
                                   'required': req_v, 'allowed': all_v, 'unit': 'm'}

    joint4_reason = 'joint_state_unavailable' if joint4 is None else None
    if clearance is None:
        clearance_reason = 'measured_clearance_unavailable'
    elif pred is not None:
        clearance_reason = None
    else:
        clearance_reason = 'plan_unavailable'

    return {
        'verdict': verdict,
        'actuator': actuator,
        'measured_residual': {
            'position_world_m': {
                'x_m': float(dp[0]) if dp is not None else None,
                'y_m': float(dp[1]) if dp is not None else None,
                'z_m': float(dp[2]) if dp is not None else None,
            },
            'position_norm_m': pos_norm,
            'seat_depth_m': seat_depth,
            'base_frame_m': {
                'forward_m': float(frame[0]) if frame is not None else None,
                'lateral_m': float(frame[1]) if frame is not None else None,
                'vertical_m': float(frame[2]) if frame is not None else None,
            },
            'orientation_rad': {
                'roll_rad': float(rv[0]) if rv is not None else None,
                'pitch_rad': float(rv[1]) if rv is not None else None,
                'yaw_rad': float(rv[2]) if rv is not None else None,
                'total_rad': float(np.linalg.norm(rv)) if rv is not None else None,
            },
        },
        'base_step': step,
        'joint4_target_m': joint4_target if not plan_blocked else None,
        'joint4_delta_m': joint4_delta,
        'predicted_residual': pred,
        'predicted_clearance_m': pred_clearance,
        'predicted_inside': pred_inside,
        'binding_constraint': binding,
        'residual_sigma': dict(SIGMA),
        'unavailable_reason': {
            'position_norm_m': pos_reason,
            'seat_depth_m': depth_reason,
            'orientation_rad': ori_reason,
            'base_frame_m': frame_reason,
            'base_step': plan_reason if plan_blocked else None,
            'joint4_target_m': joint4_reason,
            'predicted_residual': plan_reason if plan_blocked else None,
            'predicted_clearance_m': clearance_reason,
        },
        'motion_commanded': False,
    }


# Host-generated deterministic comparison; scientific settings in critic.json.
from types import SimpleNamespace as _HostCase
from critic_math import compare_expected as _host_compare
from validation import validate_output as _host_validate_output
_HOST_OUTPUT_SCHEMA = {'normal': {'type': 'object', 'additionalProperties': False, 'required': ['verdict', 'actuator', 'measured_residual', 'base_step', 'joint4_target_m', 'joint4_delta_m', 'predicted_residual', 'predicted_clearance_m', 'predicted_inside', 'binding_constraint', 'residual_sigma', 'unavailable_reason', 'motion_commanded'], 'properties': {'verdict': {'enum': ['already_inside', 'corrective_step', 'infeasible', 'undetermined']}, 'actuator': {'enum': ['none', 'base_step', 'joint4', 'base_and_joint4']}, 'measured_residual': {'type': 'object', 'additionalProperties': False, 'required': ['position_world_m', 'position_norm_m', 'seat_depth_m', 'base_frame_m', 'orientation_rad'], 'properties': {'position_world_m': {'type': 'object', 'additionalProperties': False, 'required': ['x_m', 'y_m', 'z_m'], 'properties': {'x_m': {'type': ['number', 'null']}, 'y_m': {'type': ['number', 'null']}, 'z_m': {'type': ['number', 'null']}}}, 'position_norm_m': {'type': ['number', 'null']}, 'seat_depth_m': {'type': ['number', 'null']}, 'base_frame_m': {'type': 'object', 'additionalProperties': False, 'required': ['forward_m', 'lateral_m', 'vertical_m'], 'properties': {'forward_m': {'type': ['number', 'null']}, 'lateral_m': {'type': ['number', 'null']}, 'vertical_m': {'type': ['number', 'null']}}}, 'orientation_rad': {'type': 'object', 'additionalProperties': False, 'required': ['roll_rad', 'pitch_rad', 'yaw_rad', 'total_rad'], 'properties': {'roll_rad': {'type': ['number', 'null']}, 'pitch_rad': {'type': ['number', 'null']}, 'yaw_rad': {'type': ['number', 'null']}, 'total_rad': {'type': ['number', 'null']}}}}}, 'base_step': {'type': 'object', 'additionalProperties': False, 'required': ['forward_m', 'lateral_m', 'delta_yaw_rad'], 'properties': {'forward_m': {'type': ['number', 'null']}, 'lateral_m': {'type': ['number', 'null']}, 'delta_yaw_rad': {'type': ['number', 'null']}}}, 'joint4_target_m': {'type': ['number', 'null']}, 'joint4_delta_m': {'type': ['number', 'null']}, 'predicted_residual': {'oneOf': [{'type': 'null'}, {'type': 'object', 'additionalProperties': False, 'required': ['position_norm_m', 'seat_depth_m', 'base_frame_m', 'orientation_rad'], 'properties': {'position_norm_m': {'type': 'number'}, 'seat_depth_m': {'type': 'number'}, 'base_frame_m': {'type': 'object', 'additionalProperties': False, 'required': ['forward_m', 'lateral_m', 'vertical_m'], 'properties': {'forward_m': {'type': 'number'}, 'lateral_m': {'type': 'number'}, 'vertical_m': {'type': 'number'}}}, 'orientation_rad': {'type': 'object', 'additionalProperties': False, 'required': ['roll_rad', 'pitch_rad', 'yaw_rad', 'total_rad'], 'properties': {'roll_rad': {'type': 'number'}, 'pitch_rad': {'type': 'number'}, 'yaw_rad': {'type': 'number'}, 'total_rad': {'type': 'number'}}}}}]}, 'predicted_clearance_m': {'type': ['number', 'null']}, 'predicted_inside': {'type': ['boolean', 'null']}, 'binding_constraint': {'oneOf': [{'type': 'null'}, {'type': 'object', 'additionalProperties': False, 'required': ['kind', 'axis', 'required', 'allowed', 'unit'], 'properties': {'kind': {'enum': ['per_call_step_bound', 'minimum_standoff', 'measured_clearance', 'joint4_range', 'orientation_not_closable']}, 'axis': {'enum': ['forward', 'lateral', 'yaw', 'vertical', 'roll', 'pitch']}, 'required': {'type': 'number'}, 'allowed': {'type': 'number'}, 'unit': {'enum': ['m', 'rad']}}}]}, 'residual_sigma': {'type': 'object', 'additionalProperties': False, 'required': ['position_m', 'orientation_rad', 'joint4_m', 'reason'], 'properties': {'position_m': {'type': 'null'}, 'orientation_rad': {'type': 'null'}, 'joint4_m': {'type': 'null'}, 'reason': {'enum': ['measurement_sigma_unavailable']}}}, 'unavailable_reason': {'type': 'object', 'additionalProperties': False, 'required': ['position_norm_m', 'seat_depth_m', 'orientation_rad', 'base_frame_m', 'base_step', 'joint4_target_m', 'predicted_residual', 'predicted_clearance_m'], 'properties': {'position_norm_m': {'enum': [None, 'arm_mismatch', 'requested_seat_pose_unavailable', 'measured_tcp_position_unavailable']}, 'seat_depth_m': {'enum': [None, 'arm_mismatch', 'requested_seat_pose_unavailable', 'measured_tcp_position_unavailable']}, 'orientation_rad': {'enum': [None, 'arm_mismatch', 'requested_seat_pose_unavailable', 'measured_tcp_orientation_unavailable']}, 'base_frame_m': {'enum': [None, 'arm_mismatch', 'requested_seat_pose_unavailable', 'measured_tcp_position_unavailable', 'base_pose_unavailable']}, 'base_step': {'enum': [None, 'arm_mismatch', 'requested_seat_pose_unavailable', 'measured_tcp_position_unavailable', 'base_pose_unavailable']}, 'joint4_target_m': {'enum': [None, 'joint_state_unavailable']}, 'predicted_residual': {'enum': [None, 'arm_mismatch', 'requested_seat_pose_unavailable', 'measured_tcp_position_unavailable', 'base_pose_unavailable']}, 'predicted_clearance_m': {'enum': [None, 'measured_clearance_unavailable', 'plan_unavailable']}}}, 'motion_commanded': {'type': 'boolean'}}}, 'rejection': None}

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
