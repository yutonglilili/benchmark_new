import math
import numbers

import numpy as np

SLACK_M = 0.020
LIMIT_FALLBACK = (
    ("position", "position_m", 0.020),
    ("seat_depth", "seat_depth_m", 0.020),
    ("orientation", "orientation_rad", 0.20944),
    ("roll", "roll_rad", 0.34907),
    ("pitch", "pitch_rad", 0.55851),
    ("yaw", "yaw_rad", 0.08727),
)
TERM_NAMES = ("position", "seat_depth", "orientation", "roll", "pitch", "yaw")
AXIS_NAMES = ("roll", "pitch", "yaw")
JOINT_KEYS = ("nominal_solved", "joint_target", "joint_target_source")
POSE_REASON_KEYS = (
    "status",
    "refined_pose",
    "refined_target",
    "position_residual_m",
    "orientation_residual_rad",
    "wrist_offset_rad",
    "seat_depth_m",
    "achievable_position_residual_m",
    "achievable_orientation_residual_rad",
    "target_shift_m",
    "target_shift_rad",
    "terms",
    "limiting_term",
    "limiting_margin",
    "action",
    "reposition_delta_world_m",
)
REASON_KEYS = (
    "status",
    "nominal_solved",
    "joint_target",
    "joint_target_source",
    "refined_pose",
    "refined_target",
    "position_residual_m",
    "orientation_residual_rad",
    "wrist_offset_rad",
    "seat_depth_m",
    "achievable_position_residual_m",
    "achievable_orientation_residual_rad",
    "target_shift_m",
    "target_shift_rad",
    "terms",
    "limiting_term",
    "limiting_margin",
    "action",
    "reposition_delta_world_m",
)


def _skeleton():
    return {
        "status": None,
        "nominal_solved": None,
        "joint_target": None,
        "joint_target_source": None,
        "refined_pose": None,
        "refined_target": None,
        "position_residual_m": None,
        "orientation_residual_rad": None,
        "wrist_offset_rad": None,
        "seat_depth_m": None,
        "achievable_position_residual_m": None,
        "achievable_orientation_residual_rad": None,
        "target_shift_m": None,
        "target_shift_rad": None,
        "terms": None,
        "limiting_term": None,
        "limiting_margin": None,
        "action": None,
        "reposition_delta_world_m": None,
        "unavailable_reason": dict((key, None) for key in REASON_KEYS),
    }


def _array(value, size):
    if value is None:
        return None
    try:
        items = list(value)
    except TypeError:
        return None
    if len(items) != size:
        return None
    result = np.zeros(size, dtype=float)
    for index, item in enumerate(items):
        if isinstance(item, bool) or not isinstance(item, numbers.Real):
            return None
        number = float(item)
        if not math.isfinite(number):
            return None
        result[index] = number
    return result


def _arm(value):
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, numbers.Integral):
        return int(value)
    if isinstance(value, numbers.Real):
        number = float(value)
        if math.isfinite(number) and number.is_integer():
            return int(number)
    return None


def _state(value):
    if not isinstance(value, dict):
        return None
    position = _array(value.get("position_m"), 3)
    if position is None:
        return None
    quaternion = _array(value.get("quaternion_wxyz"), 4)
    if quaternion is None:
        return None
    norm = float(np.linalg.norm(quaternion))
    if not math.isfinite(norm) or norm <= 0.0:
        return None
    unit = quaternion / norm
    if float(unit[0]) < 0.0:
        unit = -unit
    return {"p": position, "q": unit, "arm": _arm(value.get("arm"))}


def _limits(raw):
    table = {}
    for term, limit_key, fallback in LIMIT_FALLBACK:
        value = raw.get(limit_key) if isinstance(raw, dict) else None
        if isinstance(value, bool) or not isinstance(value, numbers.Real):
            table[term] = fallback
            continue
        number = float(value)
        if math.isfinite(number) and number > 0.0:
            table[term] = number
        else:
            table[term] = fallback
    return table


def _quat_mul(left, right):
    lw, lx, ly, lz = float(left[0]), float(left[1]), float(left[2]), float(left[3])
    rw, rx, ry, rz = float(right[0]), float(right[1]), float(right[2]), float(right[3])
    return np.array(
        [
            lw * rw - lx * rx - ly * ry - lz * rz,
            lw * rx + lx * rw + ly * rz - lz * ry,
            lw * ry - lx * rz + ly * rw + lz * rx,
            lw * rz + lx * ry - ly * rx + lz * rw,
        ],
        dtype=float,
    )


def _quat_conj(quaternion):
    return np.array(
        [float(quaternion[0]), -float(quaternion[1]), -float(quaternion[2]), -float(quaternion[3])],
        dtype=float,
    )


def _quat_log(quaternion):
    w = float(quaternion[0])
    x = float(quaternion[1])
    y = float(quaternion[2])
    z = float(quaternion[3])
    if w < 0.0:
        w, x, y, z = -w, -x, -y, -z
    length = math.hypot(x, y, z)
    if length <= 0.0:
        return np.zeros(3, dtype=float)
    if length < 1e-8:
        scale = 2.0 / w if w > 0.0 else 2.0
    else:
        scale = 2.0 * math.atan2(length, w) / length
    return np.array([x * scale, y * scale, z * scale], dtype=float)


def _quat_exp(vector):
    angle = float(np.linalg.norm(vector))
    if angle <= 0.0:
        return np.array([1.0, 0.0, 0.0, 0.0], dtype=float)
    half = 0.5 * angle
    if angle < 1e-8:
        scale = 0.5 - angle * angle / 48.0
        return np.array(
            [
                1.0 - half * half / 2.0,
                float(vector[0]) * scale,
                float(vector[1]) * scale,
                float(vector[2]) * scale,
            ],
            dtype=float,
        )
    scale = math.sin(half) / angle
    return np.array(
        [
            math.cos(half),
            float(vector[0]) * scale,
            float(vector[1]) * scale,
            float(vector[2]) * scale,
        ],
        dtype=float,
    )


def _matrix(quaternion):
    w = float(quaternion[0])
    x = float(quaternion[1])
    y = float(quaternion[2])
    z = float(quaternion[3])
    vector = np.array([x, y, z], dtype=float)
    skew = np.array([[0.0, -z, y], [z, 0.0, -x], [-y, x, 0.0]], dtype=float)
    return (
        (w * w - float(vector @ vector)) * np.eye(3)
        + 2.0 * np.outer(vector, vector)
        + 2.0 * w * skew
    )


def _rotvec_from_matrix(matrix, quaternion):
    trace = float(np.trace(matrix))
    cosine = max(-1.0, min(1.0, 0.5 * (trace - 1.0)))
    angle = math.acos(cosine)
    skew = np.array(
        [
            float(matrix[2, 1] - matrix[1, 2]),
            float(matrix[0, 2] - matrix[2, 0]),
            float(matrix[1, 0] - matrix[0, 1]),
        ],
        dtype=float,
    )
    if angle < 1e-6:
        return 0.5 * skew
    if angle < math.pi - 1e-4:
        return (0.5 * angle / math.sin(angle)) * skew
    return _quat_log(quaternion)


def run(inputs):
    answer = _skeleton()
    reasons = answer["unavailable_reason"]
    data = inputs if isinstance(inputs, dict) else {}

    requested = _state(data.get("seat_request"))
    measured = _state(data.get("measured_pose"))

    requested_joints = _array(data.get("requested_joint_target"), 20)
    measured_joints = _array(data.get("measured_joint_positions"), 20)
    if requested_joints is not None:
        answer["nominal_solved"] = True
        answer["joint_target"] = [float(value) for value in requested_joints]
        answer["joint_target_source"] = "requested_ik"
    else:
        reasons["nominal_solved"] = "target_unavailable"
        if measured_joints is not None:
            answer["joint_target"] = [float(value) for value in measured_joints]
            answer["joint_target_source"] = "measured_state"
        else:
            reasons["joint_target"] = "target_unavailable"
            reasons["joint_target_source"] = "target_unavailable"

    blocker = None
    if requested is None or measured is None:
        blocker = "pose_unavailable"
    elif (
        requested["arm"] is not None
        and measured["arm"] is not None
        and requested["arm"] != measured["arm"]
    ):
        blocker = "arm_mismatch"
    if blocker is not None:
        for key in POSE_REASON_KEYS:
            reasons[key] = blocker
        return answer

    limits = _limits(data.get("limits"))
    offset = measured["p"] - requested["p"]
    distance = float(np.linalg.norm(offset))
    matrix_requested = _matrix(requested["q"])
    matrix_measured = _matrix(measured["q"])
    delta_quaternion = _quat_mul(_quat_conj(requested["q"]), measured["q"])
    rotation = _rotvec_from_matrix(matrix_requested.T @ matrix_measured, delta_quaternion)
    rotation_length = float(np.linalg.norm(rotation))
    local = matrix_requested.T @ rotation
    depth = float(offset @ matrix_requested[:, 0])

    unshifted = {
        "position": distance,
        "seat_depth": abs(depth),
        "orientation": rotation_length,
        "roll": abs(float(local[0])),
        "pitch": abs(float(local[1])),
        "yaw": abs(float(local[2])),
    }
    nominal = True
    for term in TERM_NAMES:
        if unshifted[term] > limits[term]:
            nominal = False

    slack = min(SLACK_M, distance)
    if distance > 0.0:
        delta_p = offset * (slack / distance)
    else:
        delta_p = np.zeros(3, dtype=float)
    shifted = offset - delta_p
    shifted_length = float(np.linalg.norm(shifted))

    fraction = 1.0
    for index, term in enumerate(AXIS_NAMES):
        magnitude = abs(float(local[index]))
        if magnitude > 0.0:
            bound = limits[term] / magnitude
            if bound < fraction:
                fraction = bound
    applied = rotation * fraction
    q_target = _quat_mul(requested["q"], _quat_exp(applied))
    matrix_target = _matrix(q_target)
    remaining = _quat_log(_quat_mul(_quat_conj(q_target), measured["q"]))
    remaining_local = matrix_target.T @ remaining

    refined = {
        "position": shifted_length,
        "seat_depth": abs(float(shifted @ matrix_target[:, 0])),
        "orientation": float(np.linalg.norm(remaining)),
        "roll": abs(float(remaining_local[0])),
        "pitch": abs(float(remaining_local[1])),
        "yaw": abs(float(remaining_local[2])),
    }
    refined_ok = True
    for term in TERM_NAMES:
        if refined[term] > limits[term]:
            refined_ok = False

    if nominal:
        status = "nominal_feasible"
        chosen = unshifted
        shift_metres = 0.0
        shift_radians = {"roll_rad": 0.0, "pitch_rad": 0.0, "yaw_rad": 0.0}
        achievable_position = distance
        achievable_orientation = rotation_length
        target_position = [float(value) for value in requested["p"]]
        target_quaternion = [float(value) for value in requested["q"]]
    else:
        status = "refined_feasible" if refined_ok else "infeasible_within_cone"
        chosen = refined
        shift_metres = slack
        shift_radians = {
            "roll_rad": fraction * float(local[0]),
            "pitch_rad": fraction * float(local[1]),
            "yaw_rad": fraction * float(local[2]),
        }
        achievable_position = shifted_length
        achievable_orientation = refined["orientation"]
        target_position = [float(value) for value in (requested["p"] + delta_p)]
        target_quaternion = [float(value) for value in q_target]

    term_report = {}
    for term in TERM_NAMES:
        term_report[term] = {
            "margin": float(limits[term] - chosen[term]),
            "pass": bool(chosen[term] <= limits[term]),
        }

    limiting = TERM_NAMES[0]
    best_ratio = chosen[limiting] / limits[limiting]
    for term in TERM_NAMES[1:]:
        ratio = chosen[term] / limits[term]
        if ratio > best_ratio:
            limiting = term
            best_ratio = ratio

    if status == "nominal_feasible":
        action = "close_now"
    elif status == "refined_feasible":
        action = "close_and_verify"
    elif limiting in ("position", "seat_depth"):
        action = "reposition"
    else:
        action = "reaim"

    answer["position_residual_m"] = distance
    answer["orientation_residual_rad"] = rotation_length
    answer["wrist_offset_rad"] = {
        "roll_rad": float(local[0]),
        "pitch_rad": float(local[1]),
        "yaw_rad": float(local[2]),
    }
    answer["seat_depth_m"] = depth
    answer["achievable_position_residual_m"] = achievable_position
    answer["achievable_orientation_residual_rad"] = achievable_orientation
    answer["target_shift_m"] = float(shift_metres)
    answer["target_shift_rad"] = shift_radians
    answer["terms"] = term_report
    answer["limiting_term"] = limiting
    answer["limiting_margin"] = float(limits[limiting] - chosen[limiting])
    answer["reposition_delta_world_m"] = [
        float(value) for value in (requested["p"] - measured["p"])
    ]

    if status == "infeasible_within_cone":
        answer["status"] = status
        answer["action"] = action
        reasons["refined_pose"] = "no_admissible_pose"
        reasons["refined_target"] = "no_admissible_pose"
        return answer

    if answer["joint_target"] is None:
        reasons["status"] = "target_unavailable"
        reasons["refined_pose"] = "target_unavailable"
        reasons["refined_target"] = "target_unavailable"
        reasons["action"] = "target_unavailable"
        return answer

    answer["status"] = status
    answer["action"] = action
    answer["refined_pose"] = {
        "position_m": [float(value) for value in measured["p"]],
        "quaternion_wxyz": [float(value) for value in measured["q"]],
        "arm": measured["arm"],
    }
    answer["refined_target"] = {
        "position_m": target_position,
        "quaternion_wxyz": target_quaternion,
        "arm": requested["arm"],
    }
    return answer
