"""Extract one recorded grasp_object public request into the frozen p02 inputs.

Only the recorded call arguments are used (the requested pregrasp/grasp pose
pair, the descriptive object label and the arm index).  The recorded result,
contacts, phase flags and durations are deliberately discarded so the answer
cannot be copied from the previous attempt.
"""
import math


def _numbers(value, size):
    """Finite float list of an exact length from a decoded public ndarray/list."""
    import numpy as np

    array = np.asarray(value, dtype=float).reshape(-1)
    if array.size != size:
        raise ValueError("recorded vector does not have " + str(size) + " entries")
    out = [float(x) for x in array]
    if not all(math.isfinite(x) for x in out):
        raise ValueError("recorded pose geometry is not finite")
    return out


def _pose(value):
    """(position, quaternion) of one recorded (position, quaternion_xyzw) pair."""
    if isinstance(value, dict):
        position = value.get("position")
        quaternion = value.get("quaternion")
        if quaternion is None:
            quaternion = value.get("quaternion_xyzw")
    elif isinstance(value, (list, tuple)):
        if len(value) != 2:
            raise ValueError("recorded pose pair is not (position, quaternion)")
        position, quaternion = value[0], value[1]
    else:
        raise ValueError("unexpected recorded pose value")
    return _numbers(position, 3), _numbers(quaternion, 4)


def prepare_inputs(context):
    """Decoded public context -> the frozen p02 input_schema dictionary."""
    if not isinstance(context, dict):
        raise ValueError("recorded public context must be an object")
    args = list(context.get("args") or [])
    kwargs = context.get("kwargs") or {}
    if len(args) < 2:
        raise ValueError("recorded grasp_object call lacks the pose pair")
    pregrasp_position, pregrasp_quaternion = _pose(args[0])
    grasp_position, grasp_quaternion = _pose(args[1])
    label = args[2] if len(args) > 2 else kwargs.get("object_name")
    arm = args[3] if len(args) > 3 else kwargs.get("arm", 0)
    if not isinstance(label, str) or not label.strip():
        raise ValueError("recorded grasp_object call has no object label")
    if isinstance(arm, bool) or not isinstance(arm, int) or arm < 0:
        raise ValueError("recorded grasp_object arm index is invalid")
    return {
        "object_label": label,
        "arm": int(arm),
        "pregrasp_position_world": pregrasp_position,
        "pregrasp_quaternion_xyzw": pregrasp_quaternion,
        "grasp_position_world": grasp_position,
        "grasp_quaternion_xyzw": grasp_quaternion,
    }
