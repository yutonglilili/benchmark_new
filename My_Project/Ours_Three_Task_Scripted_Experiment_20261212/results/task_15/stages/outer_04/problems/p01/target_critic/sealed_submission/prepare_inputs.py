import numpy as np

from ours_public_api import InputUnavailable

FORMAL_COMMANDED_LIFT_M = 0.10


def _vec(value, size):
    if value is None:
        return None
    try:
        arr = np.asarray(value, dtype=float).reshape(-1)
    except (TypeError, ValueError):
        return None
    if arr.size != size or not bool(np.all(np.isfinite(arr))):
        return None
    return [float(v) for v in arr]


def _aligned(value):
    if not isinstance(value, (list, tuple)) or len(value) < 2:
        return None
    pregrasp, grasp = value[0], value[1]
    if not isinstance(pregrasp, (list, tuple)) or not isinstance(grasp, (list, tuple)):
        return None
    if len(pregrasp) == 0 or len(grasp) == 0:
        return None
    return pregrasp, grasp


def _pose(item):
    try:
        position = _vec(item[0], 3)
        quaternion = _vec(item[1], 4)
    except (TypeError, IndexError, KeyError):
        return None, None
    return position, quaternion


def _cloud(context):
    bindings = context.get('public_bindings')
    if not isinstance(bindings, dict):
        return None
    entry = bindings.get('object')
    if not isinstance(entry, dict) or entry.get('status') != 'available':
        return None
    payload = entry.get('context')
    observation = payload.get('observation') if isinstance(payload, dict) else None
    if not isinstance(observation, (list, tuple)) or len(observation) < 4:
        return None
    raw = observation[3]
    if raw is None:
        return None
    try:
        points = np.asarray(raw, dtype=float)
    except (TypeError, ValueError):
        return None
    if points.ndim != 2 or points.shape[1] < 3:
        return None
    points = points[:, :3]
    points = points[np.all(np.isfinite(points), axis=1)]
    if points.shape[0] == 0:
        return None
    return [[float(v) for v in row] for row in points]


def prepare_inputs(context):
    if not isinstance(context, dict):
        raise InputUnavailable('public anchor context unavailable')
    lists = _aligned(context.get('observation'))
    if lists is None:
        raise InputUnavailable('no aligned pregrasp/grasp candidate lists at this anchor')
    pregrasp_list, grasp_list = lists
    count = min(len(pregrasp_list), len(grasp_list))
    if count <= 0:
        raise InputUnavailable('aligned candidate lists are empty')
    candidates = []
    usable = 0
    for index in range(count):
        pregrasp_position, pregrasp_quaternion = _pose(pregrasp_list[index])
        grasp_position, grasp_quaternion = _pose(grasp_list[index])
        if grasp_position is not None:
            usable += 1
        candidates.append({'index': int(index),
                           'pregrasp_position': pregrasp_position,
                           'pregrasp_quaternion_xyzw': pregrasp_quaternion,
                           'grasp_position': grasp_position,
                           'grasp_quaternion_xyzw': grasp_quaternion})
    if usable == 0:
        raise InputUnavailable('no candidate carries a finite grasp TCP position')
    return {'candidates': candidates,
            'object_points': _cloud(context),
            'commanded_lift_m': FORMAL_COMMANDED_LIFT_M}
