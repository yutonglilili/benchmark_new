"""Extract the public window inputs for the graded pinch / articulated estimator.

The anchor public capture is a ``get_current_joint_positions`` reading taken at the
end of the window, so its 20-D joint state supplies ``aperture_end_rad`` (indices 16
and 17, left/right finger).  Every other quantity comes from the declared bindings,
which the Host resolves to the nearest strictly earlier public capture of the same
execution:

* ``joints_start``   -> earlier 20-D joint state: the start of the window.
* ``tcp_reference``  -> earlier measured TCP pose (position + XYZW quaternion).
* ``motion_command`` -> earlier ``solve_ik`` request (position + WXYZ quaternion).
* ``part_panel`` / ``part_later`` -> two earlier segmented-part observations taken
  with different public text prompts; ordering is derived from their public call
  gaps, never assumed, and an estimate outside the window is not used.

No second TCP sample exists at this call pattern, so ``tcp_end`` is published as
null and the consumer-supplied ``tcp_end`` key is passed through when present.
Nothing private is read and no host transport key becomes a business input.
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
    """Finite float tuple of the requested length or None."""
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


def _seq(binding):
    if not isinstance(binding, dict):
        return None
    seq = binding.get("order_seq")
    return seq if isinstance(seq, int) and not isinstance(seq, bool) else None


def _apertures(binding):
    """Left/right finger aperture (radians) from a 20-D joint state."""
    observation = _plain(_observation(binding))
    if isinstance(observation, (list, tuple)) and len(observation) >= 18:
        pair = _vec(observation[16:18], 2)
        if pair is not None:
            return pair
    return None


def _part(binding):
    """Segmented part estimate, or None when the part was not observable."""
    observation = _plain(_observation(binding))
    if not isinstance(observation, (list, tuple)) or len(observation) < 2:
        return None
    center = _vec(observation[0], 3)
    quaternion = _vec(observation[1], 4)
    if center is None or quaternion is None:
        return None
    return {"center_world": center, "quaternion_wxyz": quaternion,
            "gap_public_calls": _gap(binding), "_seq": _seq(binding)}


def _tcp(binding):
    """Measured TCP pose block or None."""
    raw = _plain(_observation(binding))
    if not isinstance(raw, (list, tuple)) or len(raw) < 2:
        return None
    position = _vec(raw[0], 3)
    quaternion = _vec(raw[1], 4)
    gap = _gap(binding)
    if position is None or quaternion is None or gap is None:
        return None
    return {"gap_public_calls": gap, "position_world": position,
            "quaternion_xyzw": quaternion}


def _command(binding):
    """Commanded TCP target block or None."""
    parsed = _arguments(binding)
    if parsed is None:
        return None
    args, kwargs = parsed
    position = _vec(args[0], 3) if len(args) >= 1 else None
    quaternion = _vec(args[1], 4) if len(args) >= 2 else None
    if position is None or quaternion is None:
        position = _vec(kwargs.get("position"), 3)
        quaternion = _vec(kwargs.get("quaternion_wxyz"), 4)
    gap = _gap(binding)
    if position is None or quaternion is None or gap is None:
        return None
    return {"gap_public_calls": gap, "target_position_world": position,
            "target_quaternion_wxyz": quaternion}


def prepare_inputs(context):
    from ours_public_api import InputUnavailable

    if not isinstance(context, dict):
        raise InputUnavailable("missing public context")
    if context.get("operation") != "get_current_joint_positions":
        raise InputUnavailable("anchor is not a joint-state reading")
    bindings = context.get("public_bindings")
    if not isinstance(bindings, dict):
        raise InputUnavailable("missing public bindings")
    end = _apertures({"status": "available", "context": context})
    if end is None:
        raise InputUnavailable("anchor joint state without finger apertures")
    start_binding = bindings.get("joints_start")
    start = _apertures(start_binding)
    start_gap = _gap(start_binding)
    if start is None or start_gap is None:
        raise InputUnavailable("no earlier joint-state reading inside the window")
    if start_gap < 1:
        raise InputUnavailable("start and end aperture come from the same public call")

    tcp_reference = _tcp(bindings.get("tcp_reference"))
    motion_command = _command(bindings.get("motion_command"))

    parts = []
    for role in ("part_panel", "part_later"):
        estimate = _part(bindings.get(role))
        if estimate is None:
            continue
        gap = estimate.get("gap_public_calls")
        if gap is None or gap > start_gap:
            continue  # observed before the window opened: not this window
        parts.append(estimate)
    part_start = part_end = None
    if len(parts) == 1:
        part_start = parts[0]
    elif len(parts) == 2:
        first, second = parts
        first_gap = first.get("gap_public_calls")
        second_gap = second.get("gap_public_calls")
        same_capture = (first.get("_seq") is not None
                        and first.get("_seq") == second.get("_seq"))
        if not same_capture and first_gap is not None and second_gap is not None \
                and first_gap != second_gap:
            part_start, part_end = ((first, second) if first_gap > second_gap
                                    else (second, first))
        else:
            part_start = min(parts, key=lambda p: p.get("gap_public_calls"))
    for estimate in (part_start, part_end):
        if estimate is not None:
            estimate.pop("_seq", None)

    return {
        "arm": 0,
        "aperture_start_rad": list(start),
        "aperture_end_rad": list(end),
        "aperture_start_gap": int(start_gap),
        "tcp_reference": tcp_reference,
        "tcp_end": None,
        "motion_command": motion_command,
        "part_start": part_start,
        "part_end": part_end,
    }
