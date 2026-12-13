import math

import numpy as np

from ours_public_api import InputUnavailable

JOINT_INDEX = {0: (16, 17), 1: (18, 19)}
CLOSED_LIMIT_RAD = 0.0
OPEN_LIMIT_RAD = 0.044
BAR_RADIUS_MIN_M = 0.001
BAR_RADIUS_MAX_M = 0.06
MIN_BAR_POINTS = 10
BAR_ELONGATION_MIN = 2.0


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


def _joint_vector(observation):
    value = observation
    if isinstance(observation, dict):
        value = None
        for key in ("joint_positions", "positions", "value", "observation"):
            if key in observation:
                value = observation[key]
                break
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


def _pose_fields(raw):
    position = None
    quaternion = None
    if isinstance(raw, dict):
        position = _array(raw.get("position_m", raw.get("position")), (3,))
        quaternion = _array(raw.get("quaternion_xyzw", raw.get("quaternion")), (4,))
    elif isinstance(raw, (list, tuple)) and len(raw) >= 2:
        position = _array(raw[0], (3,))
        quaternion = _array(raw[1], (4,))
    if position is None or quaternion is None:
        return None, None
    norm = float(math.hypot(*[float(v) for v in quaternion]))
    if not math.isfinite(norm) or norm == 0.0:
        return None, None
    return [float(v) for v in position], [float(v) / norm for v in quaternion]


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


def _object_name(raw):
    if not isinstance(raw, dict):
        return None
    for container in (raw.get("kwargs"), raw):
        if isinstance(container, dict):
            name = container.get("object_name")
            if isinstance(name, str) and name.strip():
                return name.strip()
    args = raw.get("args")
    if isinstance(args, (list, tuple)) and args:
        first = args[0]
        if isinstance(first, str) and first.strip():
            return first.strip()
    return None


def _bar_observation(raw):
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
    norm = float(math.hypot(*[float(v) for v in axis]))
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
    name = _object_name(raw)
    track_id = ("get_object_pose:" + name) if name else None
    return {
        "center_m": [float(v) for v in centre],
        "axis_unit": [float(v) for v in axis],
        "radius_m": radius,
        "track_id": track_id,
        "observed_at_s": None,
    }


def _sample(angles, pose_raw, bar, timestamp):
    position, quaternion = _pose_fields(pose_raw)
    return {
        "pad_a_angle_rad": float(angles[0]) if angles is not None else None,
        "pad_b_angle_rad": float(angles[1]) if angles is not None else None,
        "pad_a_contact": None,
        "pad_b_contact": None,
        "tcp_position_m": position,
        "tcp_quaternion_xyzw": quaternion,
        "timestamp_s": timestamp,
        "bar_observation": bar,
    }


def prepare_inputs(context):
    observation = context.get("observation") if isinstance(context, dict) else None
    joints = _joint_vector(observation)
    if joints is None:
        raise InputUnavailable("get_current_joint_positions return is not a finite 20-vector")
    raw_arm = context.get("arm") if isinstance(context, dict) else None
    arm = raw_arm if (isinstance(raw_arm, int) and not isinstance(raw_arm, bool)
                      and raw_arm in JOINT_INDEX) else 0
    index_a, index_b = JOINT_INDEX[arm]
    angles = [float(joints[index_a]), float(joints[index_b])]

    previous = None
    previous_pads = _bound_context(context, "previous_finger_state")
    if previous_pads is not None:
        previous_joints = _joint_vector(previous_pads.get("observation"))
        if previous_joints is not None:
            previous = _sample([float(previous_joints[index_a]),
                                float(previous_joints[index_b])], None, None, None)

    tcp = _bound_context(context, "tcp_pose")
    bar = _bound_context(context, "bar_view")
    sampled = _sample(
        angles,
        tcp.get("observation") if tcp is not None else None,
        _bar_observation(bar.get("observation")) if bar is not None else None,
        None,
    )
    return {
        "arm": arm,
        "commanded_aperture_rad": None,
        "pad_limits_rad": {
            "closed_rad": CLOSED_LIMIT_RAD,
            "open_rad": OPEN_LIMIT_RAD,
            "aperture_resolution_rad": None,
        },
        "pad_gap_calibration_m_per_rad": None,
        "sampled": sampled,
        "previous": previous,
    }
