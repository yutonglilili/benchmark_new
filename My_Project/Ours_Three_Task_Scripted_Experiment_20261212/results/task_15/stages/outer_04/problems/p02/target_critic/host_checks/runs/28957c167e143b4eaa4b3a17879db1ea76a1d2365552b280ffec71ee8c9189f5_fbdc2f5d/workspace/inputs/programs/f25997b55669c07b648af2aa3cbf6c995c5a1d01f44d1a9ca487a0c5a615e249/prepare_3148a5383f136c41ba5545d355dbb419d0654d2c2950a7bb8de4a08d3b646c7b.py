import math

from ours_public_api import InputUnavailable

DEFAULT_BASE_TRANSLATION_MAX_M = 0.25
DEFAULT_MIN_INSET_DEPTH_M = 0.020


def _num(value):
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(out):
        return None
    return out


def _seq(value, length):
    if value is None:
        return None
    try:
        items = [float(value[index]) for index in range(length)]
    except (TypeError, ValueError, IndexError, KeyError):
        return None
    if not all(math.isfinite(item) for item in items):
        return None
    return items


def _pose_pair(value):
    try:
        position = _seq(value[0], 3)
        quaternion = _seq(value[1], 4)
    except (TypeError, IndexError, KeyError):
        return None
    if position is None or quaternion is None:
        return None
    if math.hypot(math.hypot(quaternion[0], quaternion[1]),
                  math.hypot(quaternion[2], quaternion[3])) < 1e-6:
        return None
    return position, quaternion


def _flag(value):
    if isinstance(value, bool):
        return value
    if value is None:
        return None
    if type(value).__name__ == 'bool_':
        try:
            return bool(value)
        except (TypeError, ValueError):
            return None
    return None


def _binding_observation(context, role):
    bindings = context.get('public_bindings')
    if not isinstance(bindings, dict):
        return None
    binding = bindings.get(role)
    if not isinstance(binding, dict) or binding.get('status') != 'available':
        return None
    payload = binding.get('context')
    if isinstance(payload, dict):
        return payload.get('observation') if 'observation' in payload else payload
    return payload


def _base_pose(observation):
    if not isinstance(observation, (list, tuple)) or len(observation) < 3:
        return None
    position = _seq(observation[0], 3)
    yaw = _num(observation[2])
    if position is None or yaw is None:
        return None
    return {'x': position[0], 'y': position[1], 'z': position[2], 'yaw_rad': yaw}


def _joint4(observation):
    values = _seq(observation, 20)
    if values is None:
        return None
    return values[3]


def _commanded_pose(args, observation):
    """(position, quaternion_xyzw, probe_status) from one public anchor."""
    if isinstance(args, (list, tuple)) and len(args) >= 2:
        world = _seq(args[0], 3)
        wxyz = _seq(args[1], 4)
        if world is not None and wxyz is not None:
            found = _seq(observation, 20) is not None
            return world, [wxyz[1], wxyz[2], wxyz[3], wxyz[0]], 'found' if found else 'unavailable'
    if isinstance(args, (list, tuple)) and len(args) >= 1:
        pose = _pose_pair(args[0])
        if pose is not None:
            if isinstance(observation, dict):
                reached = _flag(observation.get('pregrasp_reached'))
            else:
                reached = _flag(observation)
            if reached is True:
                status = 'found'
            elif reached is False:
                status = 'not_found'
            else:
                status = 'unavailable'
            return pose[0], pose[1], status
    return None, None, 'unavailable'


def prepare_inputs(context):
    if not isinstance(context, dict):
        raise InputUnavailable('public anchor context unavailable')
    position, quaternion, probe_status = _commanded_pose(
        context.get('args'), context.get('observation'))
    if position is None or quaternion is None:
        raise InputUnavailable('no commanded world-frame TCP pose at this public anchor')
    return {
        'target_position_world_m': position,
        'target_quaternion_xyzw': quaternion,
        'base': _base_pose(_binding_observation(context, 'base_pose')),
        'joint4_position_m': _joint4(_binding_observation(context, 'joints')),
        'payload_held': _flag(_binding_observation(context, 'payload')),
        'commanded_inset_depth_m': None,
        'correction_limits': {'base_translation_max_m': DEFAULT_BASE_TRANSLATION_MAX_M,
                              'min_inset_depth_m': DEFAULT_MIN_INSET_DEPTH_M},
        'pose_probe': {'status': probe_status,
                       'position_error_m': None,
                       'orientation_error_deg': None},
    }
