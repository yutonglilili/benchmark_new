def _plain(value):
    try:
        import numpy as _np
    except Exception:
        _np = None
    if _np is not None and isinstance(value, _np.ndarray):
        return value.tolist()
    if isinstance(value, dict):
        if '__ours_type__' in value or '__ours_array__' in value:
            try:
                from public_codec import restore_public
                return _plain(restore_public(value))
            except Exception:
                pass
            if '__ours_array__' in value:
                return [_plain(item) for item in value.get('items') or []]
            return value
        return {key: _plain(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(item) for item in value]
    return value


def _vec(value, size):
    item = _plain(value)
    if not isinstance(item, (list, tuple)) or len(item) != size:
        return None
    out = []
    for entry in item:
        if isinstance(entry, bool) or not isinstance(entry, (int, float)):
            return None
        out.append(float(entry))
    return out


def _context(binding):
    if not isinstance(binding, dict) or binding.get('status') != 'available':
        return None
    context = binding.get('context')
    return context if isinstance(context, dict) else None


def _observation(binding):
    context = _context(binding)
    return None if context is None else _plain(context.get('observation'))


def _gap(binding):
    gap = binding.get('public_call_gap') if isinstance(binding, dict) else None
    if isinstance(gap, bool) or not isinstance(gap, int) or gap < 0:
        return None
    return gap


def _seq(binding):
    seq = binding.get('order_seq') if isinstance(binding, dict) else None
    return seq if isinstance(seq, int) and not isinstance(seq, bool) else None


def _apertures(observation):
    items = _plain(observation)
    if isinstance(items, (list, tuple)) and len(items) >= 18:
        return _vec(list(items[16:18]), 2)
    return None


def _tcp(binding):
    items = _observation(binding)
    if not isinstance(items, (list, tuple)) or len(items) < 2:
        return None
    position, quaternion = _vec(items[0], 3), _vec(items[1], 4)
    if position is None or quaternion is None:
        return None
    return {'position_world': position, 'quaternion_xyzw': quaternion,
            'gap_public_calls': _gap(binding)}


def _part(binding):
    items = _observation(binding)
    if not isinstance(items, (list, tuple)) or len(items) < 2:
        return None
    center, quaternion = _vec(items[0], 3), _vec(items[1], 4)
    if center is None or quaternion is None:
        return None
    return {'center_world': center, 'quaternion_wxyz': quaternion,
            'gap_public_calls': _gap(binding)}


def _command(binding):
    context = _context(binding)
    if context is None:
        return None
    args = _plain(context.get('args')) or []
    kwargs = _plain(context.get('kwargs')) or {}
    position = quaternion = None
    if isinstance(args, (list, tuple)) and len(args) >= 2:
        position, quaternion = _vec(args[0], 3), _vec(args[1], 4)
    if (position is None or quaternion is None) and isinstance(kwargs, dict):
        position = _vec(kwargs.get('position'), 3)
        quaternion = _vec(kwargs.get('quaternion_wxyz'), 4)
    if position is None or quaternion is None:
        return None
    return {'target_position_world': position, 'target_quaternion_wxyz': quaternion,
            'gap_public_calls': _gap(binding)}


def prepare_inputs(context):
    from ours_public_api import InputUnavailable

    if not isinstance(context, dict):
        raise InputUnavailable('missing public context')
    if context.get('operation') != 'get_current_joint_positions':
        raise InputUnavailable('anchor is not a joint-state reading')
    bindings = context.get('public_bindings')
    if not isinstance(bindings, dict):
        raise InputUnavailable('missing public bindings')
    end = _apertures(context.get('observation'))
    if end is None:
        raise InputUnavailable('anchor joint state without finger apertures')
    start_binding = bindings.get('joints_start')
    start = _apertures(_observation(start_binding))
    if start is None:
        raise InputUnavailable('no earlier joint-state reading at the window start')

    part_start = _part(bindings.get('part_start'))
    part_end = _part(bindings.get('part_end'))
    if part_start is None and part_end is not None:
        part_start, part_end = part_end, None
    if part_start is not None and part_end is not None:
        gap_start = part_start.get('gap_public_calls')
        gap_end = part_end.get('gap_public_calls')
        seq_start = _seq(bindings.get('part_start'))
        seq_end = _seq(bindings.get('part_end'))
        same_capture = (gap_start is None or gap_end is None or gap_start == gap_end
                        or (seq_start is not None and seq_start == seq_end))
        if same_capture:
            part_end = None

    return {
        'arm': 0,
        'aperture_start_rad': start,
        'aperture_end_rad': end,
        'aperture_start_gap': _gap(start_binding),
        'tcp_reference': _tcp(bindings.get('tcp_reference')),
        'tcp_end': None,
        'motion_command': _command(bindings.get('motion_command')),
        'part_start': part_start,
        'part_end': part_end,
    }
