import math

import numpy as np

_FIELDS = (
    "status",
    "refined_pose",
    "position_residual_m",
    "orientation_residual_rad",
    "wrist_offset_rad",
    "seat_depth_m",
    "nominal_solved",
)

_NULL_WHEN_BLOCKED = (
    "status",
    "refined_pose",
    "position_residual_m",
    "orientation_residual_rad",
    "wrist_offset_rad",
    "seat_depth_m",
)

_DEFAULTS = {
    "position_m": 0.020,
    "orientation_rad": 0.20944,
    "roll_rad": 0.34907,
    "pitch_rad": 0.55851,
    "yaw_rad": 0.08727,
    "seat_depth_m": 0.020,
}


def _vector(value, size):
    """Finite float vector of exactly `size` entries, else None."""
    if value is None or isinstance(value, (str, bytes, dict)):
        return None
    try:
        array = np.asarray(value, dtype=float).reshape(-1)
    except (TypeError, ValueError):
        return None
    if array.size != size:
        return None
    if not bool(np.all(np.isfinite(array))):
        return None
    return array


def _unit(value):
    quat = _vector(value, 4)
    if quat is None:
        return None
    norm = float(np.linalg.norm(quat))
    if not math.isfinite(norm) or norm <= 1e-12:
        return None
    return quat / norm


def _pose(value):
    if not isinstance(value, dict):
        return None
    position = _vector(value.get("position_m"), 3)
    echoed = _vector(value.get("quaternion_wxyz"), 4)
    quat = _unit(value.get("quaternion_wxyz"))
    if position is None or echoed is None or quat is None:
        return None
    if float(echoed[0]) < 0.0:
        echoed = -echoed
    arm = value.get("arm")
    return {"position_m": position, "echoed": echoed, "quat": quat, "arm": arm}


def _rotation(quat):
    """R(q) for a WXYZ quaternion: columns are the TCP-local axes in world."""
    w, x, y, z = (float(component) for component in quat)
    matrix = np.empty((3, 3), dtype=float)
    matrix[0, 0] = 1.0 - 2.0 * (y * y + z * z)
    matrix[0, 1] = 2.0 * (x * y - w * z)
    matrix[0, 2] = 2.0 * (x * z + w * y)
    matrix[1, 0] = 2.0 * (x * y + w * z)
    matrix[1, 1] = 1.0 - 2.0 * (x * x + z * z)
    matrix[1, 2] = 2.0 * (y * z - w * x)
    matrix[2, 0] = 2.0 * (x * z - w * y)
    matrix[2, 1] = 2.0 * (y * z + w * x)
    matrix[2, 2] = 1.0 - 2.0 * (x * x + y * y)
    return matrix


def _quat_of_rotation(matrix):
    """Shepperd extraction, returned as WXYZ with w >= 0; None when degenerate."""
    trace = float(matrix[0, 0] + matrix[1, 1] + matrix[2, 2])
    if trace > 0.0:
        scale = 2.0 * math.sqrt(max(trace + 1.0, 0.0))
        if scale <= 1e-12:
            return None
        quat = [0.25 * scale,
                (matrix[2, 1] - matrix[1, 2]) / scale,
                (matrix[0, 2] - matrix[2, 0]) / scale,
                (matrix[1, 0] - matrix[0, 1]) / scale]
    elif matrix[0, 0] >= matrix[1, 1] and matrix[0, 0] >= matrix[2, 2]:
        scale = 2.0 * math.sqrt(max(1.0 + matrix[0, 0] - matrix[1, 1] - matrix[2, 2], 0.0))
        if scale <= 1e-12:
            return None
        quat = [(matrix[2, 1] - matrix[1, 2]) / scale,
                0.25 * scale,
                (matrix[0, 1] + matrix[1, 0]) / scale,
                (matrix[0, 2] + matrix[2, 0]) / scale]
    elif matrix[1, 1] >= matrix[2, 2]:
        scale = 2.0 * math.sqrt(max(1.0 + matrix[1, 1] - matrix[0, 0] - matrix[2, 2], 0.0))
        if scale <= 1e-12:
            return None
        quat = [(matrix[0, 2] - matrix[2, 0]) / scale,
                (matrix[0, 1] + matrix[1, 0]) / scale,
                0.25 * scale,
                (matrix[1, 2] + matrix[2, 1]) / scale]
    else:
        scale = 2.0 * math.sqrt(max(1.0 + matrix[2, 2] - matrix[0, 0] - matrix[1, 1], 0.0))
        if scale <= 1e-12:
            return None
        quat = [(matrix[1, 0] - matrix[0, 1]) / scale,
                (matrix[0, 2] + matrix[2, 0]) / scale,
                (matrix[1, 2] + matrix[2, 1]) / scale,
                0.25 * scale]
    norm = math.sqrt(sum(component * component for component in quat))
    if norm <= 1e-12:
        return None
    sign = 1.0 if quat[0] >= 0.0 else -1.0
    return [sign * component / norm for component in quat]


def _rotvec(quat):
    """axis*angle of a WXYZ quaternion, angle in [0, pi] after the w>=0 canonical form."""
    if quat is None:
        return None
    w = float(quat[0])
    vector = np.asarray(quat[1:4], dtype=float)
    sine = float(np.linalg.norm(vector))
    if sine <= 1e-12:
        return np.zeros(3, dtype=float)
    angle = 2.0 * math.atan2(sine, w)
    return vector * (angle / sine)


def _solved(target):
    if target is None or isinstance(target, (str, bytes, dict)):
        return None
    if _vector(target, 20) is None:
        return None
    return True


def _arms_agree(left, right):
    try:
        first = float(left)
        second = float(right)
    except (TypeError, ValueError):
        return True
    if not (math.isfinite(first) and math.isfinite(second)):
        return True
    return abs(first - second) <= 1e-9


def _threshold(limits, key):
    try:
        value = float(limits.get(key))
    except (TypeError, ValueError):
        return _DEFAULTS[key]
    if not math.isfinite(value) or value < 0.0:
        return _DEFAULTS[key]
    return value


def run(inputs):
    data = inputs if isinstance(inputs, dict) else {}
    limits = data.get("limits")
    if not isinstance(limits, dict):
        limits = {}

    reasons = dict((field, None) for field in _FIELDS)
    nominal_solved = _solved(data.get("requested_joint_target"))
    if nominal_solved is None:
        reasons["nominal_solved"] = "target_unavailable"

    output = {
        "status": None,
        "nominal_solved": nominal_solved,
        "refined_pose": None,
        "position_residual_m": None,
        "orientation_residual_rad": None,
        "wrist_offset_rad": None,
        "seat_depth_m": None,
        "unavailable_reason": None,
    }

    requested = _pose(data.get("requested_pose"))
    measured = _pose(data.get("measured_pose"))

    block = None
    if requested is None or measured is None:
        block = "pose_unavailable"
    elif not _arms_agree(requested["arm"], measured["arm"]):
        block = "arm_mismatch"
    if block is None:
        returned = _quat_of_rotation(
            _rotation(requested["quat"]).T @ _rotation(measured["quat"])
        )
        if returned is None:
            block = "pose_unavailable"
    if block is not None:
        for field in _NULL_WHEN_BLOCKED:
            reasons[field] = block
        output["unavailable_reason"] = reasons
        return output

    frame = _rotation(requested["quat"])
    e1 = frame[:, 0]
    e2 = frame[:, 1]
    e3 = frame[:, 2]
    delta = measured["position_m"] - requested["position_m"]
    rot = _rotvec(returned)

    position_residual = float(np.linalg.norm(delta))
    orientation_residual = float(np.linalg.norm(rot))
    seat_depth = float(delta @ e1)
    roll = float(rot @ e1)
    pitch = float(rot @ e2)
    yaw = float(rot @ e3)

    positioned = position_residual <= _threshold(limits, "position_m")
    if positioned and orientation_residual <= _threshold(limits, "orientation_rad"):
        status = "nominal_feasible"
    elif (positioned
          and abs(roll) <= _threshold(limits, "roll_rad")
          and abs(pitch) <= _threshold(limits, "pitch_rad")
          and abs(yaw) <= _threshold(limits, "yaw_rad")
          and abs(seat_depth) <= _threshold(limits, "seat_depth_m")):
        status = "refined_feasible"
    else:
        status = "infeasible_within_cone"

    output["status"] = status
    output["position_residual_m"] = position_residual
    output["orientation_residual_rad"] = orientation_residual
    output["wrist_offset_rad"] = {
        "roll_rad": roll,
        "pitch_rad": pitch,
        "yaw_rad": yaw,
    }
    output["seat_depth_m"] = seat_depth

    if status == "infeasible_within_cone":
        reasons["refined_pose"] = "no_admissible_pose"
    else:
        output["refined_pose"] = {
            "position_m": [float(value) for value in measured["position_m"]],
            "quaternion_wxyz": [float(value) for value in measured["echoed"]],
        }

    if any(reason is not None for reason in reasons.values()):
        output["unavailable_reason"] = dict(reasons)
    return output
