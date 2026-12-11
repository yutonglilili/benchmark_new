"""Extract the public window inputs for the graded pinch/articulated estimator.

The anchor public capture is a ``get_current_joint_positions`` reading taken at the
end of the window, so its 20-D joint state supplies ``aperture_end_rad`` (indices 16
and 17 are the left/right finger apertures; 0.0 rad is the mechanical closed limit
and about 0.044 rad is fully open).  Every other quantity comes from the declared
bindings, which the Host resolves to the nearest strictly earlier public capture of
the same execution:

* ``joints_start``      -> earlier 20-D joint state, the start of the window,
  supplying ``aperture_start_rad`` together with its public-call gap.
* ``tcp_sample``        -> earlier measured TCP pose (position + XYZW quaternion).
  A single public sample carries no ordering of its own, so it is attributed with
  the public-call gaps: strictly greater gap than the command means the sample
  precedes the command (``tcp_pre_command``), strictly smaller gap means it follows
  the command (``tcp_post_command``), and equal gaps prove no ordering, so the
  sample is published in neither role.
* ``motion_command``    -> earlier ``solve_ik`` request (position + WXYZ quaternion),
  the commanded TCP target.
* ``part_observation``  -> earlier segmented part estimate (OBB centre + WXYZ
  quaternion).  One public capture is one estimate; an ordered pair is needed for a
  rotation, so a single estimate is published as ``part_observation`` only.

Gaps follow the issued convention: for the same anchor a larger ``public_call_gap``
is earlier, and equal gaps prove no ordering.  A window is in the declared input
domain only when the start reading is strictly earlier than the end reading and the
finger apertures are inside the mechanical range.  Otherwise the public data needed
for one window decision is missing, which is InputUnavailable, not a gradeable hard
case.  Nothing private is read and no Host transport key becomes a business input.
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
    """Finite float list of the requested length, or None."""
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


def _binding(bindings, role):
    """Decoded public binding when it is available, else None."""
    if not isinstance(bindings, dict):
        return None
    binding = bindings.get(role)
    if not isinstance(binding, dict) or binding.get("status") != "available":
        return None
    return binding


def _gap(binding):
    if not isinstance(binding, dict):
        return None
    gap = binding.get("public_call_gap")
    if isinstance(gap, bool) or not isinstance(gap, int) or gap < 0:
        return None
    return int(gap)


def _observation(binding):
    if not isinstance(binding, dict):
        return None
    context = binding.get("context")
    if not isinstance(context, dict):
        return None
    return _plain(context.get("observation"))


def _arguments(binding):
    if not isinstance(binding, dict):
        return None
    context = binding.get("context")
    if not isinstance(context, dict):
        return None
    args = _plain(context.get("args")) or []
    kwargs = _plain(context.get("kwargs")) or {}
    return (args if isinstance(args, list) else [],
            kwargs if isinstance(kwargs, dict) else {})


def _apertures(binding):
    """Left/right finger aperture (radians) from a 20-D joint state."""
    observation = _observation(binding)
    if isinstance(observation, (list, tuple)) and len(observation) >= 18:
        return _vec(list(observation[16:18]), 2)
    return None


def _tcp(binding):
    """Measured TCP pose of a get_current_eef_pose return."""
    observation = _observation(binding)
    if not isinstance(observation, (list, tuple)) or len(observation) < 2:
        return None
    position = _vec(observation[0], 3)
    quaternion = _vec(observation[1], 4)
    if position is None or quaternion is None:
        return None
    return {"position_world": position,
            "quaternion_xyzw": quaternion,
            "gap_public_calls": _gap(binding)}


def _command(binding):
    """Commanded TCP target of a solve_ik request."""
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
    observation = _observation(binding)
    if not isinstance(observation, (list, tuple)) or len(observation) < 2:
        return None
    center = _vec(observation[0], 3)
    quaternion = _vec(observation[1], 4)
    if center is None or quaternion is None:
        return None
    return {"center_world": center,
            "quaternion_wxyz": quaternion,
            "gap_public_calls": _gap(binding)}


def _sane(apertures):
    """Both pads inside the mechanical range with a little slack."""
    if apertures is None or len(apertures) != 2:
        return False
    return all(-1.0e-4 <= value <= 0.055 for value in apertures)


def prepare_inputs(context):
    from ours_public_api import InputUnavailable

    if not isinstance(context, dict):
        raise InputUnavailable("missing public context")
    if context.get("operation") != "get_current_joint_positions":
        raise InputUnavailable("anchor is not a joint-state reading")
    bindings = context.get("public_bindings")
    if not isinstance(bindings, dict):
        raise InputUnavailable("missing public bindings")

    aperture_end = _apertures({"status": "available", "context": context})
    if not _sane(aperture_end):
        raise InputUnavailable("anchor joint state without two sane finger apertures")

    start_binding = _binding(bindings, "joints_start")
    aperture_start = _apertures(start_binding)
    if not _sane(aperture_start):
        raise InputUnavailable("no earlier joint-state reading with two sane apertures")
    end_gap = 0
    start_gap = _gap(start_binding)
    if start_gap is None or start_gap <= end_gap:
        raise InputUnavailable("window start reading is not strictly earlier than the end")

    command = _command(_binding(bindings, "motion_command"))
    command_gap = None
    if command is not None:
        command_gap = command.get("gap_public_calls")
        if command_gap is None or command_gap <= end_gap or command_gap > start_gap:
            # A command outside the window is not the motion this window records.
            command = None
            command_gap = None

    tcp_pre = tcp_post = None
    sample = _tcp(_binding(bindings, "tcp_sample"))
    if sample is not None and command is not None:
        sample_gap = sample.get("gap_public_calls")
        if sample_gap is not None and sample_gap > command_gap:
            tcp_pre = sample
        elif sample_gap is not None and sample_gap < command_gap:
            tcp_post = sample

    part = _part(_binding(bindings, "part_observation"))

    return {
        "arm": 0,
        "aperture_start_rad": aperture_start,
        "aperture_end_rad": aperture_end,
        "aperture_start_gap": start_gap,
        "aperture_end_gap": end_gap,
        "tcp_pre_command": tcp_pre,
        "tcp_post_command": tcp_post,
        "motion_command": command,
        "part_observation": part,
    }
