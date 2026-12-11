"""Extract the public pinch-window inputs for the engagement/articulated estimator.

The anchor public capture is a ``get_current_joint_positions`` reading taken at the
end of the window, so its 20-D joint state supplies ``aperture_end_rad`` (indices 16
and 17, left/right finger).  Every other quantity comes from the declared bindings,
which the Host resolves to the nearest strictly earlier public capture of the same
execution:

* ``joints_start``  -> earlier 20-D joint state, the start of the window.
* ``tcp_reference`` -> earlier measured TCP pose (position + XYZW quaternion).
* ``motion_command``-> earlier ``solve_ik`` request (position + WXYZ quaternion).
* ``part_panel`` / ``part_later`` -> two segmented-part observations of the same
  target prompt; ordering is derived from their public call gaps, never assumed.

``tcp_end`` is only published when a distinct measured TCP pose from after the
command and before the window end is available; the current consumer call pattern
does not create one, so it stays null instead of being fabricated from the start
pose (a fabricated end pose would report a measured zero travel).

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
        value_f = float(entry)
        if value_f != value_f or value_f in (float("inf"), float("-inf")):
            return None
        out.append(value_f)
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
    """Left/right finger aperture (radians) from a 20-D joint state."""
    observation = _plain(_observation(binding))
    if isinstance(observation, (list, tuple)) and len(observation) >= 18:
        pair = _vec(observation[16:18], 2)
        if pair is None:
            return None
        return [pair[0], pair[1]]
    return None


def _pose(position, quaternion, gap):
    if position is None or quaternion is None:
        return None
    return {"position_world": position,
            "quaternion_xyzw": quaternion,
            "gap_public_calls": gap}


def _entity(binding):
    """Public segmentation target of a part observation, used only to compare two
    part estimates; never guessed when the call carries no prompt."""
    if not isinstance(binding, dict):
        return None
    context = binding.get("context")
    if not isinstance(context, dict):
        return None
    label = context.get("target_entity")
    if isinstance(label, str) and label.strip():
        return label.strip().lower()
    parsed = _arguments(binding)
    if parsed is None:
        return None
    args, kwargs = parsed
    for candidate in (args[0] if args else None, kwargs.get("object_name")):
        if isinstance(candidate, str) and candidate.strip():
            return candidate.strip().lower()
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
        raise InputUnavailable("anchor joint state without finger apertures")
    start_binding = bindings.get("joints_start")
    start = _apertures(start_binding)
    if start is None:
        raise InputUnavailable("no earlier joint-state reading inside the window")

    tcp_binding = bindings.get("tcp_reference")
    tcp_reference = None
    tcp_raw = _plain(_observation(tcp_binding))
    if isinstance(tcp_raw, (list, tuple)) and len(tcp_raw) >= 2:
        tcp_reference = _pose(_vec(tcp_raw[0], 3), _vec(tcp_raw[1], 4), _gap(tcp_binding))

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

    # Optional post-command measured TCP pose.  Only published when it is a
    # distinct, strictly later public capture than the window-start pose.
    tcp_end = None
    end_raw = _plain(_observation(bindings.get("tcp_end")))
    end_gap = _gap(bindings.get("tcp_end"))
    if isinstance(end_raw, (list, tuple)) and len(end_raw) >= 2 and tcp_reference is not None:
        ref_gap = tcp_reference.get("gap_public_calls")
        candidate = _pose(_vec(end_raw[0], 3), _vec(end_raw[1], 4), end_gap)
        if (candidate is not None and end_gap is not None and ref_gap is not None
                and end_gap < ref_gap and candidate["position_world"] != tcp_reference["position_world"]):
            tcp_end = candidate

    parts = []
    for role in ("part_panel", "part_later"):
        binding = bindings.get(role)
        estimate = _part(binding)
        if estimate is None:
            continue
        estimate["gap_public_calls"] = _gap(binding)
        estimate["_seq"] = _seq(binding)
        estimate["_entity"] = _entity(binding)
        parts.append(estimate)

    part_start = part_end = None
    if len(parts) == 1:
        part_start = parts[0]
    elif len(parts) == 2:
        first, second = parts
        first_gap, second_gap = first.get("gap_public_calls"), second.get("gap_public_calls")
        same_capture = first["_seq"] is not None and first["_seq"] == second["_seq"]
        same_target = (first["_entity"] is not None and first["_entity"] == second["_entity"])
        ordered = (not same_capture and same_target and first_gap is not None
                   and second_gap is not None and first_gap != second_gap)
        if ordered:
            part_start, part_end = (first, second) if first_gap > second_gap else (second, first)
        else:
            # Two different segmentation targets (or one moment) cannot define an
            # articulated rotation, so only the earlier single estimate is published.
            ranked = sorted(parts, key=lambda p: (p.get("gap_public_calls") is None,
                                                  -(p.get("gap_public_calls") or 0)))
            part_start = ranked[0]
    for estimate in (part_start, part_end):
        if estimate is not None:
            estimate.pop("_seq", None)
            estimate.pop("_entity", None)

    return {
        "arm": 0,
        "aperture_start_rad": start,
        "aperture_end_rad": end,
        "aperture_start_gap": _gap(start_binding),
        "tcp_reference": tcp_reference,
        "motion_command": command,
        "tcp_end": tcp_end,
        "part_start": part_start,
        "part_end": part_end,
    }
