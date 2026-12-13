"""Public window extraction for the graded pinch / articulated-motion estimator.

The anchor public capture is a ``get_current_joint_positions`` reading taken at
the end of the window: its 20-D joint state supplies ``aperture_end_rad``
(indices 16 and 17, left/right finger pad) at public-call gap 0.  The declared
bindings supply earlier public captures of the same execution:

* ``joints_start``   -> the previous 20-D joint state: ``aperture_start_rad``
  plus ``aperture_start_gap``, the window start.
* ``tcp_reference``  -> the nearest earlier measured TCP pose (world position +
  XYZW quaternion) with its own public-call gap.
* ``motion_command`` -> the nearest earlier ``solve_ik`` request (world position
  + WXYZ quaternion): the commanded TCP target with its gap.
* ``part_start``     -> the nearest earlier segmented part estimate
  (``get_object_pose``: OBB centre + WXYZ quaternion).

Only public returned values are read: no host transport key becomes a business
input and no observation is invented.  A window without an end or start
aperture reading is not preparable (InputUnavailable).  ``tcp_end`` and
``part_end`` stay null, because one anchor capture cannot carry a second
measured TCP pose or a second part estimate; achieved displacement, the
displacement ratio, the articulated rotation and the hinge radius must then be
reported by the tool as named unavailabilities instead of numbers.
"""


def _plain(value):
    """Decode numpy arrays / replay values / tuples into plain JSON-safe data."""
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


def _vec(value, length):
    """Finite float list of the requested length, else None."""
    item = _plain(value)
    if not isinstance(item, (list, tuple)) or len(item) != length:
        return None
    out = []
    for entry in item:
        if isinstance(entry, bool) or not isinstance(entry, (int, float)):
            return None
        out.append(float(entry))
    return out


def _sequence(value, minimum):
    """Flat numeric sequence of at least ``minimum`` entries, else None."""
    item = _plain(value)
    if isinstance(item, dict):
        for key in ("joint_positions", "positions", "values", "observation"):
            if key in item:
                item = _plain(item[key])
                break
    if isinstance(item, (list, tuple)) and len(item) >= minimum:
        return item
    return None


def _observation(binding):
    if not isinstance(binding, dict) or binding.get("status") != "available":
        return None
    context = binding.get("context")
    if not isinstance(context, dict):
        return None
    return context.get("observation")


def _arguments(binding):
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
    if not isinstance(binding, dict):
        return None
    gap = binding.get("public_call_gap")
    if isinstance(gap, bool) or not isinstance(gap, int) or gap < 0:
        return None
    return gap


def _apertures(binding):
    """Left/right finger aperture in radians from a 20-D joint state."""
    state = _sequence(_observation(binding), 18)
    if state is None:
        return None
    pair = _vec(list(state[16:18]), 2)
    return pair


def _tcp_pose(binding):
    """Measured TCP world pose block, or None when it was not read."""
    raw = _plain(_observation(binding))
    if not isinstance(raw, (list, tuple)) or len(raw) < 2:
        return None
    position = _vec(raw[0], 3)
    quaternion = _vec(raw[1], 4)
    if position is None or quaternion is None:
        return None
    return {"gap_public_calls": _gap(binding),
            "position_world": position,
            "quaternion_xyzw": quaternion}


def _command(binding):
    """Commanded TCP target block parsed from the read-only solve_ik request."""
    parsed = _arguments(binding)
    if parsed is None:
        return None
    args, kwargs = parsed
    position = _vec(args[0], 3) if len(args) >= 1 else None
    quaternion = _vec(args[1], 4) if len(args) >= 2 else None
    if position is None or quaternion is None:
        position = _vec(kwargs.get("position"), 3)
        quaternion = _vec(kwargs.get("quaternion_wxyz"), 4)
    if position is None or quaternion is None:
        return None
    return {"gap_public_calls": _gap(binding),
            "target_position_world": position,
            "target_quaternion_wxyz": quaternion}


def _part(binding):
    """Segmented part estimate (OBB centre + WXYZ quaternion), or None."""
    raw = _plain(_observation(binding))
    if not isinstance(raw, (list, tuple)) or len(raw) < 2:
        return None
    centre = _vec(raw[0], 3)
    quaternion = _vec(raw[1], 4)
    if centre is None or quaternion is None:
        return None
    return {"gap_public_calls": _gap(binding),
            "center_world": centre,
            "quaternion_wxyz": quaternion}


def prepare_inputs(context):
    from ours_public_api import InputUnavailable

    if not isinstance(context, dict):
        raise InputUnavailable("missing public context")
    if context.get("operation") != "get_current_joint_positions":
        raise InputUnavailable("anchor is not a joint-state reading")
    end = _apertures({"status": "available", "context": context})
    if end is None:
        raise InputUnavailable("anchor joint state without finger apertures")
    bindings = context.get("public_bindings")
    if not isinstance(bindings, dict):
        raise InputUnavailable("missing public bindings")
    start_binding = bindings.get("joints_start")
    start = _apertures(start_binding)
    if start is None:
        raise InputUnavailable("no earlier joint-state reading inside the window")

    return {
        "arm": 0,
        "aperture_start_rad": start,
        "aperture_end_rad": end,
        "aperture_start_gap": _gap(start_binding),
        "tcp_reference": _tcp_pose(bindings.get("tcp_reference")),
        "tcp_end": None,
        "motion_command": _command(bindings.get("motion_command")),
        "part_start": _part(bindings.get("part_start")),
        "part_end": None,
    }
