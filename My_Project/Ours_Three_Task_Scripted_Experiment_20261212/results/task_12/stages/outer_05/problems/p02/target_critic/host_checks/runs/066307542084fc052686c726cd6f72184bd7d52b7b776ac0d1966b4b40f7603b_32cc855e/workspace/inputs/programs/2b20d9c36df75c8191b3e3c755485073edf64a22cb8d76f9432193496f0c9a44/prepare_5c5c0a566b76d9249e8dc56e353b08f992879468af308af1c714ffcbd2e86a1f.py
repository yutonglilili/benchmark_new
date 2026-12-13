import numpy as np
from ours_public_api import InputUnavailable

OPEN_LIMIT_RAD = 0.044
CLOSED_LIMIT_RAD = 0.0
ARM_FINGER_INDICES = {0: (16, 17), 1: (18, 19)}
STATUSES = ('available', 'missing', 'too_old', 'invalidated', 'order_unavailable')
MIN_BAR_POINTS = 10
BAR_RADIUS_MIN_M = 0.002
BAR_RADIUS_MAX_M = 0.060
MIN_SOLID_RATIO = 0.05
MIN_ELONGATION = 2.0
MAX_CLOUD_POINTS = 400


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


def _cloud_points(observation):
    # Finite (N,3) world points of one get_object_pose return, or None.
    value = None
    if isinstance(observation, dict):
        value = observation.get('points')
    elif isinstance(observation, (tuple, list)) and len(observation) >= 4:
        value = observation[3]
    if value is None:
        return None
    try:
        points = np.asarray(value, dtype=float)
    except (TypeError, ValueError):
        return None
    if points.ndim != 2 or points.shape[1] != 3:
        return None
    points = points[np.isfinite(points).all(axis=1)]
    if points.shape[0] < MIN_BAR_POINTS:
        return None
    if points.shape[0] > MAX_CLOUD_POINTS:
        step = int(np.ceil(points.shape[0] / float(MAX_CLOUD_POINTS)))
        points = points[::step]
    return points


def _bar_geometry(points):
    # One cloud -> (centre, axis, radius, radius sigma) or four Nones.
    if points is None or points.shape[0] < MIN_BAR_POINTS:
        return None, None, None, None
    count = points.shape[0]
    centre = points.mean(axis=0)
    delta = points - centre
    covariance = delta.T @ delta / float(count - 1)
    values, vectors = np.linalg.eigh(covariance)
    l0, l1, l2 = (float(v) for v in values)
    if not (l1 > 0.0 and l2 / l1 >= MIN_ELONGATION and l0 / l1 >= MIN_SOLID_RATIO):
        return None, None, None, None
    axis = np.asarray(vectors[:, 2], float)
    order = np.argsort(-np.abs(axis), kind='stable')
    if float(axis[order[0]]) < 0.0:
        axis = -axis
    off_axis = delta - np.outer(delta @ axis, axis)
    radius = float(np.max(np.linalg.norm(off_axis, axis=1)))
    if not (np.isfinite(radius) and BAR_RADIUS_MIN_M <= radius <= BAR_RADIUS_MAX_M):
        return None, None, None, None
    squared = np.einsum('ij,ij->i', delta, delta)
    distance2 = squared[:, None] + squared[None, :] - 2.0 * (delta @ delta.T)
    np.fill_diagonal(distance2, np.inf)
    spacing = float(np.median(np.sqrt(np.maximum(distance2.min(axis=1), 0.0))))
    if not (np.isfinite(spacing) and spacing > 0.0):
        return None, None, None, None
    return ([float(v) for v in centre], [float(v) for v in axis], radius, spacing / 2.0)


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

    bindings = context.get('public_bindings')
    binding = bindings.get('handle_bar') if isinstance(bindings, dict) else None
    binding = binding if isinstance(binding, dict) else {}
    status = binding.get('status')
    if status not in STATUSES:
        status = 'missing'
    gap_calls = binding.get('public_call_gap')
    if isinstance(gap_calls, (bool, np.bool_)) or not isinstance(gap_calls, (int, np.integer)) or int(gap_calls) < 0:
        gap_calls = None
    else:
        gap_calls = int(gap_calls)

    centre = None
    axis = None
    radius = None
    radius_sigma = None
    if status == 'available':
        bound = binding.get('context')
        observation = bound.get('observation') if isinstance(bound, dict) else None
        centre, axis, radius, radius_sigma = _bar_geometry(_cloud_points(observation))

    # The public Lift2 API exposes the 0.044 rad stroke but no measured
    # (angle, metre gap) pairs and no per-pad contact channel, so no jaw
    # calibration can be declared here and pad_gap_m correctly stays null with
    # gripper_calibration_not_public instead of a guessed conversion.
    return {
        'arm': arm,
        'left_pad_angle_rad': _measured(array, first),
        'right_pad_angle_rad': _measured(array, second),
        'closed_limit_rad': CLOSED_LIMIT_RAD,
        'open_limit_rad': OPEN_LIMIT_RAD,
        'finger_telemetry_resolution_rad': None,
        'measurement_timestamp_s': None,
        'handle_center_m': centre,
        'bar_axis_unit': axis,
        'bar_radius_m': radius,
        'bar_radius_sigma_m': radius_sigma,
        'bar_observation_gap_calls': gap_calls,
        'bar_observation_status': status,
        'bar_track_id': None,
        'expected_bar_track_id': None,
        'calibration_id': None,
        'calibration_timestamp_s': None,
        'calibration_samples_rad_m': None,
        'commanded_total_aperture_rad': None,
    }
