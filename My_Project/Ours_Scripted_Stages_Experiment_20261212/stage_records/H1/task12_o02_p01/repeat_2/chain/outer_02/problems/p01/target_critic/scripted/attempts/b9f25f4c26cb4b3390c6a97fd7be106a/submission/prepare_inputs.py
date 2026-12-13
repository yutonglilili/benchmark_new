from ours_public_api import InputUnavailable


def _plain(v):
    if isinstance(v, dict) and v.get('__ours_array__'):
        return _plain(v.get('items'))
    if hasattr(v, 'tolist'):
        try:
            return _plain(v.tolist())
        except Exception:
            return v
    if isinstance(v, (list, tuple)):
        return [_plain(x) for x in v]
    return v


def _vec(v, n):
    v = _plain(v)
    if not isinstance(v, (list, tuple)) or len(v) != n:
        return None
    out = []
    for x in v:
        if isinstance(x, bool):
            return None
        try:
            f = float(x)
        except Exception:
            return None
        if f != f or f in (float('inf'), float('-inf')):
            return None
        out.append(f)
    return out


def _binds(context):
    b = context.get('public_bindings')
    return b if isinstance(b, dict) else {}


def _ok(b):
    return isinstance(b, dict) and b.get('status') == 'available' and isinstance(b.get('context'), dict)


def _obs(b):
    return b['context'].get('observation') if _ok(b) else None


def _gap(b):
    g = b.get('public_call_gap') if isinstance(b, dict) else None
    if isinstance(g, bool) or not isinstance(g, int) or g < 0:
        return None
    return g


def _seq(b):
    s = b.get('order_seq') if isinstance(b, dict) else None
    if isinstance(s, bool) or not isinstance(s, int):
        return None
    return s


def _joints(b):
    o = _plain(_obs(b))
    if not isinstance(o, (list, tuple)) or len(o) < 18:
        return None
    return _vec([o[16], o[17]], 2)


def _pose(b):
    a = _plain(_obs(b))
    if isinstance(a, dict):
        p, q = _vec(a.get('position'), 3), _vec(a.get('quaternion_xyzw'), 4)
    elif isinstance(a, (list, tuple)) and len(a) >= 2:
        p, q = _vec(a[0], 3), _vec(a[1], 4)
    else:
        return None
    if p is None or q is None:
        return None
    return {'gap': _gap(b), 'p': p, 'q': q, 'seq': _seq(b)}


def _args(b):
    c = b.get('context') if isinstance(b, dict) else None
    c = c if isinstance(c, dict) else {}
    a, k = c.get('args'), c.get('kwargs')
    a = list(a) if isinstance(a, (list, tuple)) else []
    k = k if isinstance(k, dict) else {}
    return a, k


def _cmd(b):
    if not _ok(b):
        return None
    a, k = _args(b)
    p = _vec(a[0] if len(a) > 0 else k.get('position'), 3)
    q = _vec(a[1] if len(a) > 1 else k.get('quaternion_wxyz'), 4)
    if p is None or q is None:
        return None
    return {'gap': _gap(b), 'p': p, 'q': q}


def _part(b):
    a0 = _plain(_obs(b))
    if not isinstance(a0, (list, tuple)) or len(a0) < 2:
        return None
    c, q = _vec(a0[0], 3), _vec(a0[1], 4)
    if c is None or q is None:
        return None
    ar, kw = _args(b)
    prompt = None
    if ar and isinstance(ar[0], str):
        prompt = ar[0]
    elif isinstance(kw.get('object_name'), str):
        prompt = kw.get('object_name')
    return {'gap': _gap(b), 'p': c, 'q': q, 'seq': _seq(b), 'prompt': prompt}


def _clean_pose(p):
    if p is None:
        return None
    return {'gap_public_calls': p['gap'], 'position_world': p['p'], 'quaternion_xyzw': p['q']}


def _clean_part(p):
    if p is None:
        return None
    return {'gap_public_calls': p['gap'], 'center_world': p['p'], 'quaternion_wxyz': p['q']}


def _order(x, y):
    # smaller public-call gap is later; ties fall back to completion order_seq.
    gx, gy = x['gap'], y['gap']
    if gx is not None and gy is not None and gx != gy:
        return (x, y) if gx < gy else (y, x)
    sx, sy = x['seq'], y['seq']
    if sx is not None and sy is not None and sx != sy:
        return (x, y) if sx > sy else (y, x)
    return None


def prepare_inputs(context):
    if not isinstance(context, dict):
        raise InputUnavailable('no public context')
    if context.get('operation') != 'get_current_joint_positions':
        raise InputUnavailable('anchor is not a joint-state capture')
    end = _joints({'status': 'available', 'context': context})
    if end is None:
        raise InputUnavailable('end aperture reading unavailable')
    b = _binds(context)
    if not b:
        raise InputUnavailable('no public bindings')
    sb = b.get('joints_start')
    start = _joints(sb)
    if start is None:
        raise InputUnavailable('start aperture reading unavailable')
    gap = _gap(sb)
    if gap is None:
        s0, s1 = _seq(sb), _seq(context)
        if s0 is not None and s1 is not None and s1 >= s0:
            gap = s1 - s0

    tcp_reference = None
    tcp_end = None
    poses = [p for p in (_pose(b.get('tcp_reference')), _pose(b.get('tcp_end'))) if p is not None]
    if len(poses) == 2 and poses[0]['gap'] == poses[1]['gap'] and poses[0]['p'] == poses[1]['p']:
        poses = [poses[0]]
    if len(poses) == 1:
        tcp_reference = poses[0]
    elif len(poses) == 2:
        od = _order(poses[0], poses[1])
        if od is None:
            tcp_reference = poses[0]
        else:
            tcp_reference, tcp_end = od

    part_start = None
    part_end = None
    parts = [p for p in (_part(b.get('part_start')), _part(b.get('part_end'))) if p is not None]
    if len(parts) == 2 and parts[0]['prompt'] == parts[1]['prompt'] and parts[0]['gap'] == parts[1]['gap']:
        parts = [parts[0]]
    if len(parts) == 1:
        part_start = parts[0]
    elif len(parts) == 2:
        same = parts[0]['prompt'] is not None and parts[0]['prompt'] == parts[1]['prompt']
        od = _order(parts[0], parts[1]) if same else None
        if od is None:
            part_start = parts[0]
        else:
            part_end, part_start = od

    cmd = _cmd(b.get('motion_command'))
    motion = None
    if cmd is not None:
        motion = {
            'gap_public_calls': cmd['gap'],
            'target_position_world': cmd['p'],
            'target_quaternion_wxyz': cmd['q'],
        }
    return {
        'arm': 0,
        'aperture_start_rad': start,
        'aperture_end_rad': end,
        'aperture_start_gap': gap,
        'tcp_reference': _clean_pose(tcp_reference),
        'tcp_end': _clean_pose(tcp_end),
        'motion_command': motion,
        'part_start': _clean_part(part_start),
        'part_end': _clean_part(part_end),
    }
