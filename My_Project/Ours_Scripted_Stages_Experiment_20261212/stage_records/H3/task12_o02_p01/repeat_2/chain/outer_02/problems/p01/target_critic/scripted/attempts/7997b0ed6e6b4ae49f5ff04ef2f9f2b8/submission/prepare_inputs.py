"""Extract the public window inputs of the graded pinch / articulated estimator.

The anchor public capture is a ``get_current_joint_positions`` reading taken at
the window end, so its 20-D joint state supplies ``aperture_end_rad`` (indices 16
and 17, left and right finger).  Every other quantity comes from the declared
bindings, which the Host resolves to the nearest strictly earlier public capture
of the same execution:

* ``joints_start``   -> earlier 20-D joint state: the window start reading.
* ``tcp_reference``  -> earlier measured TCP pose (position_world, quaternion_xyzw).
* ``motion_command`` -> earlier ``solve_ik`` target (position, quaternion_wxyz).
* ``part_panel`` / ``part_later`` -> earlier segmented-part estimates; their time
  order comes from their public-call gaps, never from the role name.

``tcp_end`` is an optional end-of-window measured TCP pose.  The current consumer
reads no TCP pose after the window end, so nothing is bound there, the field stays
null, and the estimator reports achieved travel as a named unavailability instead
of inventing a zero.  Only a capture provably later than ``tcp_reference`` (a
strictly smaller public-call gap) is ever passed through.

Nothing private is read and no Host transport key becomes a business input.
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
    """List of exactly ``length`` floats, or None."""
    item = _plain(value)
    if not isinstance(item, (list, tuple)) or len(item) != length:
        return None
    out = []
    for entry in item:
        if isinstance(entry, bool) or not isinstance(entry, (int, float)):
            return None
        out.append(float(entry))
    return out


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
    """Left/right finger aperture (radians) from a 20-D joint state."""
    observation = _plain(_observation(binding))
    if not isinstance(observation, (list, tuple)) or len(observation) < 18:
        return None
    return _vec(observation[16:18], 2)


def _tcp(binding):
    """Measured TCP pose (position_world + XYZW quaternion) with its gap."""
    observation = _plain(_observation(binding))
    if not isinstance(observation, (list, tuple)) or len(observation) < 2:
        return None
    position = _vec(observation[0], 3)
    quaternion = _vec(observation[1], 4)
    if position is None or quaternion is None:
        return None
    return {"gap_public_calls": _gap(binding),
            "position_world": position,
            "quaternion_xyzw": quaternion}


def _command(binding):
    """Commanded TCP target issued through solve_ik, with its gap."""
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
    observation = _plain(_observation(binding))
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
    bindings = context.get("public_bindings")
    if not isinstance(bindings, dict):
        raise InputUnavailable("missing declared public bindings")
    end = _apertures({"status": "available", "context": context})
    if end is None:
        raise InputUnavailable("anchor joint state without left/right finger apertures")
    start_binding = bindings.get("joints_start")
    start = _apertures(start_binding)
    if start is None:
        raise InputUnavailable("no earlier joint-state reading for the window start")

    reference = _tcp(bindings.get("tcp_reference"))
    later = _tcp(bindings.get("tcp_end"))
    tcp_end = None
    if reference is not None and later is not None:
        ref_gap = reference.get("gap_public_calls")
        end_gap = later.get("gap_public_calls")
        if ref_gap is not None and end_gap is not None and end_gap < ref_gap:
            tcp_end = later

    parts = []
    for role in ("part_panel", "part_later"):
        binding = bindings.get(role)
        estimate = _part(binding)
        if estimate is None:
            continue
        estimate["_seq"] = binding.get("order_seq") if isinstance(binding, dict) else None
        parts.append(estimate)
    part_start = None
    part_end = None
    if len(parts) == 1:
        part_start = parts[0]
    elif len(parts) == 2:
        first, second = parts
        first_gap, second_gap = first.get("gap_public_calls"), second.get("gap_public_calls")
        same_capture = (first["_seq"] is not None and first["_seq"] == second["_seq"])
        distinct_order = (not same_capture and first_gap is not None
                          and second_gap is not None and first_gap != second_gap)
        if distinct_order:
            part_start, part_end = ((first, second) if first_gap > second_gap
                                    else (second, first))
        else:
            # Two prompts matched one moment: the window cannot order them, so no
            # rotation is measurable and only a single estimate is published.
            part_start = first
    for estimate in (part_start, part_end):
        if estimate is not None:
            estimate.pop("_seq", None)

    return {
        "arm": 0,
        "aperture_start_rad": start,
        "aperture_end_rad": end,
        "aperture_start_gap": _gap(start_binding),
        "tcp_reference": reference,
        "tcp_end": tcp_end,
        "motion_command": _command(bindings.get("motion_command")),
        "part_start": part_start,
        "part_end": part_end,
    }
