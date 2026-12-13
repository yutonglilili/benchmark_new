import math

import numpy as np

from ours_public_api import InputUnavailable

POSITION_TOLERANCE_M = 0.015
ORIENTATION_TOLERANCE_RAD = math.radians(5.0)
ARM = 0
FINGER_INDICES = {0: (16, 17), 1: (18, 19)}


def _arr(value):
    if value is None:
        return None
    try:
        out = np.asarray(value, dtype=float)
    except (TypeError, ValueError):
        return None
    return out if out.ndim and out.size else None


def _vec(value, size):
    out = _arr(value)
    if out is None or out.size != size:
        return None
    flat = out.reshape(-1)
    return [float(x) for x in flat] if bool(np.all(np.isfinite(flat))) else None


def _payload(value):
    if isinstance(value, dict) and 'observation' in value:
        return value.get('observation')
    return value


def _pose(value):
    obs = _payload(value)
    if obs is None:
        return None, None
    if isinstance(obs, dict):
        if 'observation' in obs:
            return _pose(obs.get('observation'))
        pos = next((v for v in (_vec(obs.get(k), 3) for k in ('position_m', 'position', 'tcp_position_m')) if v is not None), None)
        quat = next((v for v in (_vec(obs.get(k), 4) for k in ('quaternion_xyzw', 'orientation_xyzw', 'quaternion')) if v is not None), None)
        return pos, quat
    if isinstance(obs, (list, tuple)) and len(obs) == 2:
        return _vec(obs[0], 3), _vec(obs[1], 4)
    flat = _vec(obs, 7)
    return (flat[:3], flat[3:]) if flat is not None else (None, None)


def _goal(value):
    if not isinstance(value, dict):
        return None, None, None
    args = list(value.get('args') or [])
    kwargs = value.get('kwargs') if isinstance(value.get('kwargs'), dict) else {}
    pos = _vec(args[0], 3) if len(args) > 0 else _vec(kwargs.get('position'), 3)
    wxyz = _vec(args[1], 4) if len(args) > 1 else _vec(kwargs.get('quaternion_wxyz'), 4)
    xyzw = None if wxyz is None else [wxyz[1], wxyz[2], wxyz[3], wxyz[0]]
    obs = _payload(value)
    arr = _arr(obs)
    if arr is not None:
        available = bool(np.all(np.isfinite(arr.reshape(-1))))
    else:
        available = None if obs is None else False
    return pos, xyzw, available


def _fingers(value):
    arr = _arr(_payload(value))
    if arr is None or arr.size != 20:
        return None
    flat = arr.reshape(-1)
    if not bool(np.all(np.isfinite(flat))):
        return None
    low, high = FINGER_INDICES[ARM]
    return [float(flat[low]), float(flat[high])]


def prepare_inputs(context):
    context = context if isinstance(context, dict) else {}
    bindings = context.get('public_bindings')
    if not isinstance(bindings, dict):
        raise InputUnavailable('public bindings unavailable')

    def bound(role):
        item = bindings.get(role)
        return item if isinstance(item, dict) else {}

    goal_position, goal_quaternion, ik_available = _goal(bound('commanded_goal').get('context'))
    if goal_position is None:
        raise InputUnavailable('commanded solve_ik goal position unavailable')
    if goal_quaternion is None:
        raise InputUnavailable('commanded solve_ik goal quaternion unavailable')
    after_position, after_quaternion = _pose(context.get('observation'))
    if after_position is None:
        raise InputUnavailable('public measured TCP position unavailable')
    leg = {
        'commanded_position_m': goal_position,
        'commanded_quaternion_xyzw': goal_quaternion,
        'measured_after_position_m': after_position,
        'measured_after_quaternion_xyzw': after_quaternion,
        'finger_joint_angles_rad': _fingers(bound('finger_state').get('context')),
        'timestamp_s': None,
        'ik_target_available': ik_available,
        'gripper_command': 'unknown',
    }
    return {
        'legs': [leg],
        'position_tolerance_m': POSITION_TOLERANCE_M,
        'orientation_tolerance_rad': ORIENTATION_TOLERANCE_RAD,
        'arm': ARM,
    }
