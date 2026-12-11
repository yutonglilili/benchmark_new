"""Extract one public grasp/pull window for the engagement estimator.

The anchor public capture is a ``get_current_joint_positions`` reading at the
window end, so its 20-D joint state supplies ``aperture_end_rad`` (left-gripper
finger indices 16 and 17).  Every other quantity comes from the declared public
bindings, which the Host resolves to the nearest strictly earlier returned
capture of the same execution:

* ``joints_start``   -> earlier 20-D joint state, the window start.
* ``tcp_reference``  -> earlier measured TCP pose (position + XYZW quaternion).
* ``motion_command`` -> earlier ``solve_ik`` request (target position + WXYZ).
* ``part_before`` / ``part_after`` -> segmented-part observations taken with two
  public door prompts; ordering comes from their public call gaps, never assumed.

No end-of-window TCP pose exists in these windows, so ``tcp_end`` is null and
achieved displacement stays unmeasured.  Nothing private is read and no host
transport key becomes a business input.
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
    """Finite float list of the requested length or None."""
    item = _plain(value)
    if not isinstance(item, (list, tuple)) or len(item) != length:
        return None
    out = []
    for entry in item:
        if isinstance(entry, bool) or not isinstance(entry, (int, float)):
            return None
        entry = float(entry)
        if entry != entry or entry in (float("inf"), float("-inf")):
            return None
        out.append(entry)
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


def _apertures(binding):
    """Left/right finger aperture (radians) from a 20-D joint state."""
    observation = _plain(_observation(binding))
    if isinstance(observation, (list, tuple)) and len(observation) >= 18:
        return _vec(observation[16:18], 2)
    return None


def _pose(position, quaternion):
    if position is None or quaternion is None:
        return None
    return {"position_world": position, "quaternion_xyzw": quaternion}


def _part(binding):
    """Segmented part estimate (world centre + WXYZ orientation) or None."""
    observation = _plain(_observation(binding))
    if not isinstance(observation, (list, tuple)) or len(observation) < 2:
        return None
    center = _vec(observation[0], 3)
    quaternion = _vec(observation[1], 4)
    if center is None or quaternion is None:
        return None
    return {"center_world": center, "quaternion_wxyz": quaternion,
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

    end = _apertures({"status": "available", "context": context})
    if end is None:
        raise InputUnavailable("anchor joint state without finger apertures")
    start_binding = bindings.get("joints_start")
    start = _apertures(start_binding)
    if start is None:
        raise InputUnavailable("no earlier joint-state reading inside the window")
    start_gap = _gap(start_binding)
    if start_gap is None or start_gap < 1:
        raise InputUnavailable("window start reading is not earlier than the anchor")

    tcp_binding = bindings.get("tcp_reference")
    tcp_pose = None
    raw = _plain(_observation(tcp_binding))
    if isinstance(raw, (list, tuple)) and len(raw) >= 2:
        tcp_pose = _pose(_vec(raw[0], 3), _vec(raw[1], 4))
    if tcp_pose is not None:
        tcp_pose["gap_public_calls"] = _gap(tcp_binding)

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
    for role in ("part_before", "part_after"):
        estimate = _part(bindings.get(role))
        if estimate is not None and estimate.get("gap_public_calls") is not None:
            parts.append(estimate)
    part_start = part_end = None
    if len(parts) == 1:
        part_start = parts[0]
    elif len(parts) == 2:
        first, second = parts
        first_gap, second_gap = first["gap_public_calls"], second["gap_public_calls"]
        if first_gap == second_gap:
            # One observation moment: no window rotation can be ordered.
            part_start = first
        else:
            earlier, later = (first, second) if first_gap > second_gap else (second, first)
            part_start = earlier
            # Only an observation taken after the window start can close the window.
            if later["gap_public_calls"] < start_gap:
                part_end = later

    return {
        "arm": 0,
        "aperture_start_rad": start,
        "aperture_end_rad": end,
        "aperture_start_gap": int(start_gap),
        "tcp_reference": tcp_pose,
        "tcp_end": None,
        "motion_command": command,
        "part_start": part_start,
        "part_end": part_end,
    }
