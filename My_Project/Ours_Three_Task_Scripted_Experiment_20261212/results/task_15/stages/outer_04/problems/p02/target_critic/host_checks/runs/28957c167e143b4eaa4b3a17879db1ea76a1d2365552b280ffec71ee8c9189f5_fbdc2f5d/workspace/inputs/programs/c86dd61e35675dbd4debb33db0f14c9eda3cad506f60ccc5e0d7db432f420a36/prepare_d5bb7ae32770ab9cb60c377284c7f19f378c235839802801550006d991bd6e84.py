from ours_public_api import InputUnavailable
import numpy as np


def _binding(context, role):
    container = context.get('public_bindings')
    if not isinstance(container, dict):
        return None
    value = container.get(role)
    return value if isinstance(value, dict) else None


def _observation(context, role):
    binding = _binding(context, role)
    if binding is None or binding.get('status') != 'available':
        return None
    ctx = binding.get('context')
    if isinstance(ctx, dict):
        if 'observation' in ctx:
            return ctx['observation']
        return ctx
    return ctx


def _points(value):
    if value is None:
        return None
    try:
        array = np.asarray(value, dtype=float)
    except (TypeError, ValueError):
        return None
    if array.ndim != 2 or array.shape[1] != 3 or array.shape[0] == 0:
        return None
    array = array[np.all(np.isfinite(array), axis=1)]
    if array.shape[0] == 0:
        return None
    return array


def _cloud(observation):
    if isinstance(observation, dict):
        for key in ('points', 'point_cloud', 'cloud', 'segmented_points'):
            if key in observation:
                return observation[key]
        return None
    if isinstance(observation, (list, tuple)) and len(observation) >= 4:
        return observation[3]
    return None


def _joints(observation):
    if isinstance(observation, dict):
        for key in ('observation', 'joint_positions', 'positions'):
            if key in observation:
                observation = observation[key]
                break
    try:
        array = np.asarray(observation, dtype=float).ravel()
    except (TypeError, ValueError):
        return None
    if array.size != 20 or not np.all(np.isfinite(array)):
        return None
    return array


def _base(observation):
    if observation is None:
        return None
    position = None
    yaw = None
    if isinstance(observation, dict):
        position = observation.get('position')
        yaw = observation.get('yaw', observation.get('yaw_rad'))
        if position is None:
            for key in ('base', 'base_pose', 'xyz'):
                if key in observation:
                    position = observation[key]
                    break
    elif isinstance(observation, (list, tuple)):
        if len(observation) >= 3:
            position, yaw = observation[0], observation[2]
        elif len(observation) == 1:
            position = observation[0]
    if position is None or yaw is None:
        return None
    try:
        xyz = np.asarray(position, dtype=float).ravel()
        yaw_value = float(np.asarray(yaw, dtype=float).ravel()[0])
    except (TypeError, ValueError, IndexError):
        return None
    if xyz.size != 3 or not np.all(np.isfinite(xyz)) or not np.isfinite(yaw_value):
        return None
    return {'x': float(xyz[0]), 'y': float(xyz[1]), 'z': float(xyz[2]), 'yaw_rad': yaw_value}


def prepare_inputs(context):
    if not isinstance(context, dict):
        raise InputUnavailable('public placement context unavailable')
    joints = _joints(context.get('observation'))
    if joints is None:
        raise InputUnavailable('finite 20D joint state unavailable at this anchor')
    destination = _points(_cloud(_observation(context, 'destination_cloud')))
    if destination is None:
        raise InputUnavailable('segmented destination cloud unavailable')
    base = _base(_observation(context, 'base_pose'))
    if base is None:
        raise InputUnavailable('world base pose unavailable')
    held = _points(_cloud(_observation(context, 'held_object_cloud')))
    return {
        'destination_cloud': destination.tolist(),
        'held_object_points': None if held is None else held.tolist(),
        'tcp_to_object_bottom_m': None,
        'base': base,
        'joint4_position_m': float(joints[3]),
        'approach_orientation_xyzw': None,
    }
