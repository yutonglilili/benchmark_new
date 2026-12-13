import math

import numpy as np

from ours_public_api import InputUnavailable

JOINT_INDEX = {0: (16, 17), 1: (18, 19)}
CLOSED_LIMIT_RAD = 0.0
OPEN_LIMIT_RAD = 0.044
MIN_BAR_POINTS = 10
BAR_ELONGATION_MIN = 2.0
BAR_RADIUS_MIN_M = 0.001
BAR_RADIUS_MAX_M = 0.06


def _array(value, shape=None):
    try:
        array = np.asarray(value, dtype=float)
    except (TypeError, ValueError):
        return None
    if array.dtype.kind not in "fiu" or not np.isfinite(array).all():
        return None
    if shape is not None and array.shape != tuple(shape):
        return None
    return np.array(array, dtype=float, copy=True)


def _pose_pair(raw):
    if isinstance(raw, dict):
        position = _array(raw.get("position_m", raw.get("position")), (3,))
        quaternion = _array(raw.get("quaternion_xyzw", raw.get("quaternion")), (4,))
    elif isinstance(raw, (list, tuple)) and len(raw) >= 2:
        position = _array(raw[0], (3,))
        quaternion = _array(raw[1], (4,))
    else:
        return None, None
    if position is None or quaternion is None:
        return None, None
    norm = float(np.linalg.norm(quaternion))
    if not math.isfinite(norm) or norm == 0.0:
        return None, None
    return [float(v) for v in position], [float(v) for v in (quaternion / norm)]


def _joint_vector(raw):
    value = raw
    if isinstance(raw, dict):
        value = raw.get("observation", raw)
    return _array(value, (20,))


def _bound_context(context, role):
    if not isinstance(context, dict):
        return None
    bindings = context.get("public_bindings")
    if not isinstance(bindings, dict):
        return None
    binding = bindings.get(role)
    if not isinstance(binding, dict) or binding.get("status") != "available":
        return None
    inner = binding.get("context")
    return inner if isinstance(inner, dict) else None


def _bar_points(raw):
    if isinstance(raw, dict):
        return _array(raw.get("points"), None)
    if isinstance(raw, (list, tuple)):
        for item in raw:
            candidate = _array(item, None)
            if (candidate is not None and candidate.ndim == 2
                    and candidate.shape[1] == 3 and candidate.shape[0] >= MIN_BAR_POINTS):
                return candidate
    return None


def _bar_geometry(raw):
    points = _bar_points(raw)
    if points is None or points.shape[0] < MIN_BAR_POINTS:
        return None
    centre = points.mean(axis=0)
    centred = points - centre
    covariance = centred.T @ centred
    if not np.isfinite(covariance).all():
        return None
    values, vectors = np.linalg.eigh(covariance)
    if not np.isfinite(values).all():
        return None
    axis = np.asarray(vectors[:, -1], dtype=float)
    norm = float(np.linalg.norm(axis))
    if not math.isfinite(norm) or norm == 0.0:
        return None
    axis = axis / norm
    axial = centred @ axis
    perpendicular = centred - np.outer(axial, axis)
    radius = float(np.max(np.linalg.norm(perpendicular, axis=1)))
    length = float(np.max(axial) - np.min(axial))
    if not math.isfinite(radius) or not math.isfinite(length):
        return None
    if not (BAR_RADIUS_MIN_M <= radius <= BAR_RADIUS_MAX_M):
        return None
    if length < BAR_ELONGATION_MIN * 2.0 * radius:
        return None
    return {
        "center_m": [float(v) for v in centre],
        "axis_unit": [float(v) for v in axis],
        "radius_m": radius,
        "center_sigma_m": None,
        "radius_sigma_m": None,
        "track_id": None,
    }


def prepare_inputs(context):
    observation = context.get("observation") if isinstance(context, dict) else None
    position, quaternion = _pose_pair(observation)
    if position is None:
        raise InputUnavailable("get_current_eef_pose return is not a finite XYZ/XYZW pose")
    raw_arm = context.get("arm") if isinstance(context, dict) else None
    arm = raw_arm if (isinstance(raw_arm, int) and not isinstance(raw_arm, bool)
                      and raw_arm in JOINT_INDEX) else 0
    index_a, index_b = JOINT_INDEX[arm]
    angles = [None, None]
    fingers = _bound_context(context, "finger_state")
    if fingers is not None:
        joints = _joint_vector(fingers.get("observation"))
        if joints is not None:
            angles = [float(joints[index_a]), float(joints[index_b])]
    bar = _bound_context(context, "bar_view")
    sampled = {
        "pad_a_angle_rad": angles[0],
        "pad_b_angle_rad": angles[1],
        "pad_a_contact": None,
        "pad_b_contact": None,
        "tcp_position_m": position,
        "tcp_quaternion_xyzw": quaternion,
        "tcp_position_sigma_m": None,
        "timestamp_s": None,
        "bar_observation_time_s": None,
        "bar_observation": (_bar_geometry(bar.get("observation"))
                            if bar is not None else None),
    }
    return {
        "arm": arm,
        "pad_limits_rad": {
            "closed_rad": CLOSED_LIMIT_RAD,
            "open_rad": OPEN_LIMIT_RAD,
            "aperture_resolution_rad": None,
        },
        "pad_gap_calibration_m_per_rad": None,
        "commanded_pad_aperture_rad": None,
        "sampled": sampled,
        "previous": None,
    }
