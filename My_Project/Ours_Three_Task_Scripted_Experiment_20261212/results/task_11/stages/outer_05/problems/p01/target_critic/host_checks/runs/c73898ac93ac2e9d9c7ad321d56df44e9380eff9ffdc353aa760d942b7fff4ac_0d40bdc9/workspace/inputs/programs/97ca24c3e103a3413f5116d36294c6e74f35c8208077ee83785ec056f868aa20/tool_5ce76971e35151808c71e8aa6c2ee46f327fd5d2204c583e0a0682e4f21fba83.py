import math

_KEYS = ("status", "refined_pose", "position_residual_m", "orientation_residual_rad",
         "wrist_offset_rad", "seat_depth_m", "nominal_solved")

_DEFAULT_LIMITS = {
    "position_m": 0.020,
    "orientation_rad": 0.20944,
    "roll_rad": 0.34907,
    "pitch_rad": 0.55851,
    "yaw_rad": 0.08727,
    "seat_depth_m": 0.020,
}


def _finite(value):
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
    numbers = [_finite(item) for item in items]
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
        value = _finite(limits.get(name))
        if value is not None:
            return abs(value)
    return _DEFAULT_LIMITS[name]


def _reason_map(**given):
    result = {}
    for key in _KEYS:
        result[key] = None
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
        return all(_finite(item) is not None for item in target)
    if isinstance(target, dict):
        try:
            size = int(target.get("length"))
        except (TypeError, ValueError):
            return False
        sample = target.get("sample")
        if size != 20 or not isinstance(sample, (list, tuple)):
            return False
        return all(_finite(item) is not None for item in sample)
    return False


def _approach_axis(quat):
    w, x, y, z = quat
    return (
        1.0 - 2.0 * (y * y + z * z),
        2.0 * (x * y + w * z),
        2.0 * (x * z - w * y),
    )


def _rotation_vector(q_req, q_meas):
    w1, x1, y1, z1 = q_req
    w2, x2, y2, z2 = q_meas
    err_w = w1 * w2 + x1 * x2 + y1 * y2 + z1 * z2
    err_x = w1 * x2 - x1 * w2 - y1 * z2 + z1 * y2
    err_y = w1 * y2 + x1 * z2 - y1 * w2 - z1 * x2
    err_z = w1 * z2 - x1 * y2 + y1 * x2 - z1 * w2
    if err_w < 0.0:
        err_w = -err_w
        err_x = -err_x
        err_y = -err_y
        err_z = -err_z
    length = math.sqrt(err_x * err_x + err_y * err_y + err_z * err_z)
    if length <= 1e-15:
        return 0.0, 0.0, 0.0, 0.0
    angle = 2.0 * math.atan2(length, err_w)
    if angle > math.pi:
        angle = math.pi
    scale = angle / length
    return err_x * scale, err_y * scale, err_z * scale, angle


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
        result = _null_output("pose_unavailable")
    elif (_arm(requested_raw) is not None and _arm(measured_raw) is not None
          and _arm(requested_raw) != _arm(measured_raw)):
        result = _null_output("arm_mismatch")
    else:
        result = _compare(p_req, q_req, p_meas, q_meas, inputs.get("limits"))

    if targeted:
        result["nominal_solved"] = True
    else:
        result["nominal_solved"] = None
        result["unavailable_reason"]["nominal_solved"] = "target_unavailable"
    return result


def _compare(p_req, q_req, p_meas, q_meas, limits):
    delta = [p_meas[index] - p_req[index] for index in range(3)]
    position_residual = math.sqrt(sum(component * component for component in delta))

    roll, pitch, yaw, orientation_residual = _rotation_vector(q_req, q_meas)

    axis = _approach_axis(q_req)
    seat_depth = sum(delta[index] * axis[index] for index in range(3))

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
        refined_pose = None
        reasons = _reason_map(refined_pose="no_admissible_pose")
    else:
        refined_pose = {"position_m": list(p_meas), "quaternion_wxyz": list(q_meas)}
        reasons = _reason_map()

    return {
        "status": status,
        "nominal_solved": None,
        "refined_pose": refined_pose,
        "position_residual_m": position_residual,
        "orientation_residual_rad": orientation_residual,
        "wrist_offset_rad": {"roll_rad": roll, "pitch_rad": pitch, "yaw_rad": yaw},
        "seat_depth_m": seat_depth,
        "unavailable_reason": reasons,
    }
