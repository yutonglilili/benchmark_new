"""Extract the public window inputs for the graded pinch/articulated estimator.

The anchor public capture is a ``get_current_joint_positions`` reading taken at the
end of the window, so its 20-D joint state supplies ``aperture_end_rad`` (indices 16
and 17, left/right finger) and ``aperture_end_gap`` (the anchor itself, gap 0).

Every other quantity comes from the declared bindings, which the Host resolves to
the nearest strictly earlier returned public capture of the same execution:

* ``joints_start``   -> earlier 20-D joint state, the start of the window.
* ``tcp_reference``  -> earlier measured TCP pose (position + XYZW quaternion).
* ``motion_command`` -> earlier ``solve_ik`` request (position + WXYZ quaternion).
* ``part_panel`` / ``part_later`` -> two earlier segmented-part observations; their
  order is derived from the published public-call gap, never assumed.

A missing optional binding stays null: no quantity is invented for it. Only a window
that carries no ordered aperture reading at all is unavailable as a public input.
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
    return args if isinstance(args, list) else [], kwargs if isinstance(kwargs, dict) else {}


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
    """Left/right pad aperture from a 20-D joint state (indices 16 and 17)."""
    observation = _plain(_observation(binding))
    if isinstance(observation, (list, tuple)) and len(observation) >= 18:
        pair = _vec(observation[16:18], 2)
        if pair is not None:
            return [pair[0], pair[1]]
    return None


def _part(binding):
    """Segmented part estimate (center + WXYZ quaternion), or None."""
    observation = _plain(_observation(binding))
    if not isinstance(observation, (list, tuple)) or len(observation) < 2:
        return None
    center = _vec(observation[0], 3)
    quaternion = _vec(observation[1], 4)
    if center is None or quaternion is None:
        return None
    return {"center_world": center, "quaternion_wxyz": quaternion}


def prepare_inputs(context):
    from ours_public_api import InputUnavailable

    if not isinstance(context, dict):
        raise InputUnavailable("missing public context")
    anchor = context.get("operation")
    bindings = context.get("public_bindings")
    if not isinstance(bindings, dict):
        raise InputUnavailable("missing public bindings")
    if anchor != "get_current_joint_positions":
        raise InputUnavailable("anchor is not a joint-state reading")
    end = _apertures({"status": "available", "context": context})
    if end is None:
        raise InputUnavailable("anchor joint state without pad apertures")

    start_binding = bindings.get("joints_start")
    start = _apertures(start_binding)
    if start is None:
        raise InputUnavailable("no ordered earlier joint-state reading for the window start")
    start_gap = _gap(start_binding)
    if start_gap is None:
        raise InputUnavailable("window-start reading carries no public-call order")

    # Measured TCP pose at the window start: the only TCP sample this window has.
    tcp_pose = None
    tcp_raw = _plain(_observation(bindings.get("tcp_reference")))
    if isinstance(tcp_raw, (list, tuple)) and len(tcp_raw) >= 2:
        position = _vec(tcp_raw[0], 3)
        quaternion = _vec(tcp_raw[1], 4)
        if position is not None and quaternion is not None:
            tcp_pose = {"position_world": position,
                        "quaternion_xyzw": quaternion,
                        "gap_public_calls": _gap(bindings.get("tcp_reference"))}

    # Commanded TCP target attributable to this window (solve_ik request).
    command = None
    parsed = _arguments(bindings.get("motion_command"))
    if parsed is not None:
        args, kwargs = parsed
        position = _vec(args[0], 3) if len(args) >= 1 else None
        quaternion = _vec(args[1], 4) if len(args) >= 2 else None
        if position is None or quaternion is None:
            position = _vec(kwargs.get("position"), 3)
            quaternion = _vec(kwargs.get("quaternion_wxyz"), 4)
        if position is not None and quaternion is not None:
            command = {"target_position_world": position,
                       "target_quaternion_wxyz": quaternion,
                       "gap_public_calls": _gap(bindings.get("motion_command"))}

    parts = []
    for role in ("part_panel", "part_later"):
        binding = bindings.get(role)
        estimate = _part(binding)
        if estimate is None:
            continue
        estimate["gap_public_calls"] = _gap(binding)
        estimate["_seq"] = _seq(binding)
        parts.append(estimate)
    part_start = part_end = None
    if len(parts) == 1:
        part_start = parts[0]
    elif len(parts) == 2:
        first, second = parts
        first_gap, second_gap = first.get("gap_public_calls"), second.get("gap_public_calls")
        same_capture = first["_seq"] is not None and first["_seq"] == second["_seq"]
        ordered = (not same_capture and first_gap is not None
                   and second_gap is not None and first_gap != second_gap)
        if ordered:
            part_start, part_end = (first, second) if first_gap > second_gap else (second, first)
        else:
            # Two prompts matched one moment: the window cannot order them, so no
            # articulated rotation is defined from them and only one is published.
            part_start = min(parts, key=lambda p: p["gap_public_calls"]
                             if p.get("gap_public_calls") is not None else 10 ** 9)
    for estimate in (part_start, part_end):
        if estimate is not None:
            estimate.pop("_seq", None)

    return {
        "arm": 0,
        "aperture_start_rad": start,
        "aperture_end_rad": end,
        "aperture_start_gap": start_gap,
        "aperture_end_gap": 0,
        "tcp_reference": tcp_pose,
        "motion_command": command,
        "part_start": part_start,
        "part_end": part_end,
    }
