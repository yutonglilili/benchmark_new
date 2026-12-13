import math
import numpy as np
from scipy.spatial.transform import Rotation as Rot

_DEF = {'position_m': 0.020, 'orientation_rad': 0.20944, 'roll_rad': 0.34907, 'pitch_rad': 0.55851, 'yaw_rad': 0.08727, 'seat_depth_m': 0.020}
_SLACK = 0.020
_ORD = ('position', 'seat_depth', 'orientation', 'roll', 'pitch', 'yaw')
_LK = ('position_m', 'seat_depth_m', 'orientation_rad', 'roll_rad', 'pitch_rad', 'yaw_rad')
_PK = ('status', 'refined_pose', 'refined_target', 'position_residual_m', 'orientation_residual_rad', 'wrist_offset_rad', 'seat_depth_m', 'achievable_position_residual_m', 'achievable_orientation_residual_rad', 'target_shift_m', 'target_shift_rad', 'terms', 'limiting_term', 'limiting_margin', 'action', 'reposition_delta_world_m')
_JK = ('nominal_solved', 'joint_target', 'joint_target_source')
_ALL = _PK + _JK


def _f(v):
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) else None


def _seq(v, n):
    if v is None:
        return None
    if isinstance(v, dict):
        v = v.get('sample')
        if not isinstance(v, (list, tuple)):
            return None
    try:
        items = list(v)
    except TypeError:
        return None
    if len(items) != n:
        return None
    out = []
    for item in items:
        x = _f(item)
        if x is None:
            return None
        out.append(x)
    return out


def _pose(p):
    if not isinstance(p, dict):
        return None
    pos = _seq(p.get('position_m'), 3)
    qr = _seq(p.get('quaternion_wxyz'), 4)
    if pos is None or qr is None:
        return None
    n = math.sqrt(qr[0] * qr[0] + qr[1] * qr[1] + qr[2] * qr[2] + qr[3] * qr[3])
    if not n > 0.0:
        return None
    q = [qr[0] / n, qr[1] / n, qr[2] / n, qr[3] / n]
    if q[0] < 0.0:
        q = [-q[0], -q[1], -q[2], -q[3]]
    arm = p.get('arm')
    try:
        arm = None if arm is None else int(arm)
    except (TypeError, ValueError):
        arm = None
    return [pos, q, arm, qr]


def _lim(limits, name):
    if isinstance(limits, dict):
        x = _f(limits.get(name))
        if x is not None and x > 0.0:
            return x
    return _DEF[name]


def _rot(q):
    return Rot.from_quat(np.array([q[1], q[2], q[3], q[0]], dtype=float))


def _wxyz(r):
    x, y, z, w = [float(c) for c in r.as_quat()]
    return [w, x, y, z]


def _fallback():
    out = {}
    why = {}
    for k in _ALL:
        out[k] = None
        why[k] = 'pose_unavailable' if k in _PK else 'target_unavailable'
    out['unavailable_reason'] = why
    return out


def _decide(req, meas, limits, out, why):
    p_req, q_req, arm_req, pq = req
    p_meas, q_meas, arm_meas, mq = meas
    d = np.array(p_meas, dtype=float) - np.array(p_req, dtype=float)
    D = float(np.linalg.norm(d))
    rq = _rot(q_req)
    M = rq.as_matrix()
    rv = np.asarray((rq.inv() * _rot(q_meas)).as_rotvec(), dtype=float)
    ori = float(np.linalg.norm(rv))
    off = [float(M[:, 0] @ rv), float(M[:, 1] @ rv), float(M[:, 2] @ rv)]
    depth = float(d @ M[:, 0])
    lim = [_lim(limits, k) for k in _LK]
    res = [D, abs(depth), ori, abs(off[0]), abs(off[1]), abs(off[2])]
    if all(res[i] <= lim[i] for i in range(6)):
        status = 'nominal_feasible'
        shift_m = 0.0
        shift_r = [0.0, 0.0, 0.0]
        p_t = list(p_req)
        qt = list(pq)
    else:
        lam = 1.0
        for i in range(3):
            c = abs(off[i])
            if c > 0.0 and lim[3 + i] / c < lam:
                lam = lim[3 + i] / c
        dt = lam * rv
        shift_r = [float(dt[0]), float(dt[1]), float(dt[2])]
        qt_r = rq * Rot.from_rotvec(dt)
        qt = _wxyz(qt_r)
        F = qt_r.as_matrix()
        r2 = (1.0 - lam) * rv
        if D > 0.0:
            shift_m = min(_SLACK, D)
            dp = d - (shift_m / D) * d
            p_t = [p_req[i] + shift_m * d[i] / D for i in range(3)]
        else:
            shift_m = 0.0
            dp = np.zeros(3)
            p_t = list(p_req)
        res = [float(np.linalg.norm(dp)), abs(float(dp @ F[:, 0])), float(np.linalg.norm(r2)),
               abs(float(r2 @ F[:, 0])), abs(float(r2 @ F[:, 1])), abs(float(r2 @ F[:, 2]))]
        if all(res[i] <= lim[i] for i in range(6)):
            status = 'refined_feasible'
        else:
            status = 'infeasible_within_cone'
    best = 0
    for i in range(1, 6):
        if res[i] / lim[i] > res[best] / lim[best]:
            best = i
    terms = {}
    for i in range(6):
        terms[_ORD[i]] = {'margin': lim[i] - res[i], 'pass': bool(res[i] <= lim[i])}
    if status == 'nominal_feasible':
        act = 'close_now'
    elif status == 'refined_feasible':
        act = 'close_and_verify'
    elif _ORD[best] in ('position', 'seat_depth'):
        act = 'reposition'
    else:
        act = 'reaim'
    out['status'] = status
    out['position_residual_m'] = D
    out['orientation_residual_rad'] = ori
    out['wrist_offset_rad'] = {'roll_rad': off[0], 'pitch_rad': off[1], 'yaw_rad': off[2]}
    out['seat_depth_m'] = depth
    out['achievable_position_residual_m'] = res[0]
    out['achievable_orientation_residual_rad'] = res[2]
    out['target_shift_m'] = shift_m
    out['target_shift_rad'] = {'roll_rad': shift_r[0], 'pitch_rad': shift_r[1], 'yaw_rad': shift_r[2]}
    out['terms'] = terms
    out['limiting_term'] = _ORD[best]
    out['limiting_margin'] = lim[best] - res[best]
    out['action'] = act
    out['reposition_delta_world_m'] = [p_req[i] - p_meas[i] for i in range(3)]
    if status == 'infeasible_within_cone':
        why['refined_pose'] = 'no_admissible_pose'
        why['refined_target'] = 'no_admissible_pose'
        return
    out['refined_pose'] = {'position_m': list(p_meas), 'quaternion_wxyz': list(mq), 'arm': arm_meas}
    out['refined_target'] = {'position_m': list(p_t), 'quaternion_wxyz': list(qt), 'arm': arm_req}
    if out['joint_target'] is None:
        for k in ('status', 'refined_pose', 'refined_target', 'action'):
            out[k] = None
            why[k] = 'target_unavailable'


def _solve(inp):
    out = {}
    why = {}
    for k in _ALL:
        out[k] = None
        why[k] = None
    req = _pose(inp.get('seat_request'))
    meas = _pose(inp.get('measured_pose'))
    jt = _seq(inp.get('requested_joint_target'), 20)
    mj = _seq(inp.get('measured_joint_positions'), 20)
    if jt is not None:
        out['nominal_solved'] = True
        out['joint_target'] = list(jt)
        out['joint_target_source'] = 'requested_ik'
    else:
        why['nominal_solved'] = 'target_unavailable'
        if mj is not None:
            out['joint_target'] = list(mj)
            out['joint_target_source'] = 'measured_state'
        else:
            why['joint_target'] = 'target_unavailable'
            why['joint_target_source'] = 'target_unavailable'
    reason = None
    if req is None or meas is None:
        reason = 'pose_unavailable'
    elif req[2] is not None and meas[2] is not None and req[2] != meas[2]:
        reason = 'arm_mismatch'
    if reason is None:
        _decide(req, meas, inp.get('limits'), out, why)
    else:
        for k in _PK:
            out[k] = None
            why[k] = reason
    out['unavailable_reason'] = why
    return out


def run(inputs):
    try:
        if not isinstance(inputs, dict):
            inputs = {}
        return _solve(inputs)
    except Exception:
        return _fallback()
