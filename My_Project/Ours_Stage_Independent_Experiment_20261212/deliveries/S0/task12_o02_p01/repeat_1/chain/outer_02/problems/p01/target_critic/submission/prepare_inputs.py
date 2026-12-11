"""Extract the public window inputs for the revised engagement/articulated estimator.

The anchor public capture is a ``get_current_joint_positions`` reading taken at the
end of the window, so its 20-D joint state supplies ``aperture_end_rad`` (indices 16
and 17, left/right finger).  Every other quantity comes from the declared bindings,
which the Host resolves to the nearest strictly earlier public capture of the same
execution:

* ``joints_start``   -> earlier 20-D joint state, the start of the window.
* ``tcp_reference``  -> earlier measured TCP pose (position + XYZW quaternion).
* ``tcp_later``      -> optional second measured TCP pose; only published as
  ``tcp_end`` when it is a *distinct, later* public call than ``tcp_reference``,
  never when both roles resolve to the same capture.
* ``motion_command`` -> earlier ``solve_ik`` request (position + WXYZ quaternion).
* ``part_panel`` / ``part_later`` -> two earlier segmented-part observations taken
  with different public text prompts; ordering derived from their public call gaps.

Binding containers are accepted in any of the transport shapes a public context may
carry them (``public_bindings`` mapping or role list, one nested level included).
Nothing private is read and no host transport key becomes a business input.
"""

ROLES = ("joints_start", "tcp_reference", "tcp_later", "motion_command",
         "part_panel", "part_later")

CONTAINER_KEYS = ("public_bindings", "bindings", "public_history", "history",
                  "context_bindings", "public_references", "references",
                  "dependencies", "bound")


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


def _role_map(value, depth=0):
    """Bindings keyed by declared role, from a mapping or a role list."""
    if depth > 3 or value is None:
        return {}
    if isinstance(value, dict):
        found = {role: value[role] for role in ROLES if isinstance(value.get(role), dict)}
        if found:
            return found
        for key in ("roles", "bindings", "public_bindings", "items", "map"):
            nested = _role_map(value.get(key), depth + 1)
            if nested:
                return nested
        return {}
    if isinstance(value, (list, tuple)):
        found = {}
        for entry in value:
            if not isinstance(entry, dict):
                continue
            name = entry.get("role") or entry.get("name") or entry.get("binding")
            body = entry.get("binding") if isinstance(entry.get("binding"), dict) else entry
            if isinstance(name, str) and name in ROLES and isinstance(body, dict):
                found.setdefault(name, body)
        return found
    return {}


def _locate_bindings(context):
    """Role map plus the public key it came from, tolerating transport shapes."""
    for key in CONTAINER_KEYS:
        found = _role_map(context.get(key))
        if found:
            return found, key
    for key, value in context.items():
        if key in ("observation", "args", "kwargs"):
            continue
        found = _role_map(value)
        if found:
            return found, key
    return {}, None


def _binding_context(binding):
    """Decoded public context of an available binding, else None."""
    if not isinstance(binding, dict):
        return None
    status = binding.get("status")
    if isinstance(status, str) and status != "available":
        return None
    context = binding.get("context")
    if isinstance(context, dict):
        return context
    if any(key in binding for key in ("observation", "args", "kwargs")):
        return binding
    return None


def _observation(binding):
    context = _binding_context(binding)
    return None if context is None else context.get("observation")


def _arguments(binding):
    context = _binding_context(binding)
    if context is None:
        return None
    args = _plain(context.get("args")) or []
    kwargs = _plain(context.get("kwargs")) or {}
    return (args if isinstance(args, list) else [],
            kwargs if isinstance(kwargs, dict) else {})


def _gap(binding):
    if not isinstance(binding, dict):
        return None
    for key in ("public_call_gap", "gap_public_calls"):
        gap = binding.get(key)
        if isinstance(gap, int) and not isinstance(gap, bool) and gap >= 0:
            return gap
    return None


def _seq(binding):
    if not isinstance(binding, dict):
        return None
    seq = binding.get("order_seq")
    return seq if isinstance(seq, int) and not isinstance(seq, bool) else None


def _apertures(binding):
    """Left/right finger aperture (radians) from a 20-D joint state."""
    observation = _plain(_observation(binding))
    if isinstance(observation, (list, tuple)) and len(observation) >= 18:
        left, right = _vec(observation[16:18], 2)
        return [left, right]
    return None


def _tcp_pose(binding):
    """Measured TCP pose block, or None when no usable pose was bound."""
    observation = _plain(_observation(binding))
    if not isinstance(observation, (list, tuple)) or len(observation) < 2:
        return None
    position = _vec(observation[0], 3)
    quaternion = _vec(observation[1], 4)
    if position is None or quaternion is None:
        return None
    return {"position_world": position, "quaternion_xyzw": quaternion,
            "gap_public_calls": _gap(binding)}


def _command(binding):
    """Commanded TCP target block from a solve_ik request, or None."""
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
    block = {"target_position_world": position,
             "target_quaternion_wxyz": quaternion,
             "gap_public_calls": _gap(binding)}
    arm = kwargs.get("arm")
    if isinstance(arm, int) and not isinstance(arm, bool) and arm >= 0:
        block["_arm"] = arm
    return block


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


def _ordered_pair(start_block, end_block):
    """Two time-ordered part estimates from distinct public calls, or (one, None)."""
    if start_block is None:
        return end_block, None
    if end_block is None:
        return start_block, None
    first_gap = start_block.get("gap_public_calls")
    second_gap = end_block.get("gap_public_calls")
    same_capture = (start_block.get("_seq") is not None
                    and start_block.get("_seq") == end_block.get("_seq"))
    ordered = (not same_capture and first_gap is not None and second_gap is not None
               and first_gap != second_gap)
    if not ordered:
        # Two prompts matched one moment: the window cannot order them, so no
        # rotation is measurable and only the single estimate is published.
        if first_gap is None:
            return end_block, None
        if second_gap is None:
            return start_block, None
        return (start_block, None) if first_gap >= second_gap else (end_block, None)
    return (start_block, end_block) if first_gap > second_gap else (end_block, start_block)


def _shape(value):
    """Short structural tag used only inside an unavailability message."""
    plain = _plain(value)
    if isinstance(plain, dict):
        return "dict"
    if isinstance(plain, (list, tuple)):
        return "list%d" % len(plain)
    return type(plain).__name__


def prepare_inputs(context):
    from ours_public_api import InputUnavailable

    if not isinstance(context, dict):
        raise InputUnavailable("missing public context")
    anchor = context.get("operation")
    if anchor != "get_current_joint_positions":
        raise InputUnavailable("anchor is not a joint-state reading")
    end = _apertures({"status": "available", "context": context})
    if end is None:
        raise InputUnavailable("anchor joint state without finger apertures")

    bindings, container = _locate_bindings(context)
    if not bindings:
        described = ",".join("%s:%s" % (key, _shape(context[key]))
                             for key in sorted(context) if key not in ("observation",))
        raise InputUnavailable("no bound public history (" + described + ")")
    start_binding = bindings.get("joints_start")
    start = _apertures(start_binding)
    if start is None:
        status = start_binding.get("status") if isinstance(start_binding, dict) else None
        raise InputUnavailable("no earlier joint-state reading inside the window"
                               " (container %s, status %s)" % (container, status))

    tcp_reference = _tcp_pose(bindings.get("tcp_reference"))
    tcp_end = _tcp_pose(bindings.get("tcp_later"))
    if tcp_end is not None:
        end_seq = _seq(bindings.get("tcp_later"))
        ref_seq = _seq(bindings.get("tcp_reference"))
        end_gap = tcp_end.get("gap_public_calls")
        ref_gap = (tcp_reference or {}).get("gap_public_calls")
        same_capture = end_seq is not None and end_seq == ref_seq
        not_later = end_gap is None or ref_gap is None or end_gap >= ref_gap
        if same_capture or not_later:
            # Only one distinct measured pose exists in this window: the achieved
            # travel is then genuinely unmeasurable and must stay absent.
            tcp_end = None

    command = _command(bindings.get("motion_command"))
    arm = 0
    if isinstance(command, dict):
        arm = command.pop("_arm", 0)

    part_start, part_end = _ordered_pair(_part(bindings.get("part_panel")),
                                         _part(bindings.get("part_later")))
    for estimate in (part_start, part_end):
        if estimate is not None:
            estimate.pop("_seq", None)

    return {
        "arm": int(arm),
        "aperture_start_rad": start,
        "aperture_end_rad": end,
        "aperture_start_gap": _gap(start_binding),
        "tcp_reference": tcp_reference,
        "tcp_end": tcp_end,
        "motion_command": command,
        "part_start": part_start,
        "part_end": part_end,
    }
