import math
import numbers

POSITION_M = 0.020
ORIENTATION_RAD = 0.20944
ROLL_RAD = 0.34907
PITCH_RAD = 0.55851
YAW_RAD = 0.08727
SEAT_DEPTH_M = 0.020
SEAT_CENTRE_SLACK_M = 0.020

TERM_ORDER = ("position", "seat_depth", "orientation", "roll", "pitch", "yaw")
LIMIT_KEY = {
    "position": "position_m",
    "seat_depth": "seat_depth_m",
    "orientation": "orientation_rad",
    "roll": "roll_rad",
    "pitch": "pitch_rad",
    "yaw": "yaw_rad",
}
LIMIT_DEFAULT = {
    "position": POSITION_M,
    "seat_depth": SEAT_DEPTH_M,
    "orientation": ORIENTATION_RAD,
    "roll": ROLL_RAD,
    "pitch": PITCH_RAD,
    "yaw": YAW_RAD,
}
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


def _blank():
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


def _reals(value, size):
    if value is None:
        return None
    try:
        items = list(value)
    except TypeError:
        return None
    if len(items) != size:
        return None
    result = []
    for item in items:
        if isinstance(item, bool) or not isinstance(item, numbers.Real):
            return None
        number = float(item)
        if not math.isfinite(number):
            return None
        result.append(number)
    return result


def _arm_value(value):
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, numbers.Integral):
        return int(value)
    if isinstance(value, numbers.Real):
        number = float(value)
        if math.isfinite(number) and number.is_integer():
            return int(number)
    return None


def _pose(value):
    if not isinstance(value, dict):
        return None
    position = _reals(value.get("position_m"), 3)
    if position is None:
        return None
    raw = _reals(value.get("quaternion_wxyz"), 4)
    if raw is None:
        return None
    norm = math.hypot(math.hypot(raw[0], raw[1]), math.hypot(raw[2], raw[3]))
    if not math.isfinite(norm) or norm <= 0.0:
        return None
    unit = [entry / norm for entry in raw]
    if unit[0] < 0.0:
        unit = [-entry for entry in unit]
    return position, unit, _arm_value(value.get("arm"))


def _limit(limits, term):
    default = LIMIT_DEFAULT[term]
    if not isinstance(limits, dict):
        return default
    value = limits.get(LIMIT_KEY[term])
    if isinstance(value, bool) or not isinstance(value, numbers.Real):
        return default
    number = float(value)
    if not math.isfinite(number) or number <= 0.0:
        return default
    return number


def _dot(left, right):
    return left[0] * right[0] + left[1] * right[1] + left[2] * right[2]


def _qmul(left, right):
    aw, ax, ay, az = left
    bw, bx, by, bz = right
    return (
        aw * bw - ax * bx - ay * by - az * bz,
        aw * bx + ax * bw + ay * bz - az * by,
        aw * by - ax * bz + ay * bw + az * bx,
        aw * bz + ax * by - ay * bx + az * bw,
    )


def _qconj(quat):
    return (quat[0], -quat[1], -quat[2], -quat[3])


def _qexp(vector):
    angle = math.hypot(vector[0], vector[1], vector[2])
    if angle <= 0.0:
        return (1.0, 0.0, 0.0, 0.0)
    half = 0.5 * angle
    if angle < 1e-8:
        scale = 0.5 - angle * angle / 48.0
        return (1.0 - half * half / 2.0, vector[0] * scale, vector[1] * scale, vector[2] * scale)
    scale = math.sin(half) / angle
    return (math.cos(half), vector[0] * scale, vector[1] * scale, vector[2] * scale)


def _qlog(quat):
    w, x, y, z = quat
    if w < 0.0:
        w, x, y, z = -w, -x, -y, -z
    length = math.hypot(x, y, z)
    if length <= 0.0:
        return (0.0, 0.0, 0.0)
    if length < 1e-8:
        scale = 2.0 / w if w > 0.0 else 2.0
    else:
        scale = 2.0 * math.atan2(length, w) / length
    return (x * scale, y * scale, z * scale)


def _columns(quat):
    w, x, y, z = quat
    first = (1.0 - 2.0 * (y * y + z * z), 2.0 * (x * y + w * z), 2.0 * (x * z - w * y))
    second = (2.0 * (x * y - w * z), 1.0 - 2.0 * (x * x + z * z), 2.0 * (y * z + w * x))
    third = (2.0 * (x * z + w * y), 2.0 * (y * z - w * x), 1.0 - 2.0 * (x * x + y * y))
    return (first, second, third)


def run(inputs):
    answer = _blank()
    reasons = answer["unavailable_reason"]
    data = inputs if isinstance(inputs, dict) else {}

    requested = _pose(data.get("seat_request"))
    measured = _pose(data.get("measured_pose"))

    requested_joints = _reals(data.get("requested_joint_target"), 20)
    measured_joints = _reals(data.get("measured_joint_positions"), 20)
    if requested_joints is not None:
        answer["nominal_solved"] = True
        answer["joint_target"] = list(requested_joints)
        answer["joint_target_source"] = "requested_ik"
    else:
        reasons["nominal_solved"] = "target_unavailable"
        if measured_joints is not None:
            answer["joint_target"] = list(measured_joints)
            answer["joint_target_source"] = "measured_state"
        else:
            reasons["joint_target"] = "target_unavailable"
            reasons["joint_target_source"] = "target_unavailable"

    blocker = None
    if requested is None or measured is None:
        blocker = "pose_unavailable"
    elif requested[2] is not None and measured[2] is not None and requested[2] != measured[2]:
        blocker = "arm_mismatch"
    if blocker is not None:
        for key in POSE_REASON_KEYS:
            reasons[key] = blocker
        return answer

    p_requested, q_requested, arm_requested = requested
    p_measured, q_measured, arm_measured = measured

    limits = {}
    for term in TERM_ORDER:
        limits[term] = _limit(data.get("limits"), term)

    offset = (
        p_measured[0] - p_requested[0],
        p_measured[1] - p_requested[1],
        p_measured[2] - p_requested[2],
    )
    distance = math.hypot(offset[0], offset[1], offset[2])
    axes = _columns(q_requested)
    rotation = _qlog(_qmul(_qconj(q_requested), q_measured))
    rotation_length = math.hypot(rotation[0], rotation[1], rotation[2])
    local = (
        _dot(rotation, axes[0]),
        _dot(rotation, axes[1]),
        _dot(rotation, axes[2]),
    )
    depth = _dot(offset, axes[0])

    unshifted = {
        "position": distance,
        "seat_depth": abs(depth),
        "orientation": rotation_length,
        "roll": abs(local[0]),
        "pitch": abs(local[1]),
        "yaw": abs(local[2]),
    }
    nominal = True
    for term in TERM_ORDER:
        if unshifted[term] > limits[term]:
            nominal = False

    slack = min(SEAT_CENTRE_SLACK_M, distance)
    if distance > 0.0:
        delta_p = (
            offset[0] * slack / distance,
            offset[1] * slack / distance,
            offset[2] * slack / distance,
        )
    else:
        delta_p = (0.0, 0.0, 0.0)
    shifted = (
        offset[0] - delta_p[0],
        offset[1] - delta_p[1],
        offset[2] - delta_p[2],
    )
    shifted_length = math.hypot(shifted[0], shifted[1], shifted[2])

    fraction = 1.0
    for component, term in ((local[0], "roll"), (local[1], "pitch"), (local[2], "yaw")):
        magnitude = abs(component)
        if magnitude > 0.0:
            bound = limits[term] / magnitude
            if bound < fraction:
                fraction = bound
    applied = (
        fraction * rotation[0],
        fraction * rotation[1],
        fraction * rotation[2],
    )
    remaining = (
        (1.0 - fraction) * rotation[0],
        (1.0 - fraction) * rotation[1],
        (1.0 - fraction) * rotation[2],
    )
    remaining_length = math.hypot(remaining[0], remaining[1], remaining[2])
    q_target = _qmul(q_requested, _qexp(applied))
    axes_target = _columns(q_target)

    refined = {
        "position": shifted_length,
        "seat_depth": abs(_dot(shifted, axes_target[0])),
        "orientation": remaining_length,
        "roll": abs((1.0 - fraction) * local[0]),
        "pitch": abs((1.0 - fraction) * local[1]),
        "yaw": abs((1.0 - fraction) * local[2]),
    }
    refined_ok = True
    for term in TERM_ORDER:
        if refined[term] > limits[term]:
            refined_ok = False

    if nominal:
        status = "nominal_feasible"
        chosen = unshifted
        shift_metres = 0.0
        shift_radians = {"roll_rad": 0.0, "pitch_rad": 0.0, "yaw_rad": 0.0}
        achievable = (distance, rotation_length)
        target_position = list(p_requested)
        target_quaternion = list(q_requested)
    else:
        status = "refined_feasible" if refined_ok else "infeasible_within_cone"
        chosen = refined
        shift_metres = slack
        shift_radians = {
            "roll_rad": fraction * local[0],
            "pitch_rad": fraction * local[1],
            "yaw_rad": fraction * local[2],
        }
        achievable = (shifted_length, remaining_length)
        target_position = [p_requested[index] + delta_p[index] for index in range(3)]
        target_quaternion = list(q_target)

    terms = {}
    for term in TERM_ORDER:
        terms[term] = {
            "margin": limits[term] - chosen[term],
            "pass": bool(chosen[term] <= limits[term]),
        }

    limiting = TERM_ORDER[0]
    best_ratio = chosen[limiting] / limits[limiting]
    for term in TERM_ORDER[1:]:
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
        "roll_rad": local[0],
        "pitch_rad": local[1],
        "yaw_rad": local[2],
    }
    answer["seat_depth_m"] = depth
    answer["achievable_position_residual_m"] = achievable[0]
    answer["achievable_orientation_residual_rad"] = achievable[1]
    answer["target_shift_m"] = shift_metres
    answer["target_shift_rad"] = shift_radians
    answer["terms"] = terms
    answer["limiting_term"] = limiting
    answer["limiting_margin"] = limits[limiting] - chosen[limiting]
    answer["reposition_delta_world_m"] = [
        p_requested[index] - p_measured[index] for index in range(3)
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
        "position_m": list(p_measured),
        "quaternion_wxyz": list(q_measured),
        "arm": arm_measured,
    }
    answer["refined_target"] = {
        "position_m": list(target_position),
        "quaternion_wxyz": list(target_quaternion),
        "arm": arm_requested,
    }
    return answer
