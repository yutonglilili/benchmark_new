import math

import numpy as np

from ours_public_api import InputUnavailable

MAX_SURFACE_POINTS = 2048


def _vector(value, size=None):
    try:
        array = np.asarray(value, dtype=float).reshape(-1)
    except (TypeError, ValueError) as exc:
        raise InputUnavailable('public value is not numeric') from exc
    if array.size == 0 or (size is not None and array.size != size):
        raise InputUnavailable('public value has an unexpected shape')
    if not np.isfinite(array).all():
        raise InputUnavailable('public value is not finite')
    return array


def _binding(context, role, required):
    bindings = context.get('public_bindings')
    if not isinstance(bindings, dict):
        bindings = {}
    entry = bindings.get(role)
    if not isinstance(entry, dict):
        if required:
            raise InputUnavailable('public binding %s is absent' % role)
        return None
    if entry.get('status') != 'available':
        if required:
            raise InputUnavailable('public binding %s is %s' % (role, entry.get('status')))
        return None
    bound = entry.get('context')
    return bound if isinstance(bound, dict) else None


def _observation(bound, role):
    if not isinstance(bound, dict):
        raise InputUnavailable('%s context is missing' % role)
    observation = bound.get('observation')
    if not isinstance(observation, (list, tuple)):
        raise InputUnavailable('%s observation is missing' % role)
    return observation


def prepare_inputs(context):
    observation = context.get('observation')
    if not isinstance(observation, (list, tuple)) or len(observation) < 2:
        raise InputUnavailable('anchor is not a get_current_eef_pose return')
    position = _vector(observation[0], 3)
    quat_xyzw = _vector(observation[1], 4)
    if float(np.max(np.abs(quat_xyzw))) == 0.0:
        raise InputUnavailable('anchor quaternion is degenerate')

    base_bound = _binding(context, 'base_pose', True)
    base_obs = _observation(base_bound, 'base_pose')
    if len(base_obs) < 3:
        raise InputUnavailable('base_pose observation is incomplete')
    base_position = _vector(base_obs[0], 3)
    yaw = float(_vector(base_obs[2])[0])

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

    points = []
    surface = _binding(context, 'furniture_surface', False)
    if surface is not None:
        try:
            surface_obs = _observation(surface, 'furniture_surface')
        except InputUnavailable:
            surface_obs = None
        if isinstance(surface_obs, (list, tuple)) and len(surface_obs) > 3 and surface_obs[3] is not None:
            try:
                cloud = np.asarray(surface_obs[3], dtype=float)
            except (TypeError, ValueError):
                cloud = None
            if cloud is not None and cloud.ndim == 2 and cloud.shape[1] == 3:
                cloud = cloud[np.isfinite(cloud).all(axis=1)]
                if len(cloud) > MAX_SURFACE_POINTS:
                    step = int(math.ceil(len(cloud) / float(MAX_SURFACE_POINTS)))
                    cloud = cloud[::step]
                points = [[float(p[0]), float(p[1]), float(p[2])] for p in cloud]

    return {
        'arm': int(arm),
        'base': {'x_m': x, 'y_m': y, 'z_m': z, 'yaw_rad': yaw},
        'tcp_target': {
            'position_m': [float(position[0]), float(position[1]), float(position[2])],
            'quaternion_wxyz': [float(quat_xyzw[3]), float(quat_xyzw[0]),
                                float(quat_xyzw[1]), float(quat_xyzw[2])],
        },
        'furniture_points_m': points,
    }
