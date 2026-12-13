"""Derive one post-docking seat-verification input from public observations."""
import numpy as np

from ours_public_api import InputUnavailable

# Published consumer gates and documented lift2.move_lift travel (metres/radians).
POSITION_LIMIT_M = 0.020
SEAT_DEPTH_LIMIT_M = 0.020
ORIENTATION_LIMIT_RAD = 0.08727
JOINT4_RANGE_M = [0.0, 0.46]

# 20D Lift2 state: 3 base entries + joint4/lift + 6 left arm + 6 right arm + 4 fingers.
JOINT4_INDEX = 3


def _floats(value, size):
    if value is None:
        return None
    try:
        arr = np.asarray(value, dtype=float).reshape(-1)
    except Exception:
        return None
    if arr.size != size or not np.all(np.isfinite(arr)):
        return None
    return [float(v) for v in arr]


def _arm(value):
    if isinstance(value, bool) or not isinstance(value, (int, np.integer)):
        return None
    return int(value)


def _positional(context, keys):
    """Read a recorded public call as positional args first, then kwargs."""
    if not isinstance(context, dict):
        return [None] * len(keys)
    args = context.get("args")
    args = list(args) if isinstance(args, (list, tuple)) else []
    kwargs = context.get("kwargs")
    kwargs = kwargs if isinstance(kwargs, dict) else {}
    values = []
    for index, key in enumerate(keys):
        values.append(args[index] if index < len(args) else kwargs.get(key))
    return values


def _binding(context, role):
    bindings = context.get("public_bindings") if isinstance(context, dict) else None
    if not isinstance(bindings, dict):
        return None
    entry = bindings.get(role)
    if not isinstance(entry, dict) or entry.get("status") != "available":
        return None
    bound = entry.get("context")
    return bound if isinstance(bound, dict) else None


def prepare_inputs(context):
    if not isinstance(context, dict):
        raise InputUnavailable("public seat-verification context unavailable")

    arm_arg, = _positional(context, ("arm",))
    measured_arm = _arm(arm_arg)
    measured_position = None
    measured_quaternion_wxyz = None
    observation = context.get("observation")
    if isinstance(observation, (list, tuple)) and len(observation) >= 2:
        measured_position = _floats(observation[0], 3)
        xyzw = _floats(observation[1], 4)
        if xyzw is not None:
            measured_quaternion_wxyz = [float(xyzw[3]), float(xyzw[0]),
                                        float(xyzw[1]), float(xyzw[2])]

    requested_position = None
    requested_quaternion_wxyz = None
    requested_arm = None
    requested_joint4 = None
    request = _binding(context, "seat_request")
    if request is not None:
        position_arg, quaternion_arg, request_arm_arg = _positional(
            request, ("position", "quaternion_wxyz", "arm"))
        requested_position = _floats(position_arg, 3)
        requested_quaternion_wxyz = _floats(quaternion_arg, 4)
        requested_arm = _arm(request_arm_arg)
        solved = _floats(request.get("observation"), 20)
        if solved is not None:
            requested_joint4 = float(solved[JOINT4_INDEX])

    joint4 = None
    state = _binding(context, "joint_state")
    if state is not None:
        joints = _floats(state.get("observation"), 20)
        if joints is not None:
            joint4 = float(joints[JOINT4_INDEX])

    limits = {"position_m": POSITION_LIMIT_M,
              "seat_depth_m": SEAT_DEPTH_LIMIT_M,
              "orientation_rad": ORIENTATION_LIMIT_RAD,
              "joint4_range_m": [float(JOINT4_RANGE_M[0]),
                                 float(JOINT4_RANGE_M[1])]}
    if not (limits["position_m"] > 0.0 and limits["seat_depth_m"] > 0.0
            and limits["orientation_rad"] > 0.0
            and limits["joint4_range_m"][0] < limits["joint4_range_m"][1]):
        raise InputUnavailable("seat-verification limits out of domain")
    if (measured_position is None and measured_quaternion_wxyz is None
            and requested_position is None and requested_quaternion_wxyz is None
            and joint4 is None):
        raise InputUnavailable(
            "no measured pose, no requested seat pose and no joint4 reading")

    return {
        "requested_seat_pose": {"position_m": requested_position,
                                "quaternion_wxyz": requested_quaternion_wxyz,
                                "arm": requested_arm},
        "measured_tcp_pose": {"position_m": measured_position,
                              "quaternion_wxyz": measured_quaternion_wxyz,
                              "arm": measured_arm},
        "joint4_m": joint4,
        "requested_joint4_m": requested_joint4,
        "limits": limits,
    }
