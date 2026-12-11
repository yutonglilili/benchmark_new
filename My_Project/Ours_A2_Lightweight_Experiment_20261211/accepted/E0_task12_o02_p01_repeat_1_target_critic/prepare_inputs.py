"""Decode one public pinch/articulated window from issued public captures.

The anchor public capture is a ``get_current_joint_positions`` reading taken at the
window end (anchor gap 0), so its 20-D joint state supplies ``aperture_end_rad``
(indices 16 and 17 are the left/right finger joints).  Every other quantity comes
from the declared public bindings, which the Host resolves to the nearest strictly
earlier returned public capture of the same execution:

* ``joints_start``   -> earlier 20-D joint state, the window start reading.
* ``tcp_reference``  -> earlier measured TCP pose (position + XYZW quaternion).
* ``tcp_later``      -> optional second measured TCP pose strictly later than
                        ``tcp_reference`` and still before the anchor; when the
                        consumer never re-read the TCP inside the window this role
                        resolves to the same capture and ``tcp_end`` is published as
                        null with no invented value.
* ``motion_command`` -> earlier ``solve_ik`` request (position + WXYZ quaternion).
* ``part_panel`` / ``part_later`` -> earlier segmented part observations; ordering
  is derived from their public call gaps, never assumed.

Nothing private is read, no hidden simulator state is consulted and no value is
invented when a public reading is absent.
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
    """Left/right finger aperture (radians) from a 20-D joint state."""
    observation = _plain(_observation(binding))
    if isinstance(observation, (list, tuple)) and len(observation) >= 18:
        pair = _vec(observation[16:18], 2)
        if pair is not None:
            return pair
    return None


def _pose(position, quaternion):
    if position is None or quaternion is None:
        return None
    return {"position_world": position, "quaternion_xyzw": quaternion}


def _tcp(binding):
    """Measured TCP pose block with its public-call gap, or None."""
    raw = _plain(_observation(binding))
    if not isinstance(raw, (list, tuple)) or len(raw) < 2:
        return None
    pose = _pose(_vec(raw[0], 3), _vec(raw[1], 4))
    if pose is None:
        return None
    pose["gap_public_calls"] = _gap(binding)
    pose["_seq"] = _seq(binding)
    return pose


def _command(binding):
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
    return {"target_position_world": position,
            "target_quaternion_wxyz": quaternion,
            "gap_public_calls": _gap(binding)}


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

    tcp_reference = _tcp(bindings.get("tcp_reference"))
    tcp_end = _tcp(bindings.get("tcp_later"))
    if tcp_end is not None and tcp_reference is not None:
        # Only a strictly later, distinct capture is a second sample of the window;
        # otherwise the same capture is bound twice and nothing was re-measured.
        ordered = (tcp_end.get("gap_public_calls") is not None
                   and tcp_reference.get("gap_public_calls") is not None
                   and tcp_end["gap_public_calls"] < tcp_reference["gap_public_calls"]
                   and not (tcp_end.get("_seq") is not None
                            and tcp_end.get("_seq") == tcp_reference.get("_seq")))
        if not ordered:
            tcp_end = None
    for pose in (tcp_reference, tcp_end):
        if pose is not None:
            pose.pop("_seq", None)

    command = _command(bindings.get("motion_command"))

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
        ordered = (not same_capture and first_gap is not None and second_gap is not None
                   and first_gap != second_gap)
        if ordered:
            part_start, part_end = (first, second) if first_gap > second_gap else (second, first)
        else:
            # Two prompts matched one moment; the window cannot order them, so no
            # rotation is measurable and only the single estimate is published.
            part_start = min(parts, key=lambda p: p["gap_public_calls"]
                             if p.get("gap_public_calls") is not None else 10 ** 9)
    for estimate in (part_start, part_end):
        if estimate is not None:
            estimate.pop("_seq", None)

    return {
        "arm": 0,
        "aperture_start_rad": start,
        "aperture_end_rad": end,
        "aperture_start_gap": _gap(start_binding),
        "tcp_reference": tcp_reference,
        "tcp_end": tcp_end,
        "motion_command": command,
        "part_start": part_start,
        "part_end": part_end,
    }
