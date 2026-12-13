import math

_D = {'position_m': 0.020, 'orientation_rad': 0.20944, 'roll_rad': 0.34907, 'pitch_rad': 0.55851, 'yaw_rad': 0.08727, 'seat_depth_m': 0.020}
_S = 0.020
_O = ('position', 'seat_depth', 'orientation', 'roll', 'pitch', 'yaw')
_K = {'position': 'position_m', 'seat_depth': 'seat_depth_m', 'orientation': 'orientation_rad', 'roll': 'roll_rad', 'pitch': 'pitch_rad', 'yaw': 'yaw_rad'}
_KEYS = ('status', 'nominal_solved', 'joint_target', 'joint_target_source', 'refined_pose', 'refined_target', 'position_residual_m', 'orientation_residual_rad', 'wrist_offset_rad', 'seat_depth_m', 'achievable_position_residual_m', 'achievable_orientation_residual_rad', 'target_shift_m', 'target_shift_rad', 'terms', 'limiting_term', 'limiting_margin', 'action', 'reposition_delta_world_m')
_JK = ('nominal_solved', 'joint_target', 'joint_target_source')


def _f(v):
    try:
        x = float(v)
    except Exception:
        return None
    return x if math.isfinite(x) else None


def _seq(v, n):
    if v is None or isinstance(v, dict):
        return None
    try:
        it = list(v)
    except Exception:
        return None
    if len(it) != n:
        return None
    out = []
    for i in it:
        x = _f(i)
        if x is None:
            return None
        out.append(x)
    return out


def _j20(v):
    if isinstance(v, dict):
        try:
            n = int(v.get('length'))
        except Exception:
            return None
        if n != 20:
            return None
        for k in ('sample', 'values', 'target', 'joint_target'):
            if k in v:
                return _seq(v[k], 20)
        return None
    return _seq(v, 20)


def _lim(ls, n):
    if isinstance(ls, dict):
        x = _f(ls.get(n))
        if x is not None and x > 0.0:
            return x
    return _D[n]


def _pose(v):
    if not isinstance(v, dict):
        return None
    p = _seq(v.get('position_m'), 3)
    q = _seq(v.get('quaternion_wxyz'), 4)
    if p is None or q is None:
        return None
    n = math.sqrt(q[0] * q[0] + q[1] * q[1] + q[2] * q[2] + q[3] * q[3])
    if not n > 1e-12:
        return None
    u = [q[0] / n, q[1] / n, q[2] / n, q[3] / n]
    if u[0] < 0.0:
        u = [-u[0], -u[1], -u[2], -u[3]]
    a = v.get('arm')
    if isinstance(a, bool):
        a = None
    elif a is not None:
        try:
            a = int(a)
        except Exception:
            a = None
    return {'p': p, 'raw': q, 'q': u, 'arm': a}


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _len(a):
    return math.sqrt(_dot(a, a))


def _mul(a, b):
    return [a[0] * b[0] - a[1] * b[1] - a[2] * b[2] - a[3] * b[3],
            a[0] * b[1] + a[1] * b[0] + a[2] * b[3] - a[3] * b[2],
            a[0] * b[2] - a[1] * b[3] + a[2] * b[0] + a[3] * b[1],
            a[0] * b[3] + a[1] * b[2] - a[2] * b[1] + a[3] * b[0]]


def _conj(q):
    return [q[0], -q[1], -q[2], -q[3]]


def _log(q):
    w, x, y, z = q
    if w < 0.0:
        w, x, y, z = -w, -x, -y, -z
    v = math.sqrt(x * x + y * y + z * z)
    if v <= 1e-15:
        return [0.0, 0.0, 0.0]
    a = 2.0 * math.atan2(v, w)
    if a > math.pi:
        a = math.pi
    s = a / v
    return [x * s, y * s, z * s]


def _exp(v):
    n = _len(v)
    if n <= 1e-15:
        return [1.0, 0.0, 0.0, 0.0]
    h = 0.5 * n
    s = math.sin(h) / n
    return [math.cos(h), v[0] * s, v[1] * s, v[2] * s]


def _cols(q):
    w, x, y, z = q
    return ([1.0 - 2.0 * (y * y + z * z), 2.0 * (x * y + w * z), 2.0 * (x * z - w * y)],
            [2.0 * (x * y - w * z), 1.0 - 2.0 * (x * x + z * z), 2.0 * (y * z + w * x)],
            [2.0 * (x * z + w * y), 2.0 * (y * z - w * x), 1.0 - 2.0 * (x * x + y * y)])


def run(inputs):
    data = inputs if isinstance(inputs, dict) else {}
    out = {}
    why = {}
    for k in _KEYS:
        out[k] = None
        why[k] = None
    try:
        req = _j20(data.get('requested_joint_target'))
        held = _j20(data.get('measured_joint_positions'))
    except Exception:
        req = None
        held = None
    jt = None
    if req is not None:
        jt = list(req)
        out['nominal_solved'] = True
        out['joint_target'] = jt
        out['joint_target_source'] = 'requested_ik'
    else:
        why['nominal_solved'] = 'target_unavailable'
        if held is not None:
            jt = list(held)
            out['joint_target'] = jt
            out['joint_target_source'] = 'measured_state'
        else:
            why['joint_target'] = 'target_unavailable'
            why['joint_target_source'] = 'target_unavailable'
    s = _pose(data.get('seat_request'))
    m = _pose(data.get('measured_pose'))
    blk = None
    if s is None or m is None:
        blk = 'pose_unavailable'
    elif s['arm'] is not None and m['arm'] is not None and s['arm'] != m['arm']:
        blk = 'arm_mismatch'
    if blk is not None:
        for k in _KEYS:
            if k not in _JK:
                why[k] = blk
        return dict(out, unavailable_reason=why)
    ls = data.get('limits')
    caps = {}
    for n in _D:
        caps[n] = _lim(ls, n)
    try:
        d = [m['p'][0] - s['p'][0], m['p'][1] - s['p'][1], m['p'][2] - s['p'][2]]
        dist = _len(d)
        r = _log(_mul(_conj(s['q']), m['q']))
        e1, e2, e3 = _cols(s['q'])
        roll = _dot(r, e1)
        pit = _dot(r, e2)
        yaw = _dot(r, e3)
        ori = _len(r)
        dep = _dot(d, e1)
        nom = (dist <= caps['position_m'] and abs(dep) <= caps['seat_depth_m']
               and ori <= caps['orientation_rad'] and abs(roll) <= caps['roll_rad']
               and abs(pit) <= caps['pitch_rad'] and abs(yaw) <= caps['yaw_rad'])
        if nom:
            sp = [0.0, 0.0, 0.0]
            sr = [0.0, 0.0, 0.0]
            tp = [s['p'][0], s['p'][1], s['p'][2]]
            tq = list(s['raw'])
            res = {'position': dist, 'seat_depth': abs(dep), 'orientation': ori,
                   'roll': abs(roll), 'pitch': abs(pit), 'yaw': abs(yaw)}
            st = 'nominal_feasible'
        else:
            if dist > 0.0:
                fr = min(_S, dist) / dist
                sp = [fr * d[0], fr * d[1], fr * d[2]]
            else:
                sp = [0.0, 0.0, 0.0]
            rd = [d[0] - sp[0], d[1] - sp[1], d[2] - sp[2]]
            fr = 1.0
            for c, kk in ((roll, 'roll_rad'), (pit, 'pitch_rad'), (yaw, 'yaw_rad')):
                z = abs(c)
                if z > 0.0:
                    fr = min(fr, caps[kk] / z)
            sr = [fr * r[0], fr * r[1], fr * r[2]]
            tp = [s['p'][0] + sp[0], s['p'][1] + sp[1], s['p'][2] + sp[2]]
            tq = _mul(s['q'], _exp(sr))
            f1, f2, f3 = _cols(tq)
            r2 = _log(_mul(_conj(tq), m['q']))
            res = {'position': _len(rd), 'seat_depth': abs(_dot(rd, f1)),
                   'orientation': _len(r2), 'roll': abs(_dot(r2, f1)),
                   'pitch': abs(_dot(r2, f2)), 'yaw': abs(_dot(r2, f3))}
            ok = True
            for kk in _O:
                if res[kk] > caps[_K[kk]]:
                    ok = False
            st = 'refined_feasible' if ok else 'infeasible_within_cone'
    except Exception:
        for k in _KEYS:
            if k not in _JK:
                why[k] = 'pose_unavailable'
        return dict(out, unavailable_reason=why)
    terms = {}
    for kk in _O:
        cap = caps[_K[kk]]
        terms[kk] = {'margin': cap - res[kk], 'pass': res[kk] <= cap}
    lt = _O[0]
    worst = -1.0
    for kk in _O:
        cap = caps[_K[kk]]
        ratio = res[kk] / cap if cap > 0.0 else 0.0
        if ratio > worst:
            worst = ratio
            lt = kk
    if st == 'nominal_feasible':
        act = 'close_now'
    elif st == 'refined_feasible':
        act = 'close_and_verify'
    elif lt in ('position', 'seat_depth'):
        act = 'reposition'
    else:
        act = 'reaim'
    out['position_residual_m'] = dist
    out['orientation_residual_rad'] = ori
    out['wrist_offset_rad'] = {'roll_rad': roll, 'pitch_rad': pit, 'yaw_rad': yaw}
    out['seat_depth_m'] = dep
    out['achievable_position_residual_m'] = res['position']
    out['achievable_orientation_residual_rad'] = res['orientation']
    out['target_shift_m'] = _len(sp)
    out['target_shift_rad'] = {'roll_rad': sr[0], 'pitch_rad': sr[1], 'yaw_rad': sr[2]}
    out['terms'] = terms
    out['limiting_term'] = lt
    out['limiting_margin'] = caps[_K[lt]] - res[lt]
    out['reposition_delta_world_m'] = [s['p'][0] - m['p'][0], s['p'][1] - m['p'][1], s['p'][2] - m['p'][2]]
    if st == 'infeasible_within_cone':
        out['status'] = st
        out['action'] = act
        why['refined_pose'] = 'no_admissible_pose'
        why['refined_target'] = 'no_admissible_pose'
    elif jt is None:
        why['status'] = 'target_unavailable'
        why['refined_pose'] = 'target_unavailable'
        why['refined_target'] = 'target_unavailable'
        why['action'] = 'target_unavailable'
    else:
        out['status'] = st
        out['action'] = act
        out['refined_pose'] = {'position_m': list(m['p']), 'quaternion_wxyz': list(m['raw']), 'arm': m['arm']}
        out['refined_target'] = {'position_m': [float(x) for x in tp], 'quaternion_wxyz': [float(x) for x in tq], 'arm': s['arm']}
    return dict(out, unavailable_reason=why)
