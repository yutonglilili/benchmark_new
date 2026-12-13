import math

_KEYS = ("status", "refined_pose", "position_residual_m", "orientation_residual_rad",
         "wrist_offset_rad", "seat_depth_m", "nominal_solved")

_LIMITS_FALLBACK = {
    "position_m": 0.020,
    "orientation_rad": 0.20944,
    "roll_rad": 0.34907,
    "pitch_rad": 0.55851,
    "yaw_rad": 0.08727,
    "seat_depth_m": 0.020,
}


def _num(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    return number


def _seq(value, size):
    if value is None:
        return None
    try:
        items = list(value)
    except TypeError:
        return None
    if len(items) != size:
        return None
    numbers = [_num(item) for item in items]
    if any(number is None for number in numbers):
        return None
    return numbers


def _position(pose):
    if not isinstance(pose, dict):
        return None
    found = _seq(pose.get("position_m"), 3)
    if found is None:
        found = _seq(pose.get("position"), 3)
    return found


def _quaternion(pose):
    if not isinstance(pose, dict):
        return None
    found = _seq(pose.get("quaternion_wxyz"), 4)
    if found is None:
        found = _seq(pose.get("quaternion"), 4)
    if found is None:
        return None
    norm = math.sqrt(sum(component * component for component in found))
    if norm <= 1e-12:
        return None
    return [component / norm for component in found]


def _arm(pose):
    if not isinstance(pose, dict):
        return None
    try:
        return int(pose.get("arm"))
    except (TypeError, ValueError):
        return None


def _limit(limits, name):
    if isinstance(limits, dict):
        value = _num(limits.get(name))
        if value is not None:
            return abs(value)
    return _LIMITS_FALLBACK[name]


def _reason_map(**given):
    result = dict((key, None) for key in _KEYS)
    result.update(given)
    return result


def _null_output(reason):
    return {
        "status": None,
        "nominal_solved": None,
        "refined_pose": None,
        "position_residual_m": None,
        "orientation_residual_rad": None,
        "wrist_offset_rad": None,
        "seat_depth_m": None,
        "unavailable_reason": _reason_map(
            status=reason,
            refined_pose=reason,
            position_residual_m=reason,
            orientation_residual_rad=reason,
            wrist_offset_rad=reason,
            seat_depth_m=reason,
        ),
    }


def _target_is_solved(target):
    if isinstance(target, (list, tuple)):
        if len(target) != 20:
            return False
        return all(_num(item) is not None for item in target)
    if isinstance(target, dict):
        try:
            size = int(target.get("length"))
        except (TypeError, ValueError):
            return False
        sample = target.get("sample")
        if size != 20 or not isinstance(sample, (list, tuple)):
            return False
        return all(_num(item) is not None for item in sample)
    return False


def _rotation_matrix(quat):
    w, x, y, z = quat
    return [
        [1.0 - 2.0 * (y * y + z * z), 2.0 * (x * y - w * z), 2.0 * (x * z + w * y)],
        [2.0 * (x * y + w * z), 1.0 - 2.0 * (x * x + z * z), 2.0 * (y * z - w * x)],
        [2.0 * (x * z - w * y), 2.0 * (y * z + w * x), 1.0 - 2.0 * (x * x + y * y)],
    ]


def _log_map(matrix):
    skew = (
        0.5 * (matrix[2][1] - matrix[1][2]),
        0.5 * (matrix[0][2] - matrix[2][0]),
        0.5 * (matrix[1][0] - matrix[0][1]),
    )
    sin_part = math.sqrt(skew[0] * skew[0] + skew[1] * skew[1] + skew[2] * skew[2])
    cos_part = 0.5 * (matrix[0][0] + matrix[1][1] + matrix[2][2] - 1.0)
    if cos_part > 1.0:
        cos_part = 1.0
    if cos_part < -1.0:
        cos_part = -1.0
    angle = math.atan2(sin_part, cos_part)
    if angle < 1e-9:
        return [0.0, 0.0, 0.0], 0.0
    if sin_part >= 1e-9:
        scale = angle / sin_part
        return [skew[0] * scale, skew[1] * scale, skew[2] * scale], angle
    axis = [math.sqrt(max(0.0, 0.5 * (matrix[i][i] + 1.0))) for i in range(3)]
    if matrix[2][1] - matrix[1][2] < 0.0:
        axis[0] = -axis[0]
    if matrix[0][2] - matrix[2][0] < 0.0:
        axis[1] = -axis[1]
    if matrix[1][0] - matrix[0][1] < 0.0:
        axis[2] = -axis[2]
    norm = math.sqrt(axis[0] * axis[0] + axis[1] * axis[1] + axis[2] * axis[2])
    if norm <= 1e-12:
        axis = [1.0, 0.0, 0.0]
        norm = 1.0
    scale = angle / norm
    return [axis[0] * scale, axis[1] * scale, axis[2] * scale], angle


def run(inputs):
    try:
        return _solve(inputs if isinstance(inputs, dict) else {})
    except Exception:
        return _null_output("pose_unavailable")


def _solve(inputs):
    targeted = _target_is_solved(inputs.get("requested_joint_target"))
    requested_raw = inputs.get("requested_pose")
    measured_raw = inputs.get("measured_pose")

    p_req = _position(requested_raw)
    q_req = _quaternion(requested_raw)
    p_meas = _position(measured_raw)
    q_meas = _quaternion(measured_raw)

    if p_req is None or q_req is None or p_meas is None or q_meas is None:
        out = _null_output("pose_unavailable")
    elif (_arm(requested_raw) is not None and _arm(measured_raw) is not None
          and _arm(requested_raw) != _arm(measured_raw)):
        out = _null_output("arm_mismatch")
    else:
        out = _compare(p_req, q_req, p_meas, q_meas, inputs.get("limits"))

    if targeted:
        out["nominal_solved"] = True
    else:
        out["nominal_solved"] = None
        out["unavailable_reason"]["nominal_solved"] = "target_unavailable"
    return out


def _compare(p_req, q_req, p_meas, q_meas, limits):
    delta = [p_meas[index] - p_req[index] for index in range(3)]
    position_residual = math.sqrt(delta[0] * delta[0] + delta[1] * delta[1] + delta[2] * delta[2])

    mat_req = _rotation_matrix(q_req)
    mat_meas = _rotation_matrix(q_meas)
    mat_err = [[sum(mat_req[k][i] * mat_meas[k][j] for k in range(3)) for j in range(3)]
               for i in range(3)]
    rotation, orientation_residual = _log_map(mat_err)
    roll = rotation[0]
    pitch = rotation[1]
    yaw = rotation[2]

    seat_depth = (delta[0] * mat_req[0][0] + delta[1] * mat_req[1][0] + delta[2] * mat_req[2][0])

    position_limit = _limit(limits, "position_m")
    orientation_limit = _limit(limits, "orientation_rad")
    position_ok = position_residual <= position_limit

    if position_ok and orientation_residual <= orientation_limit:
        status = "nominal_feasible"
    elif (position_ok
          and abs(roll) <= _limit(limits, "roll_rad")
          and abs(pitch) <= _limit(limits, "pitch_rad")
          and abs(yaw) <= _limit(limits, "yaw_rad")
          and abs(seat_depth) <= _limit(limits, "seat_depth_m")):
        status = "refined_feasible"
    else:
        status = "infeasible_within_cone"

    if status == "infeasible_within_cone":
        refined = None
        reasons = _reason_map(refined_pose="no_admissible_pose")
    else:
        refined = {"position_m": list(p_meas), "quaternion_wxyz": list(q_meas)}
        reasons = _reason_map()

    return {
        "status": status,
        "nominal_solved": None,
        "refined_pose": refined,
        "position_residual_m": position_residual,
        "orientation_residual_rad": orientation_residual,
        "wrist_offset_rad": {"roll_rad": roll, "pitch_rad": pitch, "yaw_rad": yaw},
        "seat_depth_m": seat_depth,
        "unavailable_reason": reasons,
    }
