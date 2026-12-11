"""Extract one public telemetry window for the graded pinch estimator.

The anchor public capture is a ``get_current_joint_positions`` reading taken at the
window end, so its 20-D joint state supplies ``aperture_end_rad`` (indices 16 and
17, left/right finger joints).  Everything else comes from the declared bindings,
which the Host resolves to the nearest strictly earlier returned public capture of
the same execution:

* ``joints_start``   -> earlier 20-D joint state, the window start aperture.
* ``tcp_reference``  -> earlier measured TCP pose (position + XYZW quaternion).
* ``motion_command`` -> earlier commanded TCP target (``solve_ik`` world position
  with a WXYZ quaternion, or an executed ``move_hand`` target whose XYZW
  quaternion is converted to the interface WXYZ order).
* ``part_before``    -> earlier segmented part estimate (visible OBB centre and
  WXYZ quaternion).

Ordering is always taken from the public call gaps the Host publishes; nothing is
assumed from call order and no private value becomes a tool input.  A missing
binding stays null, never zero.
"""

import numpy as np


def _observation(binding):
    if not isinstance(binding, dict) or binding.get("status") != "available":
        return None
    context = binding.get("context")
    if not isinstance(context, dict):
        return None
    return context.get("observation")


def _arguments(binding):
    if not isinstance(binding, dict) or binding.get("status") != "available":
        return None, None
    context = binding.get("context")
    if not isinstance(context, dict):
        return None, None
    args = context.get("args")
    kwargs = context.get("kwargs")
    args = list(args) if isinstance(args, (list, tuple)) else []
    kwargs = kwargs if isinstance(kwargs, dict) else {}
    return args, kwargs


def _gap(binding):
    if not isinstance(binding, dict):
        return None
    gap = binding.get("public_call_gap")
    if isinstance(gap, bool) or not isinstance(gap, int) or gap < 0:
        return None
    return int(gap)


def _vec(value, length):
    try:
        array = np.asarray(value, dtype=float).reshape(-1)
    except (TypeError, ValueError):
        return None
    if array.size != length or not np.isfinite(array).all():
        return None
    return [float(item) for item in array]


def _apertures(observation):
    """Left/right finger aperture (radians) from a 20-D joint state."""
    try:
        array = np.asarray(observation, dtype=float).reshape(-1)
    except (TypeError, ValueError):
        return None
    if array.size < 18 or not np.isfinite(array[16:18]).all():
        return None
    return [float(array[16]), float(array[17])]


def _pose_from_observation(observation):
    if not isinstance(observation, (list, tuple)) or len(observation) < 2:
        return None
    position = _vec(observation[0], 3)
    quaternion = _vec(observation[1], 4)
    if position is None or quaternion is None:
        return None
    return position, quaternion


def _operation(binding):
    if not isinstance(binding, dict):
        return None
    context = binding.get("context")
    if isinstance(context, dict) and isinstance(context.get("operation"), str):
        return context["operation"]
    entry = binding.get("entry")
    if isinstance(entry, dict):
        return entry.get("operation")
    return None


def _command(binding):
    """Commanded target position and WXYZ quaternion from the command capture.

    ``solve_ik`` publishes ``(position, quaternion_wxyz, ...)``; an executed
    ``move_hand`` publishes ``((position, quaternion_xyzw), arm)``.
    """
    args, kwargs = _arguments(binding)
    args = list(args or [])
    kwargs = kwargs or {}
    operation = _operation(binding)
    position = quaternion = None
    order = "wxyz"
    if args:
        first = args[0]
        if isinstance(first, (list, tuple)) and len(first) == 2:
            position = _vec(first[0], 3)
            quaternion = _vec(first[1], 4)
            order = "xyzw"
        else:
            position = _vec(first, 3)
            if len(args) >= 2:
                quaternion = _vec(args[1], 4)
                order = "wxyz" if operation != "move_hand" else "xyzw"
    if position is None:
        raw = kwargs.get("target_pose")
        if isinstance(raw, (list, tuple)) and len(raw) == 2:
            position = _vec(raw[0], 3)
            quaternion = _vec(raw[1], 4)
            order = "xyzw"
        else:
            position = _vec(kwargs.get("position"), 3)
            quaternion = _vec(kwargs.get("quaternion_wxyz"), 4)
            order = "wxyz"
    if position is None:
        return None
    return position, quaternion, order


def _xyzw_to_wxyz(quaternion):
    if quaternion is None:
        return None
    x, y, z, w = quaternion
    return [float(w), float(x), float(y), float(z)]


def _part(binding):
    observation = _observation(binding)
    if not isinstance(observation, (list, tuple)) or len(observation) < 2:
        return None
    center = _vec(observation[0], 3)
    quaternion = _vec(observation[1], 4)
    if center is None or quaternion is None:
        return None
    return {"gap_public_calls": _gap(binding),
            "center_world": center,
            "quaternion_wxyz": quaternion}


def prepare_inputs(context):
    from ours_public_api import InputUnavailable

    if not isinstance(context, dict):
        raise InputUnavailable("missing public context")
    if context.get("operation") != "get_current_joint_positions":
        raise InputUnavailable("anchor is not a joint-state reading")
    end = _apertures(context.get("observation"))
    if end is None:
        raise InputUnavailable("anchor joint state without finger apertures")

    bindings = context.get("public_bindings")
    if not isinstance(bindings, dict):
        raise InputUnavailable("missing public bindings")
    start_binding = bindings.get("joints_start")
    start = _apertures(_observation(start_binding))
    if start is None:
        raise InputUnavailable("no earlier joint-state reading inside the window")

    tcp = None
    tcp_binding = bindings.get("tcp_reference")
    parsed = _pose_from_observation(_observation(tcp_binding))
    if parsed is not None:
        tcp = {"gap_public_calls": _gap(tcp_binding),
               "position_world": parsed[0],
               "quaternion_xyzw": parsed[1]}

    command = None
    command_binding = bindings.get("motion_command")
    parsed = _command(command_binding)
    quaternion_wxyz = None
    if parsed is not None and parsed[1] is not None:
        quaternion_wxyz = _xyzw_to_wxyz(parsed[1]) if parsed[2] == "xyzw" else parsed[1]
    if parsed is not None and quaternion_wxyz is not None:
        command = {"gap_public_calls": _gap(command_binding),
                   "target_position_world": parsed[0],
                   "target_quaternion_wxyz": quaternion_wxyz}

    part = _part(bindings.get("part_before"))

    return {
        "arm": 0,
        "aperture_start_rad": start,
        "aperture_end_rad": end,
        "aperture_start_gap": _gap(start_binding),
        "tcp_reference": tcp,
        "motion_command": command,
        "part_start": part,
        "part_end": None,
    }
