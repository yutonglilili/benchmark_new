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

_PUBLISHED_LIMITS = {
    "position_m": 0.020,
    "orientation_rad": 0.20944,
    "roll_rad": 0.34907,
    "pitch_rad": 0.55851,
    "yaw_rad": 0.08727,
    "seat_depth_m": 0.020,
}


def _finite(value):
    """Finite float or None; booleans and non numerics are not measurements."""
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
        number = _finite(item)
        if number is None:
            return None
        numbers.append(number)
    return numbers


def _unit_quat(value):
    quat = _series(value, 4)
    if quat is None:
        return None
    norm = math.sqrt(quat[0] * quat[0] + quat[1] * quat[1]
                     + quat[2] * quat[2] + quat[3] * quat[3])
    if norm <= 1e-12:
        return None
    return [component / norm for component in quat]


def _pose(value):
    """Missing, malformed, non finite or zero norm pose -> None (pose_unavailable)."""
    if not isinstance(value, dict):
        return None
    position = _series(value.get("position_m"), 3)
    raw_quat = _series(value.get("quaternion_wxyz"), 4)
    quat = _unit_quat(value.get("quaternion_wxyz"))
    if position is None or raw_quat is None or quat is None:
        return None
    if raw_quat[0] < 0.0:
        raw_quat = [-component for component in raw_quat]
    return {
        "position_m": position,
        "quaternion_wxyz": quat,
        "reported_quat": raw_quat,
        "arm": value.get("arm"),
    }


def _columns(quat):
    """Columns e1..e3 of R(q), WXYZ: TCP local axes expressed in world."""
    w, x, y, z = quat
    e1 = (1.0 - 2.0 * (y * y + z * z), 2.0 * (x * y + w * z), 2.0 * (x * z - w * y))
    e2 = (2.0 * (x * y - w * z), 1.0 - 2.0 * (x * x + z * z), 2.0 * (y * z + w * x))
    e3 = (2.0 * (x * z + w * y), 2.0 * (y * z - w * x), 1.0 - 2.0 * (x * x + y * y))
    return (e1, e2, e3)


def _relative_rotvec(req_quat, meas_quat):
    """r = axis*angle of conj(q_req)*q_meas, canonicalised to angle in [0, pi]."""
    aw, ax, ay, az = req_quat
    bw, bx, by, bz = meas_quat
    w = aw * bw + ax * bx + ay * by + az * bz
    x = aw * bx - ax * bw - ay * bz + az * by
    y = aw * by + ax * bz - ay * bw - az * bx
    z = aw * bz - ax * by + ay * bx - az * bw
    norm = math.sqrt(w * w + x * x + y * y + z * z)
    if norm <= 1e-12:
        return (0.0, 0.0, 0.0)
    w, x, y, z = w / norm, x / norm, y / norm, z / norm
    if w < 0.0:
        w, x, y, z = -w, -x, -y, -z
    sine = math.sqrt(x * x + y * y + z * z)
    if sine <= 1e-12:
        return (0.0, 0.0, 0.0)
    angle = 2.0 * math.atan2(sine, w)
    return (angle * x / sine, angle * y / sine, angle * z / sine)


def _dot(left, right):
    return left[0] * right[0] + left[1] * right[1] + left[2] * right[2]


def _norm(vector):
    return math.sqrt(_dot(vector, vector))


def _limit(limits, key):
    value = _finite(limits.get(key))
    if value is None or value < 0.0:
        return _PUBLISHED_LIMITS[key]
    return value


def _solved(target):
    """True iff the requested joint target is a complete finite 20D result; else None."""
    if target is None or isinstance(target, (str, bytes, dict)):
        return None
    try:
        items = list(target)
    except TypeError:
        return None
    if len(items) != 20:
        return None
    for item in items:
        if _finite(item) is None:
            return None
    return True


def _same_arm(left, right):
    first = _finite(left)
    second = _finite(right)
    if first is None or second is None:
        return True
    return abs(first - second) <= 1e-9


def _reason_object(reasons):
    for value in reasons.values():
        if value is not None:
            return dict(reasons)
    return None


def run(inputs):
    data = inputs if isinstance(inputs, dict) else {}
    limits = data.get("limits")
    if not isinstance(limits, dict):
        limits = {}

    reasons = {key: None for key in _REASON_KEYS}
    nominal_solved = _solved(data.get("requested_joint_target"))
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

    requested = _pose(data.get("requested_pose"))
    measured = _pose(data.get("measured_pose"))

    blocked = None
    if requested is None or measured is None:
        blocked = "pose_unavailable"
    elif not _same_arm(requested["arm"], measured["arm"]):
        blocked = "arm_mismatch"
    if blocked is not None:
        for key in _NULLED_ON_BLOCK:
            reasons[key] = blocked
        result["unavailable_reason"] = _reason_object(reasons)
        return result

    e1, e2, e3 = _columns(requested["quaternion_wxyz"])
    delta = [measured["position_m"][index] - requested["position_m"][index]
             for index in range(3)]
    rot = _relative_rotvec(requested["quaternion_wxyz"], measured["quaternion_wxyz"])

    position_residual = _norm(delta)
    orientation_residual = _norm(rot)
    seat_depth = _dot(delta, e1)
    roll = _dot(rot, e1)
    pitch = _dot(rot, e2)
    yaw = _dot(rot, e3)

    within_position = position_residual <= _limit(limits, "position_m")
    if within_position and orientation_residual <= _limit(limits, "orientation_rad"):
        status = "nominal_feasible"
    elif (within_position
          and abs(roll) <= _limit(limits, "roll_rad")
          and abs(pitch) <= _limit(limits, "pitch_rad")
          and abs(yaw) <= _limit(limits, "yaw_rad")
          and abs(seat_depth) <= _limit(limits, "seat_depth_m")):
        status = "refined_feasible"
    else:
        status = "infeasible_within_cone"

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

    result["unavailable_reason"] = _reason_object(reasons)
    return result
