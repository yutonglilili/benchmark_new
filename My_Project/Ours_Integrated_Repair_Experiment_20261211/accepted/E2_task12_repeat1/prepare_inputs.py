"""Extract one public pinch window for the graded engagement/quantity estimator.

The anchor public capture is a ``get_current_joint_positions`` reading taken at the
END of the window (gap 0), so its 20-D joint state supplies ``aperture_end_rad``
(indices 16/17, left/right finger joint).  Every other quantity comes from the
declared bindings, which the Host resolves to the nearest strictly earlier public
capture of the same execution:

* ``joints_start``   -> earlier 20-D joint state, the start of the window.
* ``tcp_reference``  -> earlier measured TCP pose (position + XYZW quaternion).
* ``motion_command`` -> earlier ``move_hand`` request, i.e. the commanded TCP
  target as issued by the program (position + XYZW quaternion, republished as
  WXYZ).
* ``command_ik``     -> earlier ``solve_ik`` request, the same commanded target
  when the program solved it explicitly instead of moving through ``move_hand``.
* ``part_panel`` / ``part_handle`` -> earlier segmented-part observations; their
  public-call gaps order them, never an assumed order.  Two roles that resolve to
  one capture publish a single estimate, because one view cannot rotate against
  itself.

No private value is read and no host transport key becomes a business input.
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
    return int(gap)


def _seq(binding):
    if not isinstance(binding, dict):
        return None
    seq = binding.get("order_seq")
    return int(seq) if isinstance(seq, int) and not isinstance(seq, bool) else None


def _apertures(binding):
    """Left/right finger aperture (rad) from a 20-D joint state."""
    observation = _plain(_observation(binding))
    if isinstance(observation, (list, tuple)) and len(observation) >= 18:
        return _vec(list(observation)[16:18], 2)
    return None


def _tcp(binding):
    """Measured TCP pose (world position + XYZW quaternion) with its gap."""
    raw = _plain(_observation(binding))
    if not isinstance(raw, (list, tuple)) or len(raw) < 2:
        return None
    position = _vec(raw[0], 3)
    quaternion = _vec(raw[1], 4)
    if position is None or quaternion is None:
        return None
    return {"position_world": position,
            "quaternion_xyzw": quaternion,
            "gap_public_calls": _gap(binding)}


def _command(binding, quaternion_order):
    """Commanded TCP target from a move_hand (XYZW) or solve_ik (WXYZ) call."""
    parsed = _arguments(binding)
    if parsed is None:
        return None
    args, kwargs = parsed
    position = _vec(args[0], 3) if len(args) >= 1 else None
    quaternion = None
    if len(args) >= 2:
        quaternion = _vec(args[1], 4)
    elif len(args) == 1 and isinstance(_plain(args[0]), (list, tuple)):
        pair = _plain(args[0])
        if len(pair) == 2:
            position = _vec(pair[0], 3)
            quaternion = _vec(pair[1], 4)
    if position is None or quaternion is None:
        position = _vec(kwargs.get("position"), 3)
        quaternion = _vec(kwargs.get("quaternion_wxyz"), 4)
        if position is None and isinstance(_plain(kwargs.get("target_pose")), (list, tuple)):
            pair = _plain(kwargs.get("target_pose"))
            if len(pair) == 2:
                position = _vec(pair[0], 3)
                quaternion = _vec(pair[1], 4)
    if position is None or quaternion is None:
        return None
    wxyz = quaternion
    if quaternion_order == "xyzw":
        wxyz = [quaternion[3], quaternion[0], quaternion[1], quaternion[2]]
    return {"target_position_world": position,
            "target_quaternion_wxyz": wxyz,
            "gap_public_calls": _gap(binding)}


def _part(binding):
    """Segmented part estimate (partial-view OBB center + WXYZ orientation)."""
    observation = _plain(_observation(binding))
    if not isinstance(observation, (list, tuple)) or len(observation) < 2:
        return None
    center = _vec(observation[0], 3)
    quaternion = _vec(observation[1], 4)
    if center is None or quaternion is None:
        return None
    return {"center_world": center,
            "quaternion_wxyz": quaternion,
            "gap_public_calls": _gap(binding)}


def _inside(command, start_gap):
    """A command belongs to the window when it is not older than the start read."""
    if command is None:
        return False
    gap = command.get("gap_public_calls")
    if gap is None or start_gap is None:
        return True
    return gap <= start_gap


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

    commanded = []
    move = _command(bindings.get("motion_command"), "xyzw")
    if move is not None:
        commanded.append((0, move))
    ik = _command(bindings.get("command_ik"), "wxyz")
    if ik is not None:
        commanded.append((1, ik))
    inside = [(order, cmd) for order, cmd in commanded if _inside(cmd, start_gap)]
    if not inside:
        inside = commanded
    command = None
    if inside:
        # Prefer the command issued from the measured reference pose (latest
        # within the window) and prefer the executed move_hand target on ties.
        inside.sort(key=lambda item: ((item[1].get("gap_public_calls") if
                                       item[1].get("gap_public_calls") is not None else 10 ** 6),
                                      item[0]))
        command = inside[0][1]

    # One earlier part observation is all this window can carry.  The two roles
    # observe DIFFERENT entities (door panel vs handle bar), so they are never
    # ordered into a start/end pair of one part: an orientation delta across two
    # entities is not articulated rotation.  A strictly-earlier binding also
    # cannot supply an end-of-window observation, so part_end stays null and the
    # articulated quantity is honestly unmeasurable in this contract.
    parts = []
    for role in ("part_panel", "part_handle"):
        estimate = _part(bindings.get(role))
        if estimate is None:
            continue
        gap = estimate.get("gap_public_calls")
        parts.append(((gap if gap is not None else 10 ** 6, 0 if role == "part_panel" else 1),
                      estimate))
    part_start = min(parts, key=lambda item: item[0])[1] if parts else None
    part_end = None

    return {
        "arm": 0,
        "aperture_start_rad": start,
        "aperture_end_rad": end,
        "aperture_start_gap": start_gap,
        "tcp_reference": _tcp(bindings.get("tcp_reference")),
        "motion_command": command,
        "part_start": part_start,
        "part_end": part_end,
    }
