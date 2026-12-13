import math

import numpy as np

from ours_public_api import InputUnavailable

JOINT4_INDEX = 3
JOINT4_BOUNDS_M = (0.0, 0.46)
POSTGRASP_LIFT_M = 0.10
JOINT4_MARGIN_TOL_M = 1e-6
JOINT_COUNT = 20


def _vec(value, size):
    if value is None:
        return None
    try:
        arr = np.asarray(value, dtype=float).reshape(-1)
    except (TypeError, ValueError):
        return None
    if arr.size != size or not np.all(np.isfinite(arr)):
        return None
    return [float(x) for x in arr]


def _pose(value):
    if not isinstance(value, (tuple, list)) or len(value) != 2:
        return None
    position = _vec(value[0], 3)
    quaternion = _vec(value[1], 4)
    if position is None or quaternion is None:
        return None
    norm = math.sqrt(sum(q * q for q in quaternion))
    if not math.isfinite(norm) or norm <= 0.0:
        return None
    return {'position_m': position, 'quaternion_xyzw': quaternion}


def _obs(binding):
    if not isinstance(binding, dict) or binding.get('status') != 'available':
        return None
    ctx = binding.get('context')
    if isinstance(ctx, dict):
        return ctx.get('observation')
    return ctx


def _pair_lists(value):
    if isinstance(value, np.ndarray) and value.dtype == object:
        value = list(value)
    if not isinstance(value, (tuple, list)) or len(value) < 2:
        return None
    first, second = value[0], value[1]
    if not isinstance(first, (tuple, list)) or not isinstance(second, (tuple, list)):
        return None
    if len(first) == 0 or len(second) == 0:
        return None
    return first, second


def prepare_inputs(context):
    if not isinstance(context, dict):
        raise InputUnavailable('public context unavailable')
    joints = _vec(context.get('observation'), JOINT_COUNT)
    bindings = context.get('public_bindings')
    if not isinstance(bindings, dict):
        bindings = {}

    lists = _pair_lists(_obs(bindings.get('candidates')))
    if lists is None:
        raise InputUnavailable('no aligned pregrasp/grasp candidate lists in the public context')
    pregrasp_list, grasp_list = lists
    candidates = []
    for index in range(min(len(pregrasp_list), len(grasp_list))):
        candidates.append({
            'candidate_index': int(index),
            'pregrasp': _pose(pregrasp_list[index]),
            'grasp': _pose(grasp_list[index]),
        })
    if not candidates:
        raise InputUnavailable('aligned pregrasp/grasp candidate lists are empty')

    return {
        'candidates': candidates,
        'joints_20d': joints,
        'current_tcp': _pose(_obs(bindings.get('tcp'))),
        'joint4_index': JOINT4_INDEX,
        'joint4_bounds_m': [float(v) for v in JOINT4_BOUNDS_M],
        'postgrasp_lift_m': POSTGRASP_LIFT_M,
        'joint4_margin_tolerance_m': JOINT4_MARGIN_TOL_M,
    }
