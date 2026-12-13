import math

_REASON_KEYS = (
    "status",
    "refined_pose",
    "position_residual_m",
    "orientation_residual_rad",
    "wrist_offset_rad",
    "seat_depth_m",
    "nominal_solved",
)

_NULLED_ON_BLOCK = (
    "status",
    "refined_pose",
    "position_residual_m",
    "orientation_residual_rad",
    "wrist_offset_rad",
    "seat_depth_m",
)

_PUBLISHED = {
    "position_m": 0.020,
    "orientation_rad": 0.20944,
    "roll_rad": 0.34907,
    "pitch_rad": 0.55851,
    "yaw_rad": 0.08727,
    "seat_depth_m": 0.020,
}


def _scalar(value):
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    return number


def _series(value, size):
    if value is None or isinstance(value, (str, bytes, dict)):
        return None
    try:
        items = list(value)
    except TypeError:
        return None
    if len(items) != size:
        return None
    numbers = []
    for item in items:
        number = _scalar(item)
        if number is None:
            return None
        numbers.append(number)
    return numbers


def _normalised(value):
    quat = _series(value, 4)
    if quat is None:
        return None
    norm = math.sqrt(sum(component * component for component in quat))
    if norm <= 1e-12:
        return None
    return [component / norm for component in quat]


def _frame(value):
    if not isinstance(value, dict):
        return None
    position = _series(value.get("position_m"), 3)
    reported = _series(value.get("quaternion_wxyz"), 4)
    quat = _normalised(value.get("quaternion_wxyz"))
    if position is None or reported is None or quat is None:
        return None
    if reported[0] < 0.0:
        reported = [-component for component in reported]
    return {"position_m": position, "reported_quat": reported, "quat": quat,
            "arm": value.get("arm")}


def _rotation(quat):
    """Rows of R(q) for WXYZ quaternion: local TCP frame -> world."""
    w, x, y, z = quat
    return (
        (1.0 - 2.0 * (y * y + z * z), 2.0 * (x * y - w * z), 2.0 * (x * z + w * y)),
        (2.0 * (x * y + w * z), 1.0 - 2.0 * (x * x + z * z), 2.0 * (y * z - w * x)),
        (2.0 * (x * z - w * y), 2.0 * (y * z + w * x), 1.0 - 2.0 * (x * x + y * y)),
    )


def _relative(rot_a, rot_b):
    """R(q_req)^T R(q_meas) via explicit 3x3 accumulation."""
    rows = []
    for i in range(3):
        row = []
        for j in range(3):
            total = 0.0
            for k in range(3):
                total += rot_a[k][i] * rot_b[k][j]
            row.append(total)
        rows.append(tuple(row))
    return tuple(rows)


def _rotvec(rel):
    """Rotation vector of a proper rotation matrix, angle restricted to [0, pi]."""
    trace = rel[0][0] + rel[1][1] + rel[2][2]
    cosine = 0.5 * (trace - 1.0)
    if cosine > 1.0:
        cosine = 1.0
    if cosine < -1.0:
        cosine = -1.0
    angle = math.acos(cosine)
    vee = (rel[2][1] - rel[1][2],
           rel[0][2] - rel[2][0],
           rel[1][0] - rel[0][1])
    sine = math.sqrt(vee[0] * vee[0] + vee[1] * vee[1] + vee[2] * vee[2])
    if sine > 1e-9:
        scale = angle / sine
        return (scale * vee[0], scale * vee[1], scale * vee[2])
    if angle < 1e-6:
        return (0.5 * vee[0], 0.5 * vee[1], 0.5 * vee[2])
    diagonal = (rel[0][0], rel[1][1], rel[2][2])
    main = 0
    if diagonal[1] > diagonal[main]:
        main = 1
    if diagonal[2] > diagonal[main]:
        main = 2
    root = math.sqrt(max(0.0, 0.5 * (diagonal[main] + 1.0)))
    if root <= 1e-12:
        return (0.0, 0.0, 0.0)
    axis = [0.0, 0.0, 0.0]
    axis[main] = root
    for other in range(3):
        if other != main:
            axis[other] = (rel[main][other] + rel[other][main]) / (4.0 * root)
    return (angle * axis[0], angle * axis[1], angle * axis[2])


def _dot(left, right):
    return left[0] * right[0] + left[1] * right[1] + left[2] * right[2]


def _limit(limits, key):
    value = _scalar(limits.get(key))
    if value is None or value < 0.0:
        return _PUBLISHED[key]
    return value


def _target_solved(target):
    if target is None or isinstance(target, (str, bytes, dict)):
        return None
    try:
        items = list(target)
    except TypeError:
        return None
    if len(items) != 20:
        return None
    for item in items:
        if _scalar(item) is None:
            return None
    return True


def _arm_conflict(left, right):
    first = _scalar(left)
    second = _scalar(right)
    if first is None or second is None:
        return False
    return abs(first - second) > 1e-9


def _reasons_or_none(reasons):
    for value in reasons.values():
        if value is not None:
            return dict(reasons)
    return None


def _feasibility(limits, position_residual, orientation_residual, roll, pitch, yaw, seat):
    position_limit = _limit(limits, "position_m")
    orientation_limit = _limit(limits, "orientation_rad")
    positioned = position_residual <= position_limit
    if positioned and orientation_residual <= orientation_limit:
        return "nominal_feasible"
    cone = (abs(roll) <= _limit(limits, "roll_rad")
            and abs(pitch) <= _limit(limits, "pitch_rad")
            and abs(yaw) <= _limit(limits, "yaw_rad")
            and abs(seat) <= _limit(limits, "seat_depth_m"))
    if positioned and cone:
        return "refined_feasible"
    return "infeasible_within_cone"


def run(inputs):
    data = inputs if isinstance(inputs, dict) else {}
    limits = data.get("limits")
    if not isinstance(limits, dict):
        limits = {}

    reasons = dict((key, None) for key in _REASON_KEYS)
    nominal_solved = _target_solved(data.get("requested_joint_target"))
    if nominal_solved is None:
        reasons["nominal_solved"] = "target_unavailable"

    result = {
        "status": None,
        "nominal_solved": nominal_solved,
        "refined_pose": None,
        "position_residual_m": None,
        "orientation_residual_rad": None,
        "wrist_offset_rad": None,
        "seat_depth_m": None,
        "unavailable_reason": None,
    }

    requested = _frame(data.get("requested_pose"))
    measured = _frame(data.get("measured_pose"))

    if requested is None or measured is None:
        for key in _NULLED_ON_BLOCK:
            reasons[key] = "pose_unavailable"
        result["unavailable_reason"] = _reasons_or_none(reasons)
        return result
    if _arm_conflict(requested["arm"], measured["arm"]):
        for key in _NULLED_ON_BLOCK:
            reasons[key] = "arm_mismatch"
        result["unavailable_reason"] = _reasons_or_none(reasons)
        return result

    rot_req = _rotation(requested["quat"])
    rot_meas = _rotation(measured["quat"])
    e1 = (rot_req[0][0], rot_req[1][0], rot_req[2][0])
    e2 = (rot_req[0][1], rot_req[1][1], rot_req[2][1])
    e3 = (rot_req[0][2], rot_req[1][2], rot_req[2][2])
    origin = requested["position_m"]
    reached = measured["position_m"]
    delta = (reached[0] - origin[0], reached[1] - origin[1], reached[2] - origin[2])
    rot = _rotvec(_relative(rot_req, rot_meas))

    position_residual = math.sqrt(_dot(delta, delta))
    orientation_residual = math.sqrt(_dot(rot, rot))
    seat_depth = _dot(delta, e1)
    roll = _dot(rot, e1)
    pitch = _dot(rot, e2)
    yaw = _dot(rot, e3)

    status = _feasibility(limits, position_residual, orientation_residual,
                          roll, pitch, yaw, seat_depth)

    result["status"] = status
    result["position_residual_m"] = position_residual
    result["orientation_residual_rad"] = orientation_residual
    result["wrist_offset_rad"] = {"roll_rad": roll, "pitch_rad": pitch, "yaw_rad": yaw}
    result["seat_depth_m"] = seat_depth
    if status == "infeasible_within_cone":
        reasons["refined_pose"] = "no_admissible_pose"
    else:
        result["refined_pose"] = {
            "position_m": list(measured["position_m"]),
            "quaternion_wxyz": list(measured["reported_quat"]),
        }
    result["unavailable_reason"] = _reasons_or_none(reasons)
    return result
