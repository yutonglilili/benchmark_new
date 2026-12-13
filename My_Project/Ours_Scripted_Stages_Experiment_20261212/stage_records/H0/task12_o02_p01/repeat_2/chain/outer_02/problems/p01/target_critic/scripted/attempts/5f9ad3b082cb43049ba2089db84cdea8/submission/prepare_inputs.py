import math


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


def _vec(value, length):
    item = _plain(value)
    if not isinstance(item, (list, tuple)) or len(item) != length:
        return None
    out = []
    for entry in item:
        if isinstance(entry, bool) or not isinstance(entry, (int, float)):
            return None
        number = float(entry)
        if not math.isfinite(number):
            return None
        out.append(number)
    return out


def _observation(binding):
    if not isinstance(binding, dict) or binding.get('status') != 'available':
        return None
    context = binding.get('context')
    if not isinstance(context, dict):
        return None
    return context.get('observation')


def _arguments(binding):
    if not isinstance(binding, dict) or binding.get('status') != 'available':
        return None
    context = binding.get('context')
    if not isinstance(context, dict):
        return None
    args = _plain(context.get('args'))
    kwargs = _plain(context.get('kwargs'))
    return (args if isinstance(args, list) else [],
            kwargs if isinstance(kwargs, dict) else {})


def _gap(binding):
    if not isinstance(binding, dict):
        return None
    gap = binding.get('public_call_gap')
    if isinstance(gap, bool) or not isinstance(gap, int) or gap < 0:
        return None
    return int(gap)


def _seq(binding):
    if not isinstance(binding, dict):
        return None
    seq = binding.get('order_seq')
    return seq if isinstance(seq, int) and not isinstance(seq, bool) else None


def _apertures(binding):
    observation = _plain(_observation(binding))
    if isinstance(observation, (list, tuple)) and len(observation) >= 18:
        pads = _vec(observation[16:18], 2)
        if pads is not None:
            return [float(pads[0]), float(pads[1])]
    return None


def _pose_block(position, quaternion, name, gap):
    if position is None or quaternion is None:
        return None
    return {'gap_public_calls': gap,
            'position_world': [float(v) for v in position],
            name: [float(v) for v in quaternion]}


def _part(binding):
    observation = _plain(_observation(binding))
    if not isinstance(observation, (list, tuple)) or len(observation) < 2:
        return None
    centre = _vec(observation[0], 3)
    quaternion = _vec(observation[1], 4)
    if centre is None or quaternion is None:
        return None
    return {'gap_public_calls': _gap(binding),
            'center_world': [float(v) for v in centre],
            'quaternion_wxyz': [float(v) for v in quaternion],
            '_seq': _seq(binding)}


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
        raise InputUnavailable('anchor joint state without finger apertures')

    start_binding = bindings.get('joints_start')
    start = _apertures(start_binding)
    if start is None:
        raise InputUnavailable('no earlier joint-state reading in the window')
    start_gap = _gap(start_binding)
    if start_gap is None:
        raise InputUnavailable('start reading without a public-call gap')

    tcp_pose = None
    tcp_binding = bindings.get('tcp_reference')
    tcp_raw = _plain(_observation(tcp_binding))
    if isinstance(tcp_raw, (list, tuple)) and len(tcp_raw) >= 2:
        tcp_pose = _pose_block(_vec(tcp_raw[0], 3), _vec(tcp_raw[1], 4),
                               'quaternion_xyzw', _gap(tcp_binding))

    command = None
    parsed = _arguments(bindings.get('motion_command'))
    if parsed is not None:
        args, kwargs = parsed
        position = _vec(args[0], 3) if len(args) >= 1 else None
        quaternion = _vec(args[1], 4) if len(args) >= 2 else None
        if position is None or quaternion is None:
            position = _vec(kwargs.get('position'), 3)
            quaternion = _vec(kwargs.get('quaternion_wxyz'), 4)
        if position is not None and quaternion is not None:
            command = {'gap_public_calls': _gap(bindings.get('motion_command')),
                       'target_position_world': [float(v) for v in position],
                       'target_quaternion_wxyz': [float(v) for v in quaternion]}

    estimates = []
    for role in ('part_start', 'part_end'):
        estimate = _part(bindings.get(role))
        if estimate is not None:
            estimates.append(estimate)

    part_start = None
    part_end = None
    if len(estimates) == 1:
        part_start = estimates[0]
    elif len(estimates) >= 2:
        first, second = estimates[0], estimates[1]
        first_gap = first.get('gap_public_calls')
        second_gap = second.get('gap_public_calls')
        same_capture = (first.get('_seq') is not None
                        and first.get('_seq') == second.get('_seq'))
        ordered = (not same_capture and first_gap is not None
                   and second_gap is not None and first_gap != second_gap)
        if ordered:
            if first_gap > second_gap:
                part_start, part_end = first, second
            else:
                part_start, part_end = second, first
        else:
            first_key = first_gap if first_gap is not None else -1
            second_key = second_gap if second_gap is not None else -1
            part_start = first if first_key >= second_key else second
    for estimate in (part_start, part_end):
        if estimate is not None:
            estimate.pop('_seq', None)

    return {'arm': 0,
            'aperture_start_rad': [float(start[0]), float(start[1])],
            'aperture_end_rad': [float(end[0]), float(end[1])],
            'aperture_start_gap': int(start_gap),
            'tcp_reference': tcp_pose,
            'motion_command': command,
            'part_start': part_start,
            'part_end': part_end}
