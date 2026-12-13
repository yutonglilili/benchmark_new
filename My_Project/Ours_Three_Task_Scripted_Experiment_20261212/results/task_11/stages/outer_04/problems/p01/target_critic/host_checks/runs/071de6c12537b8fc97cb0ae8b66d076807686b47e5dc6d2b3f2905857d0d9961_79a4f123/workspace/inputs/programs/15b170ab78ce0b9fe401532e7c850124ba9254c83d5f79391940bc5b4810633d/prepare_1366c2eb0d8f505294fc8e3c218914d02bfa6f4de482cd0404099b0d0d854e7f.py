import math

from ours_public_api import InputUnavailable

# Published per-axis limits, identical to the consumer's published seat limits.
_DEFAULT_LIMITS = {
    "position_m": 0.020,
    "orientation_rad": 0.20944,
    "roll_rad": 0.34907,
    "pitch_rad": 0.55851,
    "yaw_rad": 0.08727,
    "seat_depth_m": 0.020,
}
_LIMIT_NAMES = ("position_m", "orientation_rad", "roll_rad", "pitch_rad",
                "yaw_rad", "seat_depth_m")


def _number(value):
    if isinstance(value, bool):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def _items(value):
    if value is None or isinstance(value, (str, bytes, dict)):
        return None
    try:
        return list(value)
    except TypeError:
        return None


def _vector(value, size):
    items = _items(value)
    if items is None or len(items) != size:
        return None
    numbers = [_number(item) for item in items]
    if any(number is None for number in numbers):
        return None
    return numbers


def _canonical(quaternion):
    """Normalise a WXYZ quaternion and force w >= 0; None when unusable."""
    if quaternion is None:
        return None
    w, x, y, z = quaternion
    norm = math.sqrt(w * w + x * x + y * y + z * z)
    if not math.isfinite(norm) or norm <= 1e-12:
        return None
    w, x, y, z = w / norm, x / norm, y / norm, z / norm
    if w < 0.0:
        w, x, y, z = -w, -x, -y, -z
    return [w, x, y, z]


def _xyzw_to_wxyz(value):
    quaternion = _vector(value, 4)
    if quaternion is None:
        return None
    return _canonical([quaternion[3], quaternion[0], quaternion[1],
                       quaternion[2]])


def _arm(*candidates):
    for value in candidates:
        if value is None or isinstance(value, bool):
            continue
        try:
            return int(value)
        except (TypeError, ValueError):
            continue
    return None


def _bound(context, role):
    bindings = context.get("public_bindings")
    if not isinstance(bindings, dict):
        return None
    binding = bindings.get(role)
    if not isinstance(binding, dict) or binding.get("status") != "available":
        return None
    bound = binding.get("context")
    return bound if isinstance(bound, dict) else None


def _anchor_pose(context):
    """The anchor lift2.get_current_eef_pose return as a WXYZ measured pose."""
    observation = _items(context.get("observation"))
    if observation is None or len(observation) < 2:
        return None
    position = _vector(observation[0], 3)
    quaternion = _xyzw_to_wxyz(observation[1])
    if position is None or quaternion is None:
        return None
    arm = None
    args = _items(context.get("args"))
    if args:
        arm = _arm(args[0])
    kwargs = context.get("kwargs")
    if arm is None and isinstance(kwargs, dict):
        arm = _arm(kwargs.get("arm", 0))
    return {"position_m": position, "quaternion_wxyz": quaternion, "arm": arm}


def _seat_request(bound):
    """The recorded solve_ik request and its 20D observation."""
    args = _items(bound.get("args"))
    if args is None or len(args) < 2:
        return None, None
    kwargs = bound.get("kwargs")
    if isinstance(kwargs, dict) and "offset_translation" in kwargs:
        offset = _vector(kwargs.get("offset_translation"), 3)
        if offset is None or any(component != 0.0 for component in offset):
            return None, None
    position = _vector(args[0], 3)
    quaternion = _canonical(_vector(args[1], 4))
    if position is None or quaternion is None:
        return None, None
    arm = _arm(args[2]) if len(args) > 2 else None
    if arm is None and isinstance(kwargs, dict):
        arm = _arm(kwargs.get("arm", 0))
    request = {"position_m": position, "quaternion_wxyz": quaternion,
               "arm": arm}
    return request, _vector(bound.get("observation"), 20)


def prepare_inputs(context):
    if not isinstance(context, dict):
        raise InputUnavailable("no decoded public eef context")
    bound = _bound(context, "seat_request")
    if bound is None:
        raise InputUnavailable(
            "no recorded solve_ik request before this eef capture")
    seat_request, requested_target = _seat_request(bound)
    if seat_request is None:
        raise InputUnavailable(
            "the recorded solve_ik request has no usable TCP pose")
    joints = _bound(context, "measured_joints")
    measured_joints = _vector(joints.get("observation"), 20) if joints else None
    return {
        "seat_request": seat_request,
        "measured_pose": _anchor_pose(context),
        "requested_joint_target": requested_target,
        "measured_joint_positions": measured_joints,
        "limits": {name: _DEFAULT_LIMITS[name] for name in _LIMIT_NAMES},
    }
