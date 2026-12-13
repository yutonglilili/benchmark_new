import numpy as np

from ours_public_api import InputUnavailable

# published per-axis gates and one-call bounds of the seat consumer (policy rev 4)
LIMITS = {
    'position_m': 0.020,
    'seat_depth_m': 0.020,
    'roll_rad': 0.34907,
    'pitch_rad': 0.55851,
    'yaw_rad': 0.08727,
    'joint4_range_m': [0.0, 0.46],
}
CAPS = {'forward_m': 0.28, 'lateral_m': 0.24, 'delta_yaw_rad': 0.30}


def _vector(value, size):
    try:
        array = np.asarray(value, dtype=float).reshape(-1)
    except (TypeError, ValueError) as exc:
        raise InputUnavailable('public value is not numeric') from exc
    if array.size != size or not np.isfinite(array).all():
        raise InputUnavailable('public value has an unexpected shape')
    return [float(v) for v in array]


def _maybe_vector(value, size):
    try:
        return _vector(value, size)
    except InputUnavailable:
        return None


def _binding(context, role):
    bindings = context.get('public_bindings')
    if not isinstance(bindings, dict):
        return None
    entry = bindings.get(role)
    if not isinstance(entry, dict) or entry.get('status') != 'available':
        return None
    bound = entry.get('context')
    return bound if isinstance(bound, dict) else None


def _argument(bound, index, name):
    if not isinstance(bound, dict):
        return None
    args = bound.get('args')
    if isinstance(args, (list, tuple)) and len(args) > index:
        return args[index]
    kwargs = bound.get('kwargs')
    if isinstance(kwargs, dict) and name in kwargs:
        return kwargs[name]
    return None


def _int(value):
    if isinstance(value, bool) or not isinstance(value, (int, np.integer)):
        return None
    number = int(value)
    return number if number in (0, 1) else None


def _pose(position, quat_wxyz, arm):
    return {'position_m': position, 'quaternion_wxyz': quat_wxyz, 'arm': arm}


def prepare_inputs(context):
    observation = context.get('observation')
    if not isinstance(observation, (list, tuple)) or len(observation) < 2:
        raise InputUnavailable('anchor is not a get_current_eef_pose return')
    tcp_position = _vector(observation[0], 3)
    tcp_xyzw = _vector(observation[1], 4)
    if max(abs(v) for v in tcp_xyzw) == 0.0:
        raise InputUnavailable('anchor quaternion is degenerate')
    measured = _pose(tcp_position,
                     [tcp_xyzw[3], tcp_xyzw[0], tcp_xyzw[1], tcp_xyzw[2]],
                     _int(_argument(context, 0, 'arm')))

    requested = None
    seat = _binding(context, 'requested_seat')
    if seat is not None:
        position = _maybe_vector(_argument(seat, 0, 'position'), 3)
        quat = _maybe_vector(_argument(seat, 1, 'quaternion_wxyz'), 4)
        if position is not None and quat is not None and max(abs(v) for v in quat) > 0.0:
            requested = _pose(position, quat, _int(_argument(seat, 2, 'arm')))

    base = None
    bound = _binding(context, 'base_pose')
    if bound is not None:
        reply = bound.get('observation')
        if isinstance(reply, (list, tuple)) and len(reply) >= 3:
            position = _maybe_vector(reply[0], 3)
            yaw = _maybe_vector(reply[2], 1)
            if position is not None and yaw is not None:
                base = {'x_m': position[0], 'y_m': position[1], 'z_m': position[2],
                        'yaw_rad': yaw[0]}

    joint4 = None
    bound = _binding(context, 'joint4_state')
    if bound is not None:
        state = _maybe_vector(bound.get('observation'), 20)
        if state is not None:
            joint4 = state[3]

    return {
        'requested_seat_pose': requested,
        'measured_tcp_pose': measured,
        'base': base,
        'joint4_m': joint4,
        'limits': {'position_m': LIMITS['position_m'],
                   'seat_depth_m': LIMITS['seat_depth_m'],
                   'roll_rad': LIMITS['roll_rad'],
                   'pitch_rad': LIMITS['pitch_rad'],
                   'yaw_rad': LIMITS['yaw_rad'],
                   'joint4_range_m': [LIMITS['joint4_range_m'][0],
                                      LIMITS['joint4_range_m'][1]]},
        'caps': dict(CAPS),
        'surface_clearance_m': None,
        'min_standoff_m': None,
    }
