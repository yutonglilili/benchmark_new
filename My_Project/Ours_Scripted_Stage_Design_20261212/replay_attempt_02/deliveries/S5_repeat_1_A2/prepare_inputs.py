"""Extract the public window inputs for the graded pinch/articulated estimator.

The anchor public capture is a ``get_current_joint_positions`` reading taken at the
window end, so its 20-D joint state supplies ``aperture_end_rad`` (indices 16 and 17,
left/right pad).  Every other quantity comes from the declared public bindings, which
the Host resolves to the nearest strictly earlier public capture of the same
execution:

* ``joints_start``   -> earlier 20-D joint state, the window start.
* ``tcp_reference``  -> earlier measured TCP pose (position + XYZW quaternion).
* ``tcp_end``        -> a second, later measured TCP pose, when the recorded window
  carries one; it is dropped when it is not a distinct, ordered sample.
* ``motion_command`` -> earlier ``solve_ik`` request (position + WXYZ quaternion).
* ``part_panel`` / ``part_later`` -> two earlier segmented-part observations taken
  with different public text prompts; ordering comes from their public call gaps.

Nothing private is read and no host transport key becomes a business input.
"""

import json
import os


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
        number = float(entry)
        if number != number or number in (float("inf"), float("-inf")):
            return None
        out.append(number)
    return out


def _binding(binding):
    if not isinstance(binding, dict) or binding.get("status") != "available":
        return None
    context = binding.get("context")
    return context if isinstance(context, dict) else None


def _observation(binding):
    context = _binding(binding)
    return None if context is None else context.get("observation")


def _arguments(binding):
    context = _binding(binding)
    if context is None:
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
    """Left/right pad aperture (radians) from a 20-D joint state."""
    observation = _plain(_observation(binding))
    if not isinstance(observation, (list, tuple)) or len(observation) < 18:
        return None
    return _vec(observation[16:18], 2)


def _tcp(binding):
    observation = _plain(_observation(binding))
    if not isinstance(observation, (list, tuple)) or len(observation) < 2:
        return None
    position = _vec(observation[0], 3)
    quaternion = _vec(observation[1], 4)
    if position is None or quaternion is None:
        return None
    return {"position_world": position, "quaternion_xyzw": quaternion,
            "gap_public_calls": _gap(binding)}


def _part(binding):
    observation = _plain(_observation(binding))
    if not isinstance(observation, (list, tuple)) or len(observation) < 2:
        return None
    center = _vec(observation[0], 3)
    quaternion = _vec(observation[1], 4)
    if center is None or quaternion is None:
        return None
    return {"center_world": center, "quaternion_wxyz": quaternion,
            "gap_public_calls": _gap(binding)}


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
    return {"target_position_world": position, "target_quaternion_wxyz": quaternion,
            "gap_public_calls": _gap(binding)}


def _dump(record):
    path = os.environ.get("A2_PREPARE_DUMP")
    if not path:
        return
    try:
        os.makedirs(path, exist_ok=True)
        name = "window_%08d.json" % abs(hash(json.dumps(record, sort_keys=True, default=str)))
        with open(os.path.join(path, name[-24:].replace("/", "_")), "w") as handle:
            json.dump(record, handle, default=str)
    except Exception:
        pass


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
        raise InputUnavailable("anchor joint state without pad apertures")
    start_binding = bindings.get("joints_start")
    start = _apertures(start_binding)
    if start is None:
        raise InputUnavailable("no earlier joint-state reading inside the window")

    tcp_binding = bindings.get("tcp_reference")
    reference = _tcp(tcp_binding)
    end_binding = bindings.get("tcp_end")
    tcp_end = _tcp(end_binding)
    if tcp_end is not None:
        same_call = _seq(end_binding) is not None and _seq(end_binding) == _seq(tcp_binding)
        same_gap = (reference is not None
                    and tcp_end.get("gap_public_calls") == reference.get("gap_public_calls"))
        same_value = (reference is not None
                      and tcp_end.get("position_world") == reference.get("position_world"))
        if (same_call or same_gap or same_value
                or tcp_end.get("gap_public_calls") is None
                or reference is None):
            tcp_end = None

    parts = []
    for role in ("part_panel", "part_later"):
        binding = bindings.get(role)
        estimate = _part(binding)
        if estimate is None or estimate.get("gap_public_calls") is None:
            continue
        estimate["_seq"] = _seq(binding)
        parts.append(estimate)
    part_start = part_end = None
    if len(parts) == 1:
        part_start = parts[0]
    elif len(parts) == 2:
        first, second = parts
        same_capture = first["_seq"] is not None and first["_seq"] == second["_seq"]
        ordered = (not same_capture
                   and first["gap_public_calls"] != second["gap_public_calls"])
        if ordered:
            part_start, part_end = ((first, second) if first["gap_public_calls"] > second["gap_public_calls"]
                                    else (second, first))
        else:
            part_start = min(parts, key=lambda p: p["gap_public_calls"])
    for estimate in (part_start, part_end):
        if estimate is not None:
            estimate.pop("_seq", None)

    payload = {
        "arm": 0,
        "aperture_start_rad": list(start),
        "aperture_end_rad": list(end),
        "aperture_start_gap": _gap(start_binding),
        "tcp_reference": reference,
        "tcp_end": tcp_end,
        "motion_command": _command(bindings.get("motion_command")),
        "part_start": part_start,
        "part_end": part_end,
    }
    _dump(dict(payload, _anchor_seq=_seq({"order_seq": context.get("order_seq")})))
    return payload
