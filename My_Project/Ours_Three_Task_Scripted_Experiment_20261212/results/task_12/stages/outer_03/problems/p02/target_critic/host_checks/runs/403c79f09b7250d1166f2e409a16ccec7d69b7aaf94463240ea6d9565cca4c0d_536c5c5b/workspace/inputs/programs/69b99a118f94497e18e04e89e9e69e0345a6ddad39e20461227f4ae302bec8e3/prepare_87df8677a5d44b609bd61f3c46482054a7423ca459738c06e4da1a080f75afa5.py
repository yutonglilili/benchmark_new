import numpy as np
from ours_public_api import InputUnavailable

OPEN_LIMIT_RAD = 0.044
CLOSED_LIMIT_RAD = 0.0
ARM_FINGER_INDICES = {0: (16, 17), 1: (18, 19)}


def _joint_array(observation):
    value = observation
    if isinstance(observation, dict):
        for key in ('joint_positions', 'positions', 'observation'):
            if key in observation:
                value = observation[key]
                break
        else:
            raise InputUnavailable('public joint telemetry unavailable')
    try:
        array = np.asarray(value, dtype=float)
    except (TypeError, ValueError):
        raise InputUnavailable('public joint telemetry is not numeric')
    if array.shape != (20,):
        raise InputUnavailable('public joint telemetry is not the 20D Lift2 state')
    return array


def _measured(array, index):
    value = float(array[index])
    return value if np.isfinite(value) else None


def prepare_inputs(context):
    context = context if isinstance(context, dict) else {}
    arm = context.get('arm', 0)
    if isinstance(arm, (bool, np.bool_)) or not isinstance(arm, (int, np.integer)):
        raise InputUnavailable('arm index must be the integer 0 or 1')
    arm = int(arm)
    if arm not in ARM_FINGER_INDICES:
        raise InputUnavailable('arm index outside the two Lift2 arms')
    if 'observation' not in context:
        raise InputUnavailable('public joint telemetry unavailable')
    array = _joint_array(context.get('observation'))
    first, second = ARM_FINGER_INDICES[arm]
    return {
        'arm': arm,
        'left_pad_angle_rad': _measured(array, first),
        'right_pad_angle_rad': _measured(array, second),
        'closed_limit_rad': CLOSED_LIMIT_RAD,
        'open_limit_rad': OPEN_LIMIT_RAD,
        'left_pad_contact': None,
        'right_pad_contact': None,
        'measurement_timestamp_s': None,
        'finger_telemetry_resolution_rad': None,
    }
