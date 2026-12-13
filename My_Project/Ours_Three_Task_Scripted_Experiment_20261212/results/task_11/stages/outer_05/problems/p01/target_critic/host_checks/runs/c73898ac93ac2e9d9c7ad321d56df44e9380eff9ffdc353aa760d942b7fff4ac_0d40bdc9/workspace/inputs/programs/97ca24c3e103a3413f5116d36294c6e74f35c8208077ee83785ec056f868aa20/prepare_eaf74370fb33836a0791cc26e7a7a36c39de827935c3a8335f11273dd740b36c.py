import math

import numpy as np

from ours_public_api import InputUnavailable

MAX_POINTS = 2048


def _vec(value, size=None):
    try:
        array = np.asarray(value, dtype=float).reshape(-1)
    except (TypeError, ValueError) as exc:
        raise InputUnavailable('public value is not numeric') from exc
    if array.size == 0 or (size is not None and array.size != size):
        raise InputUnavailable('public value has an unexpected shape')
    if not np.isfinite(array).all():
        raise InputUnavailable('public value is not finite')
    return array


def _bound(context, role):
    bindings = context.get('public_bindings')
    entry = bindings.get(role) if isinstance(bindings, dict) else None
    if not isinstance(entry, dict) or entry.get('status') != 'available':
        return None
    bound = entry.get('context')
    return bound if isinstance(bound, dict) else None


def _cloud(bound):
    observation = bound.get('observation')
    if not isinstance(observation, (list, tuple)) or len(observation) < 4:
        return []
    if observation[3] is None:
        return []
    try:
        cloud = np.asarray(observation[3], dtype=float)
    except (TypeError, ValueError):
        return []
    if cloud.ndim != 2 or cloud.shape[1] != 3:
        return []
    cloud = cloud[np.isfinite(cloud).all(axis=1)]
    if len(cloud) == 0:
        return []
    if len(cloud) > MAX_POINTS:
        step = int(math.ceil(len(cloud) / float(MAX_POINTS)))
        cloud = cloud[::step]
    return [[float(p[0]), float(p[1]), float(p[2])] for p in cloud]


def prepare_inputs(context):
    observation = context.get('observation')
    if not isinstance(observation, (list, tuple)) or len(observation) < 2:
        raise InputUnavailable('anchor is not a get_current_eef_pose return')
    position = _vec(observation[0], 3)
    quat_xyzw = _vec(observation[1], 4)
    if float(np.max(np.abs(quat_xyzw))) == 0.0:
        raise InputUnavailable('anchor quaternion is degenerate')

    base_bound = _bound(context, 'base_pose')
    if base_bound is None:
        raise InputUnavailable('public base pose unavailable at this anchor')
    base_obs = base_bound.get('observation')
    if not isinstance(base_obs, (list, tuple)) or len(base_obs) < 3:
        raise InputUnavailable('base pose observation is incomplete')
    base_position = _vec(base_obs[0], 3)
    yaw = float(_vec(base_obs[2])[0])

    x, y, z = (float(base_position[i]) for i in range(3))
    tx, ty = float(position[0]), float(position[1])

    args = context.get('args')
    kwargs = context.get('kwargs')
    arm = None
    if isinstance(args, (list, tuple)) and len(args) > 0:
        try:
            arm = int(args[0])
        except (TypeError, ValueError):
            arm = None
    if arm is None and isinstance(kwargs, dict) and 'arm' in kwargs:
        try:
            arm = int(kwargs['arm'])
        except (TypeError, ValueError):
            arm = None
    if arm not in (0, 1):
        lateral = -(tx - x) * math.sin(yaw) + (ty - y) * math.cos(yaw)
        arm = 0 if lateral >= 0.0 else 1

    surface = _bound(context, 'furniture_surface')
    points = _cloud(surface) if surface is not None else []

    return {
        'arm': int(arm),
        'base': {'x_m': x, 'y_m': y, 'z_m': z, 'yaw_rad': yaw},
        'tcp_target': {
            'position_m': [tx, ty, float(position[2])],
            'quaternion_wxyz': [float(quat_xyzw[3]), float(quat_xyzw[0]),
                                float(quat_xyzw[1]), float(quat_xyzw[2])],
        },
        'furniture_points_m': points,
    }
