"""Decode one recorded lift2.solve_ik context into the frozen joint-target audit input.

Only recorded public values are copied: the requested world-frame IK position,
the requested wxyz quaternion in the solve_ik interface order, the recorded arm
index and include_lift flag, and the returned 20-D joint target entry by entry.
Nothing is normalised, clipped into range, reordered or defaulted; a result that
is not a finite joint target is refused instead of being repaired.
"""
import math

try:  # published public signal, shared with the Host
    from ours_public_api import InputUnavailable
except ImportError:  # offline copy so the preparer stays importable on its own
    class InputUnavailable(ValueError):
        pass

OPERATION = "solve_ik"


def _argument(context, name, position):
    kwargs = context.get("kwargs") or {}
    if isinstance(kwargs, dict) and name in kwargs:
        return kwargs[name]
    args = context.get("args") or []
    if isinstance(args, (list, tuple)) and len(args) > position:
        return args[position]
    return None


def _vector(value, field, length):
    """Recorded finite numeric vector copied unchanged, entry order preserved."""
    if hasattr(value, "tolist") and not isinstance(value, (list, tuple)):
        value = value.tolist()
    if not isinstance(value, (list, tuple)) or len(value) != length:
        raise InputUnavailable("recorded " + field + " is not a " + str(length) + "-entry vector")
    numbers = []
    for item in value:
        if hasattr(item, "item") and hasattr(item, "dtype"):
            item = item.item()
        if isinstance(item, bool) or not isinstance(item, (int, float)):
            raise InputUnavailable("recorded " + field + " contains a non-numeric entry")
        number = float(item)
        if not math.isfinite(number):
            raise InputUnavailable("recorded " + field + " contains a non-finite entry")
        numbers.append(number)
    return numbers


def _target(value):
    """Returned complete joint target copied entry by entry."""
    if hasattr(value, "tolist") and not isinstance(value, (list, tuple)):
        value = value.tolist()
    if not isinstance(value, (list, tuple)) or not value:
        raise InputUnavailable("recorded solve_ik result is not a nonempty joint target")
    return _vector(value, "target_joint_positions", len(value))


def _index(value, field):
    if isinstance(value, bool) or not isinstance(value, int):
        raise InputUnavailable("recorded " + field + " is missing or not an integer")
    if value < 0:
        raise InputUnavailable("recorded " + field + " is negative")
    return int(value)


def prepare_inputs(context):
    if not isinstance(context, dict):
        raise InputUnavailable("public context must be an object")
    if context.get("operation") != OPERATION:
        raise InputUnavailable("context is not a recorded " + OPERATION + " call")
    include_lift = (context.get("kwargs") or {}).get("include_lift", True)
    if not isinstance(include_lift, bool):
        raise InputUnavailable("recorded include_lift is not a boolean")
    return {
        "position_world": _vector(_argument(context, "position", 0), "position", 3),
        "quaternion_wxyz": _vector(_argument(context, "quaternion_wxyz", 1), "quaternion_wxyz", 4),
        "arm": _index(_argument(context, "arm", 2), "arm"),
        "include_lift": include_lift,
        "target_joint_positions": _target(context.get("observation")),
    }
