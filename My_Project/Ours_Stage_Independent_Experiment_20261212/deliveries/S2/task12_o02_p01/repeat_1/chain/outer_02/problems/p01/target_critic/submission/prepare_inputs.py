"""Extract one short public pinch window from the issued public history.

The anchor public capture is a ``get_current_joint_positions`` reading taken at the
end of the window, so its finger joints supply ``aperture_end_rad``.  Every other
quantity comes from the declared bindings, which the Host resolves to the nearest
strictly earlier returned public capture of the same execution:

* ``joints_start``      -> earlier 20-D joint state, the start of the window.
* ``tcp_a``/``tcp_b``/``tcp_c`` -> earlier measured TCP poses (world XYZ + XYZW).
* ``cmd_ik``/``cmd_move`` -> earlier commanded arm targets (solve_ik / move_hand).
* ``cmd_close``/``cmd_open`` -> earlier gripper commands.
* ``part_a``/``part_b`` -> earlier segmented part estimates (world XYZ + WXYZ).

Nothing private is read and no Host transport key becomes a business input.  A
window that carries no reference pose, no command or no part estimate stays a
valid in-domain input: the estimator must name those quantities as unavailable
instead of refusing the window.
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
    binding = bindings.get(role)
    if not isinstance(binding, dict) or binding.get("status") != "available":
        return None
    if not isinstance(binding.get("context"), dict):
        return None
    return binding


def _observation(binding):
    return None if binding is None else _plain(binding["context"].get("observation"))


def _arguments(binding):
    if binding is None:
        return [], {}
    context = binding["context"]
    args = _plain(context.get("args")) or []
    kwargs = _plain(context.get("kwargs")) or {}
    return (args if isinstance(args, list) else [],
            kwargs if isinstance(kwargs, dict) else {})


def _gap(binding):
    gap = None if binding is None else binding.get("public_call_gap")
    if isinstance(gap, bool) or not isinstance(gap, int) or gap < 0:
        return None
    return gap


def _seq(binding):
    seq = None if binding is None else binding.get("order_seq")
    if isinstance(seq, bool) or not isinstance(seq, int) or seq < 0:
        return None
    return seq


def _pads(observation):
    """Two pad apertures from a 20-D joint state for arm 0 and arm 1."""
    state = _plain(observation)
    pairs = {}
    if isinstance(state, (list, tuple)) and len(state) >= 18:
        pairs[0] = _vec(state[16:18], 2)
        if len(state) >= 20:
            pairs[1] = _vec(state[18:20], 2)
    return pairs


def _plausible(pair):
    """Finger joints live in [0, 0.05] rad; anything else is another joint."""
    return pair is not None and all(-1e-9 <= value <= 0.06 for value in pair)


def _order_key(sample):
    """Earlier first: larger known gap, then smaller known completion sequence."""
    gap, seq = sample.get("gap_public_calls"), sample.get("order_seq")
    return (gap is None, -(gap or 0), seq is None, seq if seq is not None else 0)


def _dedupe(samples):
    seen, out = set(), []
    for sample in samples:
        key = (sample.get("gap_public_calls"), sample.get("order_seq"))
        if key in seen:
            continue
        seen.add(key)
        out.append(sample)
    return out


def _pose_sample(binding):
    raw = _plain(_observation(binding))
    if not isinstance(raw, (list, tuple)) or len(raw) < 2:
        return None
    position = _vec(raw[0], 3)
    quaternion = _vec(raw[1], 4)
    if position is None or quaternion is None:
        return None
    return {"position_world": position, "quaternion_xyzw": quaternion,
            "gap_public_calls": _gap(binding), "order_seq": _seq(binding)}


def _part_sample(binding):
    raw = _plain(_observation(binding))
    if not isinstance(raw, (list, tuple)) or len(raw) < 2:
        return None
    center = _vec(raw[0], 3)
    quaternion = _vec(raw[1], 4)
    if center is None or quaternion is None:
        return None
    return {"center_world": center, "quaternion_wxyz": quaternion,
            "gap_public_calls": _gap(binding), "order_seq": _seq(binding)}


def _xyzw_to_wxyz(quaternion):
    return [quaternion[3], quaternion[0], quaternion[1], quaternion[2]]


def _motion_command(bindings):
    """Latest recorded arm target inside the window, published as one command."""
    found = []
    for role, kind in (("cmd_ik", "solve_ik"), ("cmd_move", "move_hand")):
        binding = _binding(bindings, role)
        if binding is None:
            continue
        args, kwargs = _arguments(binding)
        position = quaternion = None
        if kind == "solve_ik":
            position = _vec(args[0], 3) if len(args) >= 1 else None
            quaternion = _vec(args[1], 4) if len(args) >= 2 else None
            if position is None:
                position = _vec(kwargs.get("position"), 3)
            if quaternion is None:
                quaternion = _vec(kwargs.get("quaternion_wxyz"), 4)
        else:
            target = _plain(args[0]) if len(args) >= 1 else None
            if isinstance(target, (list, tuple)) and len(target) >= 2:
                position = _vec(target[0], 3)
                quaternion = _vec(target[1], 4)
            if position is None:
                position = _vec(args[0], 3) if len(args) >= 1 else None
            if quaternion is None:
                quaternion = _vec(args[1], 4) if len(args) >= 2 else None
            if position is None or quaternion is None:
                pose = _plain(kwargs.get("target_pose"))
                if isinstance(pose, (list, tuple)) and len(pose) >= 2:
                    position = _vec(pose[0], 3)
                    quaternion = _vec(pose[1], 4)
            if quaternion is not None:
                quaternion = _xyzw_to_wxyz(quaternion)
        if position is None or quaternion is None:
            continue
        found.append({"kind": kind, "target_position_world": position,
                      "target_quaternion_wxyz": quaternion,
                      "gap_public_calls": _gap(binding), "order_seq": _seq(binding)})
    if not found:
        return None
    # Latest command first: a small public-call gap means a later call.
    found.sort(key=lambda item: (item["gap_public_calls"] is None,
                                 item["gap_public_calls"] or 0,
                                 -(item["order_seq"] or 0)))
    return found[0]


def _grip_command(bindings):
    found = []
    for role, operation in (("cmd_close", "close_gripper"), ("cmd_open", "open_gripper")):
        binding = _binding(bindings, role)
        if binding is None:
            continue
        found.append({"operation": operation,
                      "gap_public_calls": _gap(binding),
                      "order_seq": _seq(binding)})
    if not found:
        return None
    found.sort(key=lambda item: (item["gap_public_calls"] is None,
                                 item["gap_public_calls"] or 0,
                                 -(item["order_seq"] or 0)))
    return found[0]


def prepare_inputs(context):
    from ours_public_api import InputUnavailable

    if not isinstance(context, dict):
        raise InputUnavailable("missing public context")
    if context.get("operation") != "get_current_joint_positions":
        raise InputUnavailable("anchor is not a joint-state reading")
    bindings = context.get("public_bindings")
    if not isinstance(bindings, dict):
        raise InputUnavailable("missing public bindings")

    end_pairs = _pads(context.get("observation"))
    arm = None
    for candidate in (0, 1):
        if _plausible(end_pairs.get(candidate)):
            arm = candidate
            break
    if arm is None:
        raise InputUnavailable("anchor joint state without plausible finger apertures")

    start_binding = _binding(bindings, "joints_start")
    start_pairs = _pads(_observation(start_binding)) if start_binding else {}
    aperture_start = start_pairs.get(arm)
    if not _plausible(aperture_start):
        raise InputUnavailable("no earlier joint-state reading of the same arm")
    aperture_start_gap = _gap(start_binding)
    if not aperture_start_gap:
        raise InputUnavailable("window start and end are not ordered public calls")

    tcp_samples = []
    for role in ("tcp_a", "tcp_b", "tcp_c"):
        sample = _pose_sample(_binding(bindings, role))
        if sample is not None:
            tcp_samples.append(sample)
    tcp_samples = sorted(_dedupe(tcp_samples), key=_order_key)
    if len(tcp_samples) > 2:
        # Keep the earliest and latest measured pose: they bracket any command
        # recorded inside the window, which is what displacement needs.
        tcp_samples = [tcp_samples[0], tcp_samples[-1]]

    part_samples = []
    for role in ("part_a", "part_b"):
        sample = _part_sample(_binding(bindings, role))
        if sample is not None:
            part_samples.append(sample)
    part_samples = sorted(_dedupe(part_samples), key=_order_key)
    if len(part_samples) > 2:
        part_samples = [part_samples[0], part_samples[-1]]

    return {
        "arm": int(arm),
        "aperture_start_rad": [float(aperture_start[0]), float(aperture_start[1])],
        "aperture_end_rad": [float(end_pairs[arm][0]), float(end_pairs[arm][1])],
        "aperture_start_gap": int(aperture_start_gap),
        "tcp_samples": tcp_samples,
        "motion_command": _motion_command(bindings),
        "grip_command": _grip_command(bindings),
        "part_samples": part_samples,
    }
