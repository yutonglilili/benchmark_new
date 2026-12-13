"""Extract one short public pinch window for the graded engagement estimator.

The anchor public capture is a get_current_joint_positions reading taken at the
end of the window, so its 20-D joint state supplies aperture_end_rad from
indices 16 and 17 (left/right Lift2 finger; 0.0 rad is the mechanical closed
limit, 0.0435 rad the open limit).  Every other quantity comes from the declared
bindings, which the Host resolves to the nearest strictly earlier public capture
of the same execution:

* joints_start   -> earlier 20-D joint state, the start of the window.
* tcp_reference  -> earlier measured TCP pose (world position, XYZW quat).
* motion_command -> earlier solve_ik request (world position, WXYZ quat).
* part_panel / part_later -> two earlier estimates of the same door panel taken
  with different public prompts; their public order is derived from the reported
  call gaps and order sequence, never assumed.  If both roles resolve to one
  capture only a single estimate is published and the rotation is unavailable.

tcp_end is published as null: one end-of-window anchor exposes at most one
measured TCP pose, so achieved hand travel is not measurable from prepared
captures and the tool must report it as unavailable rather than invent a zero.
No hidden contact or simulator state is read, no robot call is made and no
observation is invented.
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
        if "__ours_array__" in value or "__ours_type__" in value:
            try:
                from public_codec import restore_public  # type: ignore
                return _plain(restore_public(value))
            except Exception:
                if "__ours_array__" in value:
                    return [_plain(x) for x in value.get("items") or []]
                return value
        return {key: _plain(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(item) for item in value]
    return value


def _vec(value, length):
    """Finite float list of the requested length, or None."""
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
    """Left/right finger aperture (rad) from a 20-D Lift2 joint state."""
    observation = _plain(_observation(binding))
    if isinstance(observation, (list, tuple)) and len(observation) >= 18:
        return _vec(list(observation[16:18]), 2)
    return None


def _part(binding):
    """Segmented door-panel estimate (OBB centre + wxyz quaternion), or None."""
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
    if context.get("operation") != "get_current_joint_positions":
        raise InputUnavailable("anchor is not an end-of-window joint-state reading")
    bindings = context.get("public_bindings")
    if not isinstance(bindings, dict):
        raise InputUnavailable("missing public bindings")

    end = _apertures({"status": "available", "context": context})
    if end is None:
        raise InputUnavailable("anchor joint state carries no finger apertures")
    start_binding = bindings.get("joints_start")
    start = _apertures(start_binding)
    if start is None:
        raise InputUnavailable("no earlier joint-state reading inside the window")

    tcp_pose = None
    tcp_raw = _plain(_observation(bindings.get("tcp_reference")))
    if isinstance(tcp_raw, (list, tuple)) and len(tcp_raw) >= 2:
        position = _vec(tcp_raw[0], 3)
        quaternion = _vec(tcp_raw[1], 4)
        if position is not None and quaternion is not None:
            tcp_pose = {"position_world": position,
                        "quaternion_xyzw": quaternion,
                        "gap_public_calls": _gap(bindings.get("tcp_reference"))}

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
        estimate = _part(bindings.get(role))
        if estimate is None:
            continue
        estimate["gap_public_calls"] = _gap(bindings.get(role))
        estimate["_seq"] = _seq(bindings.get(role))
        parts.append(estimate)
    part_start = part_end = None
    if len(parts) == 1:
        part_start = parts[0]
    elif len(parts) == 2:
        first, second = parts
        same_capture = (first["_seq"] is not None
                        and first["_seq"] == second["_seq"])
        ordered = (not same_capture
                   and first["gap_public_calls"] is not None
                   and second["gap_public_calls"] is not None
                   and first["gap_public_calls"] != second["gap_public_calls"])
        if ordered:
            part_start, part_end = ((first, second)
                                    if first["gap_public_calls"] > second["gap_public_calls"]
                                    else (second, first))
        else:
            part_start = min(parts, key=lambda p: p["gap_public_calls"]
                             if p["gap_public_calls"] is not None else 10 ** 9)
    for estimate in (part_start, part_end):
        if estimate is not None:
            estimate.pop("_seq", None)

    return {
        "arm": 0,
        "aperture_start_rad": start,
        "aperture_end_rad": end,
        "aperture_start_gap": _gap(start_binding),
        "tcp_reference": tcp_pose,
        "tcp_end": None,
        "motion_command": command,
        "part_start": part_start,
        "part_end": part_end,
    }
