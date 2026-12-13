"""Extract the public window inputs for the graded pinch / articulated estimator.

The anchor public capture is a ``get_current_joint_positions`` reading taken at the
window end, so its 20-D joint state supplies ``aperture_end_rad`` (indices 16 and
17, the left-gripper pads).  Every other quantity comes from a declared public
binding, resolved by the Host to the nearest strictly earlier returned capture of
the same execution:

* ``joints_start``     -> earlier 20-D joint state: the window-start apertures.
* ``tcp_reference``    -> earlier measured TCP pose (position + XYZW quaternion).
* ``motion_command``   -> earlier ``solve_ik`` request (position + WXYZ quaternion).
* ``part_observation`` -> earlier segmented part estimate (OBB centre + WXYZ).

Public-call gaps are taken from the bindings and never assumed: the anchor's
completion is the window end (gap 0), so a larger gap is an earlier call.  A
quantity the window does not carry is published as null (a missing reading or a
missing pose), never as a default value, so the estimator can name it as
unmeasurable.  ``tcp_end`` and ``part_end`` are published as null: with a joint
reading as the anchor the binding model resolves at most one measured pose and
one part estimate per window, so achieved travel and the articulated rotation
stay named unmeasurables here instead of being invented.  No Host transport key
becomes a business input.
"""

import math

FINGER_LEFT = 16
FINGER_RIGHT = 17


def _plain(value):
    """Decode numpy arrays / replay values into plain JSON-safe data."""
    try:
        import numpy as _np
    except Exception:  # pragma: no cover - numpy is part of the runtime
        _np = None
    if _np is not None and isinstance(value, _np.ndarray):
        return value.tolist()
    if isinstance(value, dict):
        if "__ours_type__" in value or "__ours_array__" in value:
            try:
                from public_codec import restore_public  # type: ignore
                return _plain(restore_public(value))
            except Exception:
                pass
            if "__ours_array__" in value:
                return [_plain(x) for x in value.get("items") or []]
            return value
        return {key: _plain(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(item) for item in value]
    return value


def _num(value):
    """Finite float or None; booleans are not numbers here."""
    if isinstance(value, bool):
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if math.isfinite(out) else None


def _vec(value, length):
    """Finite float list of the requested length, or None."""
    item = _plain(value)
    if not isinstance(item, (list, tuple)) or len(item) != length:
        return None
    out = []
    for entry in item:
        number = _num(entry)
        if number is None:
            return None
        out.append(number)
    return out


def _observation(binding):
    """Decoded public return of an available binding, or None."""
    if not isinstance(binding, dict) or binding.get("status") != "available":
        return None
    context = binding.get("context")
    if not isinstance(context, dict):
        return None
    return context.get("observation")


def _arguments(binding):
    """(args, kwargs) of an available binding's public call, or None."""
    if not isinstance(binding, dict) or binding.get("status") != "available":
        return None
    context = binding.get("context")
    if not isinstance(context, dict):
        return None
    args = _plain(context.get("args")) or []
    kwargs = _plain(context.get("kwargs")) or {}
    return (args if isinstance(args, list) else [],
            kwargs if isinstance(kwargs, dict) else {})


def _gap(binding):
    """Public-call gap of an available binding, else None (unknown, not zero)."""
    if not isinstance(binding, dict):
        return None
    gap = binding.get("public_call_gap")
    if isinstance(gap, bool) or not isinstance(gap, int) or gap < 0:
        return None
    return gap


def _apertures(observation):
    """[left, right] pad apertures in radians; a null entry is a missing reading."""
    item = _plain(observation)
    if isinstance(item, (list, tuple)) and len(item) > FINGER_RIGHT:
        pair = _vec([item[FINGER_LEFT], item[FINGER_RIGHT]], 2)
        if pair is not None:
            return pair
    return [None, None]


def _pose(binding, quaternion_key):
    """Measured pose block (position + declared quaternion order + gap) or None."""
    observation = _plain(_observation(binding))
    if not isinstance(observation, (list, tuple)) or len(observation) < 2:
        return None
    position = _vec(observation[0], 3)
    quaternion = _vec(observation[1], 4)
    if position is None or quaternion is None:
        return None
    return {"position_world": position,
            quaternion_key: quaternion,
            "gap_public_calls": _gap(binding)}


def _part(binding):
    """Segmented part estimate (OBB centre + WXYZ quaternion + gap) or None."""
    observation = _plain(_observation(binding))
    if not isinstance(observation, (list, tuple)) or len(observation) < 2:
        return None
    centre = _vec(observation[0], 3)
    quaternion = _vec(observation[1], 4)
    if centre is None or quaternion is None:
        return None
    return {"center_world": centre,
            "quaternion_wxyz": quaternion,
            "gap_public_calls": _gap(binding)}


def _command(binding):
    """Commanded TCP target issued with solve_ik (position + WXYZ + gap) or None."""
    parsed = _arguments(binding)
    if parsed is None:
        return None
    args, kwargs = parsed
    position = _vec(args[0], 3) if len(args) >= 1 else None
    quaternion = _vec(args[1], 4) if len(args) >= 2 else None
    if position is None:
        position = _vec(kwargs.get("position"), 3)
    if quaternion is None:
        quaternion = _vec(kwargs.get("quaternion_wxyz"), 4)
    if position is None or quaternion is None:
        return None
    return {"target_position_world": position,
            "target_quaternion_wxyz": quaternion,
            "gap_public_calls": _gap(binding)}


def prepare_inputs(context):
    from ours_public_api import InputUnavailable

    if not isinstance(context, dict):
        raise InputUnavailable("missing public context")
    if context.get("operation") != "get_current_joint_positions":
        raise InputUnavailable("anchor is not a joint-state reading")
    bindings = context.get("public_bindings")
    if not isinstance(bindings, dict):
        raise InputUnavailable("missing public bindings")

    end = _apertures(context.get("observation"))
    start_binding = bindings.get("joints_start")
    start_gap = _gap(start_binding)
    if start_gap is None:
        raise InputUnavailable("no earlier joint-state reading: window start unavailable")
    start = _apertures(_observation(start_binding))

    return {
        "arm": 0,
        "aperture_start_rad": start,
        "aperture_end_rad": end,
        "aperture_start_gap": int(start_gap),
        "tcp_reference": _pose(bindings.get("tcp_reference"), "quaternion_xyzw"),
        "tcp_end": None,
        "motion_command": _command(bindings.get("motion_command")),
        "part_start": _part(bindings.get("part_observation")),
        "part_end": None,
    }
