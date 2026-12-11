"""Extract the public inputs of one pinch-grading window.

The anchor public capture is a ``get_current_joint_positions`` reading taken at the
window end, so its 20-D joint state supplies ``aperture_end_rad`` (indices 16 and 17,
left/right finger joints of the selected gripper).  Everything else comes from the
declared public bindings, which the Host resolves to earlier returned public captures
of the same execution:

* ``joints_start``   -> earlier 20-D joint state: the window start apertures.
* ``tcp_reference`` / ``tcp_end`` -> two earlier measured TCP poses; the one with the
  larger public-call gap is earlier.  A single measured pose is published as the
  reference and the end pose stays null instead of being copied from the start.
* ``motion_command`` -> earlier ``solve_ik`` request (position + WXYZ quaternion).
* ``part_panel`` / ``part_later`` -> two earlier segmented-part observations; their
  order is taken from the public-call gaps, never assumed.

No hidden state is read: a quantity whose public observation is absent is published as
null so the tool must name its unavailability.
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
        return _vec(observation[16:18], 2)
    return None


def _pose(binding):
    """Measured TCP pose block, or None when the capture is absent/unreadable."""
    observation = _plain(_observation(binding))
    if not isinstance(observation, (list, tuple)) or len(observation) < 2:
        return None
    position = _vec(observation[0], 3)
    quaternion = _vec(observation[1], 4)
    if position is None or quaternion is None:
        return None
    return {"position_world": position, "quaternion_xyzw": quaternion,
            "gap_public_calls": _gap(binding), "_seq": _seq(binding)}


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


def _distinct(first, second):
    """True when two bound roles resolved to genuinely different public captures."""
    if first is None or second is None:
        return False
    first_seq, second_seq = first.get("_seq"), second.get("_seq")
    if first_seq is not None and second_seq is not None:
        return first_seq != second_seq
    first_gap, second_gap = first.get("gap_public_calls"), second.get("gap_public_calls")
    return first_gap is not None and second_gap is not None and first_gap != second_gap


def _strip(block):
    if block is not None:
        block.pop("_seq", None)
    return block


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

    # Two measured TCP poses may be bound to the same operation; the larger public
    # call gap is the earlier call.  When both roles collapse onto one capture the
    # window holds a single measured pose and the end pose is left unmeasured.
    poses = [pose for pose in (_pose(bindings.get("tcp_reference")),
                               _pose(bindings.get("tcp_end"))) if pose is not None]
    poses.sort(key=lambda p: (p.get("gap_public_calls") is None,
                              -(p.get("gap_public_calls") or 0)))
    parsed = _arguments(bindings.get("motion_command"))
    command = None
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

    tcp_reference = tcp_end = None
    if len(poses) == 1:
        tcp_reference = poses[0]
    elif len(poses) >= 2:
        early, late = poses[0], poses[1]
        if not _distinct(early, late):
            # Both roles resolved to the same public call: one pose only.
            tcp_reference = early
        else:
            command_gap = None if command is None else command.get("gap_public_calls")
            early_gap = early.get("gap_public_calls")
            if (command_gap is not None and early_gap is not None
                    and early_gap > command_gap):
                # The earlier pose genuinely precedes the commanded motion, so the
                # pair spans the command: travel is measurable over the window.
                tcp_reference, tcp_end = early, late
            else:
                # No measured pose precedes the command; publish the latest pose as
                # the reference and leave the achieved travel unmeasured rather than
                # treating a copy of the reference as an end state.
                tcp_reference = late
    tcp_reference = _strip(tcp_reference)
    tcp_end = _strip(tcp_end)

    parts = [part for part in (_part(bindings.get("part_panel")),
                               _part(bindings.get("part_later"))) if part is not None]
    part_start = part_end = None
    if len(parts) == 1:
        part_start = parts[0]
    elif len(parts) >= 2:
        first, second = parts[0], parts[1]
        first_gap, second_gap = first.get("gap_public_calls"), second.get("gap_public_calls")
        if _distinct(first, second) and first_gap is not None and second_gap is not None:
            part_start, part_end = (first, second) if first_gap > second_gap else (second, first)
        else:
            # Two prompts matched one moment; the window cannot order them, so no
            # rotation is measurable and only the single estimate is published.
            part_start = min(parts, key=lambda p: p["gap_public_calls"]
                             if p.get("gap_public_calls") is not None else 10 ** 9)
    part_start = _strip(part_start)
    part_end = _strip(part_end)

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
