from ours_public_api import InputUnavailable


def _plain(value):
    # decode numpy arrays and replay encodings into plain JSON-safe data
    if isinstance(value, dict):
        if '__ours_array__' in value:
            return [_plain(x) for x in (value.get('items') or [])]
        if '__ours_type__' in value:
            for key in ('items', 'value'):
                if key in value:
                    return _plain(value.get(key))
            return value
        return dict((k, _plain(v)) for k, v in value.items())
    if isinstance(value, (list, tuple)):
        return [_plain(x) for x in value]
    if hasattr(value, 'tolist'):
        try:
            return _plain(value.tolist())
        except Exception:
            return value
    return value


def _num(value):
    if isinstance(value, bool):
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    if out != out or out in (float('inf'), float('-inf')):
        return None
    return out


def _vec(value, size):
    item = _plain(value)
    if not isinstance(item, list) or len(item) != size:
        return None
    out = []
    for entry in item:
        f = _num(entry)
        if f is None:
            return None
        out.append(f)
    return out


def _seq(value):
    item = _plain(value)
    if isinstance(item, list):
        return item
    return None


def _observed(binding):
    if not isinstance(binding, dict) or binding.get('status') != 'available':
        return None
    ctx = binding.get('context')
    if not isinstance(ctx, dict):
        return None
    return ctx.get('observation')


def _gap_of(binding):
    if not isinstance(binding, dict):
        return None
    gap = binding.get('public_call_gap')
    if isinstance(gap, bool) or not isinstance(gap, int) or gap < 0:
        return None
    return int(gap)


def _apertures(raw):
    # left/right finger aperture from the 20-D joint state, indices 16 and 17
    seq = _seq(raw)
    if seq is None or len(seq) < 18:
        return None
    return [_num(seq[16]), _num(seq[17])]


def _call_arguments(binding):
    if not isinstance(binding, dict) or binding.get('status') != 'available':
        return None
    ctx = binding.get('context')
    if not isinstance(ctx, dict):
        return None
    args = _plain(ctx.get('args'))
    kwargs = _plain(ctx.get('kwargs'))
    if not isinstance(args, list):
        args = []
    if not isinstance(kwargs, dict):
        kwargs = {}
    return args, kwargs


def prepare_inputs(context):
    if not isinstance(context, dict):
        raise InputUnavailable('missing public context')
    if context.get('operation') != 'get_current_joint_positions':
        raise InputUnavailable('anchor capture is not a joint-state reading')
    bindings = context.get('public_bindings')
    if not isinstance(bindings, dict):
        raise InputUnavailable('missing public bindings')
    end = _apertures(context.get('observation'))
    if end is None:
        raise InputUnavailable('anchor joint state without finger apertures')

    start_binding = bindings.get('joints_start')
    start = _apertures(_observed(start_binding))
    if start is None:
        start = [None, None]

    tcp = []
    tcp_binding = bindings.get('tcp_samples')
    tcp_raw = _seq(_observed(tcp_binding))
    if tcp_raw is not None and len(tcp_raw) >= 2:
        position = _vec(tcp_raw[0], 3)
        quaternion = _vec(tcp_raw[1], 4)
        if position is not None and quaternion is not None:
            tcp.append({'gap_public_calls': _gap_of(tcp_binding),
                        'position_world': position,
                        'quaternion_xyzw': quaternion})

    command = None
    parsed = _call_arguments(bindings.get('motion_command'))
    if parsed is not None:
        args, kwargs = parsed
        position = _vec(args[0], 3) if len(args) >= 1 else None
        quaternion = _vec(args[1], 4) if len(args) >= 2 else None
        if position is None:
            position = _vec(kwargs.get('position'), 3)
        if quaternion is None:
            quaternion = _vec(kwargs.get('quaternion_wxyz'), 4)
        if position is not None and quaternion is not None:
            command = {'gap_public_calls': _gap_of(bindings.get('motion_command')),
                       'target_position_world': position,
                       'target_quaternion_wxyz': quaternion}

    parts = []
    part_binding = bindings.get('part')
    part_raw = _seq(_observed(part_binding))
    if part_raw is not None and len(part_raw) >= 2:
        center = _vec(part_raw[0], 3)
        quaternion = _vec(part_raw[1], 4)
        if center is not None and quaternion is not None:
            parts.append({'gap_public_calls': _gap_of(part_binding),
                          'center_world': center,
                          'quaternion_wxyz': quaternion,
                          'tracked_point_world': None,
                          'tracked_feature_id': None})

    return {'arm': 0,
            'aperture_start_rad': start,
            'aperture_end_rad': end,
            'aperture_start_gap': _gap_of(start_binding),
            'tcp_samples': tcp,
            'motion_command': command,
            'part_samples': parts}
