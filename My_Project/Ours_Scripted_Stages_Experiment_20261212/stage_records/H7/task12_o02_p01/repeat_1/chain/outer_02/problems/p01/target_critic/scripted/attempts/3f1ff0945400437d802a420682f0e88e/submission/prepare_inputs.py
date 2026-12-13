def _plain(v):
    try:
        import numpy as np
    except Exception:
        np = None
    if np is not None and isinstance(v, np.ndarray):
        return v.tolist()
    if isinstance(v, dict):
        return {k: _plain(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_plain(x) for x in v]
    return v

def _vec(v, n):
    x = _plain(v)
    if not isinstance(x, (list, tuple)) or len(x) != n:
        return None
    for e in x:
        if isinstance(e, bool) or not isinstance(e, (int, float)):
            return None
    return [float(e) for e in x]

def _obs(b):
    if not isinstance(b, dict) or b.get('status') != 'available':
        return None
    c = b.get('context')
    return c.get('observation') if isinstance(c, dict) else None

def _gap(b):
    g = b.get('public_call_gap') if isinstance(b, dict) else None
    if isinstance(g, bool) or not isinstance(g, int) or g < 0:
        return None
    return int(g)

def _seq(b):
    s = b.get('order_seq') if isinstance(b, dict) else None
    if isinstance(s, bool) or not isinstance(s, int):
        return None
    return int(s)

def _ap(b):
    o = _plain(_obs(b))
    if isinstance(o, (list, tuple)) and len(o) >= 18:
        return _vec(o[16:18], 2)
    return None

def _tcp(b):
    o = _plain(_obs(b))
    g = _gap(b)
    if not isinstance(o, (list, tuple)) or len(o) < 2 or g is None:
        return None
    p = _vec(o[0], 3)
    q = _vec(o[1], 4)
    if p is None or q is None:
        return None
    return {'gap_public_calls': g, 'position_world': p, 'quaternion_xyzw': q}

def _part(b):
    o = _plain(_obs(b))
    g = _gap(b)
    if not isinstance(o, (list, tuple)) or len(o) < 2 or g is None:
        return None
    c = _vec(o[0], 3)
    q = _vec(o[1], 4)
    if c is None or q is None:
        return None
    return {'gap_public_calls': g, 'center_world': c, 'quaternion_wxyz': q, 'handle_point_world': None}

def prepare_inputs(context):
    from ours_public_api import InputUnavailable
    if not isinstance(context, dict):
        raise InputUnavailable('missing public context')
    if context.get('operation') != 'get_current_joint_positions':
        raise InputUnavailable('anchor is not a joint-state reading')
    bindings = context.get('public_bindings')
    if not isinstance(bindings, dict):
        raise InputUnavailable('missing public bindings')
    start_binding = bindings.get('joints_start')
    start = _ap(start_binding)
    if start is None:
        raise InputUnavailable('no earlier finger aperture reading in the window')
    out = {'arm': 0, 'aperture_start_rad': start,
           'aperture_end_rad': _ap({'status': 'available', 'context': context}),
           'aperture_start_gap': _gap(start_binding),
           'tcp_reference': _tcp(bindings.get('tcp_reference')), 'tcp_end': None,
           'motion_command': None, 'part_start': None, 'part_end': None}
    end_tcp = _tcp(bindings.get('tcp_end'))
    if out['tcp_reference'] is not None and end_tcp is not None:
        r = _seq(bindings.get('tcp_reference'))
        e = _seq(bindings.get('tcp_end'))
        if r is None or r != e:
            out['tcp_end'] = end_tcp
    cmd = bindings.get('motion_command')
    cc = cmd.get('context') if isinstance(cmd, dict) and cmd.get('status') == 'available' else None
    a = _plain(cc.get('args')) if isinstance(cc, dict) else None
    k = _plain(cc.get('kwargs')) if isinstance(cc, dict) else None
    a = a if isinstance(a, list) else []
    k = k if isinstance(k, dict) else {}
    pos = _vec(a[0], 3) if len(a) > 0 else None
    quat = _vec(a[1], 4) if len(a) > 1 else None
    if pos is None:
        pos = _vec(k.get('position'), 3)
    if quat is None:
        quat = _vec(k.get('quaternion_wxyz'), 4)
    g = _gap(cmd)
    if pos is not None and quat is not None and g is not None:
        out['motion_command'] = {'gap_public_calls': g, 'target_position_world': pos,
                                 'target_quaternion_wxyz': quat}
    f = _part(bindings.get('part_before'))
    t = _part(bindings.get('part_after'))
    if f is None or t is None:
        out['part_start'] = f if f is not None else t
        return out
    r = _seq(bindings.get('part_before'))
    e = _seq(bindings.get('part_after'))
    if (r is not None and r == e) or f['gap_public_calls'] == t['gap_public_calls']:
        out['part_start'] = f if f['gap_public_calls'] <= t['gap_public_calls'] else t
        return out
    if f['gap_public_calls'] > t['gap_public_calls']:
        out['part_start'], out['part_end'] = f, t
    else:
        out['part_start'], out['part_end'] = t, f
    return out
