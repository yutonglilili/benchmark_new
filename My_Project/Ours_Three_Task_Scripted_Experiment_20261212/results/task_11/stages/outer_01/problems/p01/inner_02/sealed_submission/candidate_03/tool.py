import math

_KEYS = ("status", "refined_pose", "position_residual_m", "orientation_residual_rad",
         "wrist_offset_rad", "seat_depth_m", "nominal_solved")

_FALLBACK = {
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
    return _FALLBACK[name]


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


def _multiply(left, right):
    lw, lx, ly, lz = left
    rw, rx, ry, rz = right
    return (
        lw * rw - lx * rx - ly * ry - lz * rz,
        lw * rx + lx * rw + ly * rz - lz * ry,
        lw * ry - lx * rz + ly * rw + lz * rx,
        lw * rz + lx * ry - ly * rx + lz * rw,
    )


def _conjugate(quat):
    return (quat[0], -quat[1], -quat[2], -quat[3])


def _rotate(quat, vector):
    sandwich = _multiply(_multiply(quat, (0.0, vector[0], vector[1], vector[2])), _conjugate(quat))
    return (sandwich[1], sandwich[2], sandwich[3])


def _error_quaternion(q_req, q_meas):
    reversed_product = _multiply(_conjugate(tuple(q_meas)), tuple(q_req))
    return _conjugate(reversed_product)


def _rotation_vector(error):
    w, x, y, z = error
    if w < 0.0:
        w, x, y, z = -w, -x, -y, -z
    length = math.sqrt(x * x + y * y + z * z)
    if length <= 1e-15:
        return 0.0, 0.0, 0.0, 0.0
    if length < 0.999999:
        angle = 2.0 * math.asin(min(1.0, length))
    else:
        angle = 2.0 * math.atan2(length, w)
    if angle > math.pi:
        angle = math.pi
    scale = angle / length
    return x * scale, y * scale, z * scale, angle


def _status_for(position_residual, orientation_residual, roll, pitch, yaw, seat_depth, limits):
    position_ok = position_residual <= _limit(limits, "position_m")
    if position_ok and orientation_residual <= _limit(limits, "orientation_rad"):
        return "nominal_feasible"
    cone_ok = (
        abs(roll) <= _limit(limits, "roll_rad")
        and abs(pitch) <= _limit(limits, "pitch_rad")
        and abs(yaw) <= _limit(limits, "yaw_rad")
        and abs(seat_depth) <= _limit(limits, "seat_depth_m")
    )
    if position_ok and cone_ok:
        return "refined_feasible"
    return "infeasible_within_cone"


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
    delta = (p_meas[0] - p_req[0], p_meas[1] - p_req[1], p_meas[2] - p_req[2])
    position_residual = math.sqrt(delta[0] * delta[0] + delta[1] * delta[1] + delta[2] * delta[2])

    error = _error_quaternion(q_req, q_meas)
    roll, pitch, yaw, orientation_residual = _rotation_vector(error)

    approach = _rotate(tuple(q_req), (1.0, 0.0, 0.0))
    seat_depth = delta[0] * approach[0] + delta[1] * approach[1] + delta[2] * approach[2]

    status = _status_for(position_residual, orientation_residual, roll, pitch, yaw, seat_depth, limits)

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
