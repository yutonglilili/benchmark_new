"""Prepare one public telemetry window for the graded pinch / articulation estimator.

The anchor public capture is the capture at the consumer's call site. In the issued
program that call site reads the 20-D joint state immediately after the commanded
close or pull, so the anchor supplies the window-end finger apertures (indices 16
and 17) at window gap 0.  Every other quantity comes from the declared bindings,
which the Host resolves to the nearest strictly earlier returned public capture of
the same execution:

* ``joints_start``  -> 20-D joint state, the window start of the aperture response.
* ``tcp_start`` / ``tcp_end`` -> measured TCP pose (position + XYZW quaternion).
* ``motion_command`` -> ``solve_ik`` request (position + WXYZ quaternion).
* ``part_start`` / ``part_end`` -> segmented part estimate from ``get_object_pose``.

Ordering always comes from ``public_call_gap`` (for one anchor a larger gap is
earlier), never from an assumption.  A command issued at the window start carries
the same gap as the start reading; that equality is preserved and handed over, so a
window that begins at the commanded close is a complete window instead of a
non-attributable one.  Two roles that resolve to the same public capture are
collapsed: comparing a reading with itself would be a fabricated zero.

Nothing private is read and no Host transport key becomes a business input.
"""
import math

OPEN_LIMIT_RAD = 0.0435
CLOSED_LIMIT_RAD = 0.0015
SANITY_MIN_RAD = -1e-6
SANITY_MAX_RAD = 0.05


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
        if not math.isfinite(number):
            return None
        out.append(number)
    return out


def _context_of(binding):
    if not isinstance(binding, dict) or binding.get("status") != "available":
        return None
    context = binding.get("context")
    return context if isinstance(context, dict) else None


def _capture_of(binding, fallback=None):
    context = _context_of(binding)
    if context is None:
        return fallback
    capture = context.get("capture_id")
    return capture if isinstance(capture, str) and capture else fallback


def _gap_of(binding):
    if not isinstance(binding, dict):
        return None
    gap = binding.get("public_call_gap")
    if isinstance(gap, bool) or not isinstance(gap, int) or gap < 0:
        return None
    return int(gap)


def _observation_of(binding):
    context = _context_of(binding)
    if context is None:
        return None
    return _plain(context.get("observation"))


def _arguments_of(binding):
    context = _context_of(binding)
    if context is None:
        return None
    args = _plain(context.get("args")) or []
    kwargs = _plain(context.get("kwargs")) or {}
    if not isinstance(args, list) or not isinstance(kwargs, dict):
        return None
    return args, kwargs


def _apertures(observation):
    """Left/right finger aperture from a 20-D joint state, or None."""
    if not isinstance(observation, (list, tuple)) or len(observation) < 18:
        return None
    pair = _vec(list(observation[16:18]), 2)
    return pair


def _sample(gap, capture, values, kind):
    return {"gap": gap, "capture": capture, "values": values, "kind": kind}


def _joint_samples(context, bindings, anchor_gap, anchor_capture):
    samples = []
    if context.get("operation") == "get_current_joint_positions":
        values = _apertures(_plain(context.get("observation")))
        if values is not None:
            samples.append(_sample(anchor_gap, anchor_capture, values, "anchor"))
    for role in ("joints_start", "joints_end"):
        binding = bindings.get(role)
        values = _apertures(_observation_of(binding))
        gap = _gap_of(binding)
        if values is None or gap is None:
            continue
        samples.append(_sample(gap, _capture_of(binding, role), values, role))
    return samples


def _tcp_values(observation):
    if not isinstance(observation, (list, tuple)) or len(observation) < 2:
        return None
    position = _vec(observation[0], 3)
    quaternion = _vec(observation[1], 4)
    if position is None or quaternion is None:
        return None
    return {"position_world": position, "quaternion_xyzw": quaternion}


def _tcp_samples(context, bindings, anchor_gap, anchor_capture):
    samples = []
    if context.get("operation") == "get_current_eef_pose":
        values = _tcp_values(_plain(context.get("observation")))
        if values is not None:
            samples.append(_sample(anchor_gap, anchor_capture, values, "anchor"))
    for role in ("tcp_start", "tcp_end"):
        binding = bindings.get(role)
        values = _tcp_values(_observation_of(binding))
        gap = _gap_of(binding)
        if values is None or gap is None:
            continue
        samples.append(_sample(gap, _capture_of(binding, role), values, role))
    return samples


def _command(binding):
    parsed = _arguments_of(binding)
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
            "gap_public_calls": _gap_of(binding)}


def _part(binding):
    observation = _observation_of(binding)
    if not isinstance(observation, (list, tuple)) or len(observation) < 2:
        return None
    center = _vec(observation[0], 3)
    quaternion = _vec(observation[1], 4)
    if center is None or quaternion is None:
        return None
    return {"center_world": center, "quaternion_wxyz": quaternion,
            "gap_public_calls": _gap_of(binding)}


def _unique(samples):
    """One sample per public capture; identical captures are collapsed."""
    unique, seen = [], set()
    for sample in samples:
        key = sample["capture"]
        if key is not None and key in seen:
            continue
        if key is not None:
            seen.add(key)
        unique.append(sample)
    return unique


def _ordered_pair(samples):
    """Earlier/later sample by public-call gap, or (None, None)."""
    usable = [sample for sample in samples if sample.get("gap") is not None]
    if len(usable) < 2:
        return None, None
    usable.sort(key=lambda sample: sample["gap"], reverse=True)
    first, second = usable[0], usable[-1]
    if first["gap"] <= second["gap"]:
        return None, None
    return first, second


def prepare_inputs(context):
    from ours_public_api import InputUnavailable

    if not isinstance(context, dict):
        raise InputUnavailable("missing public context")
    bindings = context.get("public_bindings")
    if not isinstance(bindings, dict):
        raise InputUnavailable("missing public bindings")

    anchor_gap = 0
    anchor_capture = context.get("capture_id")
    if not isinstance(anchor_capture, str) or not anchor_capture:
        anchor_capture = None

    joints = _unique(_joint_samples(context, bindings, anchor_gap, anchor_capture))
    start, end = _ordered_pair(joints)
    if start is None or end is None:
        raise InputUnavailable("no ordered pair of per-pad aperture readings in the window")

    tcp = _unique(_tcp_samples(context, bindings, anchor_gap, anchor_capture))
    tcp_start, tcp_end = _ordered_pair(tcp)
    if tcp_start is None and tcp:
        tcp_start = max(tcp, key=lambda sample: sample["gap"])

    parts = []
    for role in ("part_start", "part_end"):
        estimate = _part(bindings.get(role))
        if estimate is not None and estimate.get("gap_public_calls") is not None:
            estimate["capture"] = _capture_of(bindings.get(role), role)
            parts.append(estimate)
    unique_parts, seen = [], set()
    for estimate in parts:
        if estimate["capture"] in seen:
            continue
        seen.add(estimate["capture"])
        unique_parts.append(estimate)
    part_start = part_end = None
    if len(unique_parts) >= 2:
        unique_parts.sort(key=lambda estimate: estimate["gap_public_calls"], reverse=True)
        if unique_parts[0]["gap_public_calls"] > unique_parts[-1]["gap_public_calls"]:
            part_start, part_end = unique_parts[0], unique_parts[-1]
    if part_start is None and unique_parts:
        part_start = max(unique_parts, key=lambda estimate: estimate["gap_public_calls"])
    for estimate in (part_start, part_end):
        if estimate is not None:
            estimate.pop("capture", None)

    def _tcp_payload(sample):
        if sample is None:
            return None
        payload = dict(sample["values"])
        payload["gap_public_calls"] = sample["gap"]
        return payload

    return {
        "arm": 0,
        "aperture_start_rad": list(start["values"]),
        "aperture_end_rad": list(end["values"]),
        "aperture_start_gap": int(start["gap"]),
        "aperture_end_gap": int(end["gap"]),
        "tcp_start": _tcp_payload(tcp_start),
        "tcp_end": _tcp_payload(tcp_end),
        "motion_command": _command(bindings.get("motion_command")),
        "part_start": part_start,
        "part_end": part_end,
    }
