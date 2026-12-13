"""Extract the public window inputs for the graded pinch / articulated estimator.

Anchor: one ``get_current_joint_positions`` reading taken at the window end; its
20-D state supplies ``aperture_end_rad`` from finger joint indices 16 and 17.

Declared public history, each resolved by the Host to the nearest strictly
earlier public capture of the same execution:

* ``joints_start``   -> earlier 20-D joint state: window-start apertures + gap.
* ``tcp_reference``  -> measured TCP pose (position_world, quaternion_xyzw).
* ``tcp_end``        -> a second measured TCP pose, strictly later than tcp_reference.
* ``motion_command`` -> the earlier ``solve_ik`` request (target pos + wxyz).
* ``part_panel`` / ``part_later`` -> two earlier segmented-part estimates.

Only what was really read is published: an unavailable binding becomes null (never
a fabricated zero), and the two part estimates stay unordered (part_end null) when
their public order cannot be established.  No host transport key becomes input.
"""


def _plain(value):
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
                return [_plain(item) for item in value.get("items") or []]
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
        pair = _vec(list(observation[16:18]), 2)
        if pair is not None:
            return [pair[0], pair[1]]
    return None


def _tcp(binding):
    """Measured TCP pose with its public-call gap, or None when not read."""
    raw = _plain(_observation(binding))
    if not isinstance(raw, (list, tuple)) or len(raw) < 2:
        return None
    position = _vec(raw[0], 3)
    quaternion = _vec(raw[1], 4)
    if position is None or quaternion is None:
        return None
    gap = _gap(binding)
    if gap is None:
        return None
    return {"position_world": position,
            "quaternion_xyzw": quaternion,
            "gap_public_calls": gap}


def _part(binding):
    """Segmented part estimate (visible OBB centre + wxyz quaternion), or None."""
    observation = _plain(_observation(binding))
    if not isinstance(observation, (list, tuple)) or len(observation) < 2:
        return None
    center = _vec(observation[0], 3)
    quaternion = _vec(observation[1], 4)
    if center is None or quaternion is None:
        return None
    return {"center_world": center,
            "quaternion_wxyz": quaternion,
            "gap_public_calls": _gap(binding),
            "_seq": _seq(binding)}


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
    if start_gap is None:
        raise InputUnavailable("window-start reading without a public-call gap")

    tcp_reference = _tcp(bindings.get("tcp_reference"))
    tcp_end = _tcp(bindings.get("tcp_end"))
    if tcp_end is not None:
        ref_gap = tcp_reference.get("gap_public_calls") if tcp_reference else None
        if (ref_gap is None
                or tcp_end.get("gap_public_calls") is None
                or tcp_end["gap_public_calls"] >= ref_gap):
            # Not a strictly later second sample: publish no second pose instead of
            # claiming two orderable readings.
            tcp_end = None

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
        if estimate is not None:
            parts.append(estimate)
    part_start = part_end = None
    if len(parts) == 1:
        part_start = parts[0]
    elif len(parts) == 2:
        first, second = parts
        first_gap = first.get("gap_public_calls")
        second_gap = second.get("gap_public_calls")
        same_capture = first["_seq"] is not None and first["_seq"] == second["_seq"]
        ordered = (not same_capture and first_gap is not None
                   and second_gap is not None and first_gap != second_gap)
        if ordered:
            part_start, part_end = ((first, second) if first_gap > second_gap
                                    else (second, first))
        else:
            # Two prompts matched one moment: the window cannot order them, so no
            # rotation is measurable and only the earlier single estimate is published.
            known = [p for p in parts if p.get("gap_public_calls") is not None]
            part_start = min(known or parts,
                             key=lambda p: p.get("gap_public_calls")
                             if p.get("gap_public_calls") is not None else 10 ** 9)
    for estimate in (part_start, part_end):
        if estimate is not None:
            estimate.pop("_seq", None)

    return {
        "arm": 0,
        "aperture_start_rad": start,
        "aperture_end_rad": end,
        "aperture_start_gap": start_gap,
        "tcp_reference": tcp_reference,
        "tcp_end": tcp_end,
        "motion_command": command,
        "part_start": part_start,
        "part_end": part_end,
    }
