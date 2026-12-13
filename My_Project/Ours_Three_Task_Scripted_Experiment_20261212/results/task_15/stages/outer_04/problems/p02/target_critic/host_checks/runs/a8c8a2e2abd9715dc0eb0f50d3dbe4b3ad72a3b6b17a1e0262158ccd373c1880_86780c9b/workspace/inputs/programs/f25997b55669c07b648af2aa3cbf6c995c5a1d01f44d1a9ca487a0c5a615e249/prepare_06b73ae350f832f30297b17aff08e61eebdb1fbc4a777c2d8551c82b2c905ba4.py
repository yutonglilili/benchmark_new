import math

import numpy as np

from ours_public_api import InputUnavailable

COMMANDED_LIFT_M = 0.10
JOINT4_INDEX = 3
JOINT4_BOUNDS_M = [0.0, 0.46]
CONTACT_MODES = ('none', 'unilateral', 'bilateral', 'unknown')
ATTEMPT_KEYS = ('pregrasp_reached', 'grasp_reached', 'contact_mode_at_grasp',
                'contact_mode_after_lift', 'object_retained')


def _finite(value):
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if math.isfinite(out) else None


def _vec(value, size):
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
    return {'position_m': position, 'quaternion_xyzw': quaternion}


def _flag(value):
    return value if isinstance(value, bool) else None


def _mode(value):
    return value if isinstance(value, str) and value in CONTACT_MODES else None


def _points(value):
    try:
        arr = np.asarray(value, dtype=float)
    except (TypeError, ValueError):
        return []
    if arr.ndim != 2 or arr.shape[1] != 3:
        return []
    arr = arr[np.all(np.isfinite(arr), axis=1)]
    return [[float(x) for x in row] for row in arr]


def _bound(context, role):
    bindings = context.get('public_bindings')
    if not isinstance(bindings, dict):
        return None
    entry = bindings.get(role)
    if not isinstance(entry, dict) or entry.get('status') != 'available':
        return None
    return entry.get('context')


def prepare_inputs(context):
    observation = context.get('observation')
    if not isinstance(observation, dict):
        raise InputUnavailable('public grasp_object return unavailable')
    attempt = {}
    seen = 0
    for key in ATTEMPT_KEYS:
        raw = observation.get(key)
        if raw is not None:
            seen += 1
        if key.startswith('contact_mode'):
            attempt[key] = _mode(raw)
        else:
            attempt[key] = _flag(raw)
    if seen == 0:
        raise InputUnavailable('recorded grasp attempt state unavailable')
    phase = observation.get('failure_phase')
    attempt['failure_phase'] = phase if isinstance(phase, str) else None

    args = context.get('args')
    if not isinstance(args, (tuple, list)):
        args = ()
    kwargs = context.get('kwargs')
    if not isinstance(kwargs, dict):
        kwargs = {}
    if len(args) >= 2:
        pregrasp = _pose(args[0])
        grasp = _pose(args[1])
    else:
        pregrasp = _pose(kwargs.get('pregrasp_pose'))
        grasp = _pose(kwargs.get('grasp_pose'))

    tcp = _pose(_bound(context, 'tcp'))

    state = None
    joints = _bound(context, 'joints')
    if joints is not None:
        try:
            state = np.asarray(joints, dtype=float).reshape(-1)
        except (TypeError, ValueError):
            state = None
    travel = None
    if state is not None and state.size > JOINT4_INDEX:
        position = _finite(state[JOINT4_INDEX])
        if position is not None:
            travel = float(JOINT4_BOUNDS_M[1]) - position

    points = []
    cloud = _bound(context, 'object')
    if isinstance(cloud, (tuple, list)) and len(cloud) > 3:
        points = _points(cloud[3])

    return {
        'attempt': attempt,
        'candidate': {
            'pregrasp_pose': pregrasp,
            'grasp_pose': grasp,
            'grip_width_m': None,
        },
        'candidate_index': None,
        'commanded_lift_m': COMMANDED_LIFT_M,
        'current_tcp': tcp,
        'joint4_travel_remaining_m': travel,
        'joint4_bounds_m': list(JOINT4_BOUNDS_M),
        'object_points_m': points,
        'calibration': [],
    }
