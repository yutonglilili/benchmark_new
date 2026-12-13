import math

KEYS = ['commanded_displacement_m', 'achieved_displacement_m', 'displacement_ratio',
        'joint_rotation_deg', 'hinge_radius_m', 'end_pose_residual_m']
UNCS = {'commanded_displacement_m': 'commanded_displacement_uncertainty_m',
        'achieved_displacement_m': 'achieved_displacement_uncertainty_m',
        'displacement_ratio': 'displacement_ratio_uncertainty',
        'joint_rotation_deg': 'joint_rotation_uncertainty_deg',
        'end_pose_residual_m': 'end_pose_residual_uncertainty_m'}


def _map(v):
    if v is None:
        return None
    if hasattr(v, 'get') and hasattr(v, 'keys'):
        return v
    return None


def _par(p, name, default=None):
    try:
        return p[name]
    except Exception:
        return getattr(p, name, default)


def _attr(obj, name):
    v = getattr(obj, name, None)
    if v is None:
        try:
            v = obj[name]
        except Exception:
            v = None
    return v


def _inputs(obj):
    v = _map(_attr(obj, 'inputs'))
    if v is not None:
        return v
    m = _map(obj)
    if m is not None and m.get('aperture_start_rad') is not None:
        return m
    return {}


def _output(obj):
    v = _map(_attr(obj, 'output'))
    if v is not None:
        return v
    m = _map(obj)
    if m is not None and m.get('engagement') is not None:
        return m
    return {}


def _num(v):
    if v is None or isinstance(v, bool):
        return None
    try:
        f = float(v)
    except Exception:
        return None
    if f != f or f in (float('inf'), float('-inf')):
        return None
    return f


def _vec(v, n):
    if v is None or isinstance(v, (str, bytes)):
        return None
    try:
        if len(v) != n:
            return None
        items = [v[i] for i in range(n)]
    except Exception:
        return None
    out = [_num(x) for x in items]
    for x in out:
        if x is None:
            return None
    return out


def _dist(a, b):
    if a is None or b is None:
        return None
    return math.sqrt(sum((x - y) * (x - y) for x, y in zip(a, b)))


def _state(v, closed, opened):
    if v <= closed:
        return 'shut'
    if v >= opened:
        return 'parked'
    return 'loaded'


def _poses(inp):
    out = []
    for k in ('tcp_reference', 'tcp_end'):
        po = _map(inp.get(k))
        if po is not None:
            pos = _vec(po.get('position_world'), 3)
            if pos is not None:
                out.append({'gap': _num(po.get('gap_public_calls')), 'p': pos})
    return out


def _parts(inp):
    out = []
    for k in ('part_start', 'part_end'):
        po = _map(inp.get(k))
        if po is not None:
            q = _vec(po.get('quaternion_wxyz'), 4)
            if q is not None:
                out.append({'gap': _num(po.get('gap_public_calls')), 'q': q})
    return out


def _ordered(objs):
    if len(objs) != 2:
        return None
    g0, g1 = objs[0]['gap'], objs[1]['gap']
    if g0 is None or g1 is None or g0 == g1:
        return None
    return (objs[0], objs[1]) if g0 > g1 else (objs[1], objs[0])


def _qmul(a, b):
    w1, x1, y1, z1 = a
    w2, x2, y2, z2 = b
    return (w1 * w2 - x1 * x2 - y1 * y2 - z1 * z2,
            w1 * x2 + x1 * w2 + y1 * z2 - z1 * y2,
            w1 * y2 - x1 * z2 + y1 * w2 + z1 * x2,
            w1 * z2 + x1 * y2 - y1 * x2 + z1 * w2)


def _yaw_deg(q_from, q_to):
    w0, x0, y0, z0 = q_from
    r = _qmul(q_to, (w0, -x0, -y0, -z0))
    w, x, y, z = r
    return math.degrees(math.atan2(2.0 * (w * z + x * y), 1.0 - 2.0 * (y * y + z * z)))


def expected_facts(inp, p):
    closed = _par(p, 'closed_limit_rad', 0.0015)
    opened = _par(p, 'open_limit_rad', 0.0435)
    lo = _par(p, 'sane_min_rad', -1e-06)
    hi = _par(p, 'sane_max_rad', 0.05)
    f = {'engagement': None, 'reason': None}
    a_s = _vec(inp.get('aperture_start_rad'), 2)
    a_e = _vec(inp.get('aperture_end_rad'), 2)
    gap = _num(inp.get('aperture_start_gap'))
    cmd = _map(inp.get('motion_command'))
    cg = _num(cmd.get('gap_public_calls')) if cmd is not None else None
    tgt = _vec(cmd.get('target_position_world'), 3) if cmd is not None else None

    if a_s is not None and a_e is not None:
        bad = any(v < lo or v > hi for v in a_s + a_e)
        if gap is not None and gap <= 0:
            bad = True
        if bad:
            f['engagement'] = 'insufficient_evidence'
            f['reason'] = 'contradictory_evidence'
        else:
            if cg is None:
                inwin = False
            elif gap is None:
                inwin = (cg == 0)
            else:
                inwin = 0 <= cg <= gap
            if not inwin:
                f['engagement'] = 'insufficient_evidence'
                f['reason'] = 'no_motion_commanded'
            else:
                s = [_state(v, closed, opened) for v in a_s]
                e = [_state(v, closed, opened) for v in a_e]
                if e[0] == 'loaded' and e[1] == 'loaded':
                    f['engagement'] = 'engaged_on_part'
                elif any(s[i] == 'loaded' and e[i] != 'loaded' for i in (0, 1)):
                    f['engagement'] = 'slipping'
                elif e.count('loaded') == 1:
                    f['engagement'] = 'one_pad_only'
                elif 'shut' in e:
                    f['engagement'] = 'empty_closed'
                else:
                    f['engagement'] = 'insufficient_evidence'
                    f['reason'] = 'no_closure_under_command'

    ps = _poses(inp)
    if cmd is None or cg is None or tgt is None:
        f['cmd'], f['cmd_reason'] = None, 'no_commanded_motion'
    elif not ps:
        f['cmd'], f['cmd_reason'] = None, 'no_tcp_pose'
    else:
        cand = [x for x in ps if x['gap'] is not None and x['gap'] >= cg]
        if not cand:
            f['cmd'], f['cmd_reason'] = None, 'reference_after_command'
        else:
            best = min(cand, key=lambda x: x['gap'])
            f['cmd'] = _dist(best['p'], tgt)
            f['cmd_reason'] = None

    if not ps:
        f['ach'], f['ach_reason'] = None, 'no_tcp_pose'
    elif len(ps) == 1:
        f['ach'], f['ach_reason'] = None, 'single_tcp_sample'
    else:
        od = _ordered(ps)
        if od is None:
            f['ach'], f['ach_reason'] = None, 'same_capture_no_order'
        else:
            f['ach'] = _dist(od[1]['p'], od[0]['p'])
            f['ach_reason'] = None

    if f['cmd'] is not None and f['ach'] is not None:
        if f['cmd'] > 1e-09:
            f['ratio'] = f['ach'] / f['cmd']
            f['ratio_reason'] = None
        else:
            f['ratio'], f['ratio_reason'] = None, ['zero_commanded_displacement']
    else:
        rs = []
        if f['cmd'] is None:
            rs.append(f['cmd_reason'] or 'no_commanded_motion')
        if f['ach'] is None:
            rs.append(f['ach_reason'] or 'no_tcp_pose')
        f['ratio'] = None
        f['ratio_reason'] = sorted(set(rs)) or ['no_commanded_motion']

    if cmd is None or cg is None or tgt is None:
        f['res'], f['res_reason'] = None, 'no_commanded_motion'
    elif not ps:
        f['res'], f['res_reason'] = None, 'no_tcp_pose'
    else:
        cand = [x for x in ps if x['gap'] is not None and x['gap'] < cg]
        if not cand:
            f['res'], f['res_reason'] = None, 'no_post_command_pose'
        else:
            best = min(cand, key=lambda x: x['gap'])
            f['res'] = _dist(best['p'], tgt)
            f['res_reason'] = None

    od = _ordered(_parts(inp))
    if od is None:
        f['rot'], f['rot_reason'] = None, 'no_ordered_part_pair'
    else:
        f['rot'] = _yaw_deg(od[0]['q'], od[1]['q'])
        f['rot_reason'] = None
    return f


def _err(out, name, val, reasons, un):
    got = _num(out.get(name))
    claimed = un.get(name) if un is not None else None
    if val is None:
        if got is not None or claimed is None:
            return 1.0
        ok = claimed in reasons if isinstance(reasons, (list, tuple, set)) else claimed == reasons
        return 0.0 if ok else 1.0
    if got is None:
        return 1.0
    return abs(got - val)


def _q(err, tol):
    if err is None:
        return 0.0
    if not tol or tol <= 0:
        return 1.0 if err <= 0.0 else 0.0
    return max(0.0, 1.0 - err / tol)


def measure(inp, out, p):
    inp = _map(inp) or {}
    out = _map(out) or {}
    f = expected_facts(inp, p)
    un = _map(out.get('unavailable'))
    m = {}
    q = []

    if f['engagement'] is not None:
        eg = 1.0 if out.get('engagement') == f['engagement'] else 0.0
        rg = 1.0 if out.get('not_decided_reason') == f['reason'] else 0.0
        m['decision_grade_error'] = 1.0 - eg
        m['decision_reason_error'] = 1.0 - rg
        q.append(eg)
        q.append(rg)

    a_s = _vec(inp.get('aperture_start_rad'), 2)
    a_e = _vec(inp.get('aperture_end_rad'), 2)
    if a_s is not None and a_e is not None:
        ch = _map(out.get('aperture_change_rad'))
        worst = 0.0
        for i, k in enumerate(('left', 'right')):
            got = _num(ch.get(k)) if ch is not None else None
            worst = max(worst, 1.0 if got is None else abs(got - (a_e[i] - a_s[i])))
        m['aperture_change_error_rad'] = worst
        q.append(_q(worst, _par(p, 'aperture_tol_rad', 0.0005)))

    tol_m = _par(p, 'displacement_tol_m', 0.005)
    errs = {}
    errs['commanded_displacement_error_m'] = _err(out, 'commanded_displacement_m', f['cmd'], f['cmd_reason'], un)
    errs['achieved_displacement_error_m'] = _err(out, 'achieved_displacement_m', f['ach'], f['ach_reason'], un)
    errs['displacement_ratio_error'] = _err(out, 'displacement_ratio', f['ratio'], f['ratio_reason'], un)
    errs['joint_rotation_error_deg'] = _err(out, 'joint_rotation_deg', f['rot'], 'no_ordered_part_pair', un)
    errs['end_pose_residual_error_m'] = _err(out, 'end_pose_residual_m', f['res'], f['res_reason'], un)
    errs['hinge_radius_error_m'] = _err(out, 'hinge_radius_m', None, 'unidentifiable_from_one_arc', un)
    tols = {'commanded_displacement_error_m': tol_m,
            'achieved_displacement_error_m': tol_m,
            'displacement_ratio_error': _par(p, 'ratio_tol', 0.1),
            'joint_rotation_error_deg': _par(p, 'rotation_tol_deg', 0.5),
            'end_pose_residual_error_m': tol_m,
            'hinge_radius_error_m': 1.0}
    for k in tols:
        m[k] = errs[k]
        q.append(_q(errs[k], tols[k]))

    viol = 0
    if un is None or sorted(un.keys()) != sorted(KEYS):
        viol += 1
    for k in KEYS:
        got = _num(out.get(k))
        claimed = un.get(k) if un is not None else None
        if (got is None) != (claimed is not None):
            viol += 1
    for k in UNCS:
        if (_num(out.get(k)) is None) != (_num(out.get(UNCS[k])) is None):
            viol += 1
    m['unavailable_violations'] = float(viol)
    q.append(max(0.0, 1.0 - viol / 6.0))

    return (min(q) if q else 0.0), m


def classify_case(case, api):
    inp = _inputs(case)
    if _vec(inp.get('aperture_start_rad'), 2) is None or _vec(inp.get('aperture_end_rad'), 2) is None:
        return {'evaluation_status': 'unscorable',
                'reason': 'no public per-pad aperture pair in this window, so no pinch grade can be required'}
    return {'evaluation_status': 'quality',
            'reason': 'one decided pinch grade and the per-quantity measurability of the window'}


def evaluate(output, case, api):
    score, meas = measure(_inputs(case), _output(output), api.parameters)
    return {'score': score, 'measurements': meas}


def check_effect(event, api):
    subjects = getattr(event, 'subjects', None)
    if not subjects:
        return {'status': 'unknown', 'measurements': {}, 'reason': 'no subject output supplied'}
    sub = subjects[0]
    score, meas = measure(_inputs(sub), _output(sub), api.parameters)
    ok = score >= _par(api.parameters, 'effect_min_quality', 0.9)
    return {'status': 'pass' if ok else 'fail', 'measurements': meas,
            'reason': 'the decided grade matches the aperture response recomputed from the public window and no unmeasured quantity is dressed as a measured number'}
