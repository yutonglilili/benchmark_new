import math
import numbers

SLACK_M = 0.020
LIMIT_DEFAULTS = {
    "position_m": 0.020,
    "orientation_rad": 0.20944,
    "roll_rad": 0.34907,
    "pitch_rad": 0.55851,
    "yaw_rad": 0.08727,
    "seat_depth_m": 0.020,
}
TERM_TO_LIMIT = (
    ("position", "position_m"),
    ("seat_depth", "seat_depth_m"),
    ("orientation", "orientation_rad"),
    ("roll", "roll_rad"),
    ("pitch", "pitch_rad"),
    ("yaw", "yaw_rad"),
)
AXIS_TO_LIMIT = (("roll", "roll_rad"), ("pitch", "pitch_rad"), ("yaw", "yaw_rad"))
AXIS_INDEX = {"roll": 0, "pitch": 1, "yaw": 2}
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


def _numbers_list(value, size):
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


def _canonical_quaternion(values):
    norm = math.hypot(math.hypot(values[0], values[1]), math.hypot(values[2], values[3]))
    if not math.isfinite(norm) or norm <= 0.0:
        return None
    unit = [entry / norm for entry in values]
    if unit[0] < 0.0:
        unit = [-entry for entry in unit]
    return unit


def _pose_state(value):
    if not isinstance(value, dict):
        return None
    position = _numbers_list(value.get("position_m"), 3)
    if position is None:
        return None
    raw = _numbers_list(value.get("quaternion_wxyz"), 4)
    if raw is None:
        return None
    quaternion = _canonical_quaternion(raw)
    if quaternion is None:
        return None
    return {
        "p": tuple(position),
        "q": tuple(quaternion),
        "arm": _arm_value(value.get("arm")),
    }


def _hamilton(left, right):
    aw, ax, ay, az = left
    bw, bx, by, bz = right
    return (
        aw * bw - ax * bx - ay * by - az * bz,
        aw * bx + ax * bw + ay * bz - az * by,
        aw * by - ax * bz + ay * bw + az * bx,
        aw * bz + ax * by - ay * bx + az * bw,
    )


def _conjugate(quat):
    return (quat[0], -quat[1], -quat[2], -quat[3])


def _rotation_vector(quaternion):
    w, x, y, z = quaternion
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


def _rotation_from_vector(vector):
    angle = math.hypot(vector[0], vector[1], vector[2])
    if angle <= 0.0:
        return (1.0, 0.0, 0.0, 0.0)
    half = 0.5 * angle
    if angle < 1e-8:
        scale = 0.5 - angle * angle / 48.0
        return (1.0 - half * half / 2.0, vector[0] * scale, vector[1] * scale, vector[2] * scale)
    scale = math.sin(half) / angle
    return (math.cos(half), vector[0] * scale, vector[1] * scale, vector[2] * scale)


def _basis(quaternion):
    w, x, y, z = quaternion
    first = (1.0 - 2.0 * (y * y + z * z), 2.0 * (x * y + w * z), 2.0 * (x * z - w * y))
    second = (2.0 * (x * y - w * z), 1.0 - 2.0 * (x * x + z * z), 2.0 * (y * z + w * x))
    third = (2.0 * (x * z + w * y), 2.0 * (y * z - w * x), 1.0 - 2.0 * (x * x + y * y))
    return (first, second, third)


def _dot3(left, right):
    return left[0] * right[0] + left[1] * right[1] + left[2] * right[2]


def _limits(raw):
    table = {}
    for term, limit_key in TERM_TO_LIMIT:
        default = LIMIT_DEFAULTS[limit_key]
        value = raw.get(limit_key) if isinstance(raw, dict) else None
        if isinstance(value, bool) or not isinstance(value, numbers.Real):
            table[term] = default
            continue
        number = float(value)
        if math.isfinite(number) and number > 0.0:
            table[term] = number
        else:
            table[term] = default
    return table


def _metrics(state, target_position, target_quaternion):
    offset = (
        state["p"][0] - target_position[0],
        state["p"][1] - target_position[1],
        state["p"][2] - target_position[2],
    )
    distance = math.hypot(offset[0], offset[1], offset[2])
    basis = _basis(target_quaternion)
    rotation = _rotation_vector(_hamilton(_conjugate(target_quaternion), state["q"]))
    local = (
        _dot3(rotation, basis[0]),
        _dot3(rotation, basis[1]),
        _dot3(rotation, basis[2]),
    )
    return {
        "offset": offset,
        "distance": distance,
        "rotation": rotation,
        "rotation_length": math.hypot(rotation[0], rotation[1], rotation[2]),
        "local": local,
        "depth": _dot3(offset, basis[0]),
    }


def _term_residuals(metrics):
    return {
        "position": metrics["distance"],
        "seat_depth": abs(metrics["depth"]),
        "orientation": metrics["rotation_length"],
        "roll": abs(metrics["local"][0]),
        "pitch": abs(metrics["local"][1]),
        "yaw": abs(metrics["local"][2]),
    }


def _reaim_plan(requested, measured, limits, base):
    distance = base["distance"]
    slack = min(SLACK_M, distance)
    if distance > 0.0:
        step = tuple(component * slack / distance for component in base["offset"])
    else:
        step = (0.0, 0.0, 0.0)
    residual = tuple(base["offset"][index] - step[index] for index in range(3))
    residual_length = math.hypot(residual[0], residual[1], residual[2])

    fraction = 1.0
    for axis, _limit_key in AXIS_TO_LIMIT:
        magnitude = abs(base["local"][AXIS_INDEX[axis]])
        if magnitude > 0.0:
            bound = limits[axis] / magnitude
            if bound < fraction:
                fraction = bound
    applied = tuple(fraction * component for component in base["rotation"])
    remaining = tuple((1.0 - fraction) * component for component in base["rotation"])
    remaining_length = math.hypot(remaining[0], remaining[1], remaining[2])
    target_quaternion = _hamilton(requested["q"], _rotation_from_vector(applied))
    target_basis = _basis(target_quaternion)

    terms = {
        "position": residual_length,
        "seat_depth": abs(_dot3(residual, target_basis[0])),
        "orientation": remaining_length,
        "roll": abs((1.0 - fraction) * base["local"][0]),
        "pitch": abs((1.0 - fraction) * base["local"][1]),
        "yaw": abs((1.0 - fraction) * base["local"][2]),
    }
    return {
        "terms": terms,
        "target_position": tuple(requested["p"][index] + step[index] for index in range(3)),
        "target_quaternion": tuple(target_quaternion),
        "shift_m": slack,
        "shift_rad": {
            "roll_rad": fraction * base["local"][0],
            "pitch_rad": fraction * base["local"][1],
            "yaw_rad": fraction * base["local"][2],
        },
        "achievable_position": residual_length,
        "achievable_orientation": remaining_length,
    }


def _joint_outcome(answer, reasons, data):
    requested = _numbers_list(data.get("requested_joint_target"), 20)
    measured = _numbers_list(data.get("measured_joint_positions"), 20)
    if requested is not None:
        answer["nominal_solved"] = True
        answer["joint_target"] = list(requested)
        answer["joint_target_source"] = "requested_ik"
        return
    reasons["nominal_solved"] = "target_unavailable"
    if measured is not None:
        answer["joint_target"] = list(measured)
        answer["joint_target_source"] = "measured_state"
    else:
        reasons["joint_target"] = "target_unavailable"
        reasons["joint_target_source"] = "target_unavailable"


def run(inputs):
    answer = _skeleton()
    reasons = answer["unavailable_reason"]
    data = inputs if isinstance(inputs, dict) else {}

    requested = _pose_state(data.get("seat_request"))
    measured = _pose_state(data.get("measured_pose"))
    _joint_outcome(answer, reasons, data)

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
    base = _metrics(measured, requested["p"], requested["q"])
    base_terms = _term_residuals(base)
    plan = _reaim_plan(requested, measured, limits, base)

    nominal_ok = True
    for term, _limit_key in TERM_TO_LIMIT:
        if base_terms[term] > limits[term]:
            nominal_ok = False
    refined_ok = True
    for term, _limit_key in TERM_TO_LIMIT:
        if plan["terms"][term] > limits[term]:
            refined_ok = False

    if nominal_ok:
        status = "nominal_feasible"
        chosen = base_terms
        shift_metres = 0.0
        shift_radians = {"roll_rad": 0.0, "pitch_rad": 0.0, "yaw_rad": 0.0}
        achievable_position = base["distance"]
        achievable_orientation = base["rotation_length"]
        target = {
            "position_m": list(requested["p"]),
            "quaternion_wxyz": list(requested["q"]),
            "arm": requested["arm"],
        }
    else:
        status = "refined_feasible" if refined_ok else "infeasible_within_cone"
        chosen = plan["terms"]
        shift_metres = plan["shift_m"]
        shift_radians = plan["shift_rad"]
        achievable_position = plan["achievable_position"]
        achievable_orientation = plan["achievable_orientation"]
        target = {
            "position_m": list(plan["target_position"]),
            "quaternion_wxyz": list(plan["target_quaternion"]),
            "arm": requested["arm"],
        }

    term_report = {}
    for term, _limit_key in TERM_TO_LIMIT:
        term_report[term] = {
            "margin": limits[term] - chosen[term],
            "pass": bool(chosen[term] <= limits[term]),
        }

    limiting = TERM_TO_LIMIT[0][0]
    best_ratio = chosen[limiting] / limits[limiting]
    for term, _limit_key in TERM_TO_LIMIT[1:]:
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

    answer["position_residual_m"] = base["distance"]
    answer["orientation_residual_rad"] = base["rotation_length"]
    answer["wrist_offset_rad"] = {
        "roll_rad": base["local"][0],
        "pitch_rad": base["local"][1],
        "yaw_rad": base["local"][2],
    }
    answer["seat_depth_m"] = base["depth"]
    answer["achievable_position_residual_m"] = achievable_position
    answer["achievable_orientation_residual_rad"] = achievable_orientation
    answer["target_shift_m"] = shift_metres
    answer["target_shift_rad"] = shift_radians
    answer["terms"] = term_report
    answer["limiting_term"] = limiting
    answer["limiting_margin"] = limits[limiting] - chosen[limiting]
    answer["reposition_delta_world_m"] = [
        requested["p"][index] - measured["p"][index] for index in range(3)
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
        "position_m": list(measured["p"]),
        "quaternion_wxyz": list(measured["q"]),
        "arm": measured["arm"],
    }
    answer["refined_target"] = target
    return answer
