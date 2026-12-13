# Bind the anchor joint reading and the declared earlier captures into the window
# input of the pinch-engagement / articulated-displacement estimator.
# Only public captures are read; no host transport key becomes a business input.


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
                return [_plain(x) for x in (value.get('items') or [])]
            return value
        return {k: _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    return value


def _vec(value, length):
    item = _plain(value)
    if not isinstance(item, (list, tuple)) or len(item) != length:
        return None
    out = []
    for entry in item:
        if isinstance(entry, bool) or not isinstance(entry, (int, float)):
            return None
        out.append(float(entry))
    return out


def _observation(binding):
    if not isinstance(binding, dict) or binding.get('status') != 'available':
        return None
    ctx = binding.get('context')
    if not isinstance(ctx, dict):
        return None
    return ctx.get('observation')


def _arguments(binding):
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


def _gap(binding):
    if not isinstance(binding, dict):
        return None
    gap = binding.get('public_call_gap')
    if isinstance(gap, bool) or not isinstance(gap, int) or gap < 0:
        return None
    return gap


def _seq(binding):
    if not isinstance(binding, dict):
        return None
    seq = binding.get('order_seq')
    if isinstance(seq, bool) or not isinstance(seq, int):
        return None
    return seq


def _apertures(binding):
    obs = _plain(_observation(binding))
    if isinstance(obs, (list, tuple)) and len(obs) >= 18:
        pair = _vec(list(obs[16:18]), 2)
        if pair is not None:
            return [pair[0], pair[1]]
    return None


def _part(binding):
    obs = _plain(_observation(binding))
    if not isinstance(obs, (list, tuple)) or len(obs) < 2:
        return None
    center = _vec(obs[0], 3)
    quat = _vec(obs[1], 4)
    if center is None or quat is None:
        return None
    return {'center_world': center, 'quaternion_wxyz': quat}


def prepare_inputs(context):
    from ours_public_api import InputUnavailable
    if not isinstance(context, dict):
        raise InputUnavailable('missing public context')
    if context.get('operation') != 'get_current_joint_positions':
        raise InputUnavailable('anchor is not a joint-state reading')
    bindings = context.get('public_bindings')
    if not isinstance(bindings, dict):
        raise InputUnavailable('missing public bindings')
    end = _apertures({'status': 'available', 'context': context})
    if end is None:
        raise InputUnavailable('anchor joint state without left/right apertures')
    start_binding = bindings.get('joints_start')
    start = _apertures(start_binding)
    if start is None:
        raise InputUnavailable('no earlier joint-state reading for the window start')
    tcp = None
    raw = _plain(_observation(bindings.get('tcp_reference')))
    if isinstance(raw, (list, tuple)) and len(raw) >= 2:
        pos = _vec(raw[0], 3)
        quat = _vec(raw[1], 4)
        if pos is not None and quat is not None:
            tcp = {'position_world': pos, 'quaternion_xyzw': quat,
                   'gap_public_calls': _gap(bindings.get('tcp_reference'))}
    command = None
    parsed = _arguments(bindings.get('motion_command'))
    if parsed is not None:
        args, kwargs = parsed
        pos = _vec(args[0], 3) if len(args) >= 1 else None
        quat = _vec(args[1], 4) if len(args) >= 2 else None
        if pos is None or quat is None:
            pos = _vec(kwargs.get('position'), 3)
            quat = _vec(kwargs.get('quaternion_wxyz'), 4)
        if pos is not None and quat is not None:
            command = {'target_position_world': pos,
                       'target_quaternion_wxyz': quat,
                       'gap_public_calls': _gap(bindings.get('motion_command'))}
    parts = []
    for role in ('part_panel', 'part_later'):
        binding = bindings.get(role)
        estimate = _part(binding)
        if estimate is None:
            continue
        estimate['gap_public_calls'] = _gap(binding)
        estimate['_seq'] = _seq(binding)
        parts.append(estimate)
    part_start = None
    part_end = None
    if len(parts) == 1:
        part_start = parts[0]
    elif len(parts) == 2:
        first, second = parts
        ga = first.get('gap_public_calls')
        gb = second.get('gap_public_calls')
        same = first['_seq'] is not None and first['_seq'] == second['_seq']
        if same or ga is None or gb is None or ga == gb:
            part_start = parts[0]
        elif ga > gb:
            part_start, part_end = first, second
        else:
            part_start, part_end = second, first
    for estimate in (part_start, part_end):
        if estimate is not None:
            estimate.pop('_seq', None)
    return {'arm': 0,
            'aperture_start_rad': start,
            'aperture_end_rad': end,
            'aperture_start_gap': _gap(start_binding),
            'tcp_reference': tcp,
            'motion_command': command,
            'part_start': part_start,
            'part_end': part_end}
