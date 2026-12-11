"""Prepare one public telemetry window for the graded pinch/articulated estimator.

The window ends at the graded public call (a 20-D joint-state reading) and starts
at the nearest strictly earlier joint-state reading of the same episode, with the
optional earlier TCP pose, commanded TCP target and door-panel estimate carried
along.  Every field is a public reading or a public call gap; nothing private and
no recorded outcome enters the tool input.
"""

import numpy as np

from ours_public_api import InputUnavailable

APERTURE_INDEX = (16, 17)   # per-finger apertures of the selected gripper
JOINT_DIM = 20


def _restore(value):
    """Undo the public replay wrapper of one context value (best effort)."""
    try:
        from public_codec import restore_public
    except ImportError:  # pragma: no cover - isolated worker layout
        return value
    try:
        return restore_public(value)
    except (TypeError, ValueError, KeyError):
        return value


def _numbers(value, count):
    """Decoded finite float list of an exact length, else None."""
    try:
        array = np.asarray(_restore(value), dtype=float).reshape(-1)
    except (TypeError, ValueError):
        return None
    if array.size != count or not bool(np.all(np.isfinite(array))):
        return None
    return [float(item) for item in array]


def _items(value):
    """Decoded sequence of a public value, else None."""
    value = _restore(value)
    if value is None or isinstance(value, (str, bytes, dict)):
        return None
    try:
        return list(value)
    except TypeError:
        return None


def _entry(context, role):
    bindings = context.get("public_bindings")
    if not isinstance(bindings, dict):
        return None
    entry = bindings.get(role)
    return entry if isinstance(entry, dict) else None


def _public(entry):
    """Decoded public context of an available binding, else None."""
    if not isinstance(entry, dict) or entry.get("status") != "available":
        return None
    ctx = entry.get("context")
    return ctx if isinstance(ctx, dict) else None


def _gap(entry):
    if not isinstance(entry, dict):
        return None
    gap = entry.get("public_call_gap")
    if isinstance(gap, bool) or gap is None:
        return None
    try:
        out = int(gap)
    except (TypeError, ValueError):
        return None
    if float(out) != float(gap) or out < 0:
        return None
    return out


def _observation(ctx):
    if not isinstance(ctx, dict):
        return None
    return ctx.get("observation")


def _joints(ctx):
    return _numbers(_observation(ctx), JOINT_DIM)


def _aperture(joints):
    if joints is None:
        return None
    return [float(joints[i]) for i in APERTURE_INDEX]


def _tcp(ctx):
    """position_world and quaternion_xyzw of a get_current_eef_pose public call."""
    obs = _observation(ctx)
    items = _items(obs)
    if items is not None and len(items) >= 2:
        position, quat = _numbers(items[0], 3), _numbers(items[1], 4)
        if position is not None and quat is not None:
            return position, quat
    if isinstance(_restore(obs), dict):
        block = _restore(obs)
        position = _numbers(block.get("position", block.get("tcp_xyz")), 3)
        quat = _numbers(block.get("quaternion", block.get("quaternion_xyzw")), 4)
        if position is not None and quat is not None:
            return position, quat
    return None


def _command(ctx):
    """target position and quaternion_wxyz of a solve_ik public call."""
    if not isinstance(ctx, dict):
        return None
    args = _items(ctx.get("args")) or []
    kwargs = _restore(ctx.get("kwargs"))
    if not isinstance(kwargs, dict):
        kwargs = {}
    position = _numbers(args[0], 3) if len(args) > 0 else None
    quat = _numbers(args[1], 4) if len(args) > 1 else None
    if position is None:
        position = _numbers(kwargs.get("position"), 3)
    if quat is None:
        quat = _numbers(kwargs.get("quaternion_wxyz"), 4)
    if position is None or quat is None:
        return None
    return position, quat


def _part(ctx):
    """OBB centre and quaternion_wxyz of a get_object_pose public call."""
    items = _items(_observation(ctx))
    if items is None or len(items) < 2:
        return None
    center, quat = _numbers(items[0], 3), _numbers(items[1], 4)
    if center is None or quat is None:
        return None
    return center, quat


def prepare_inputs(context):
    if not isinstance(context, dict):
        raise InputUnavailable("missing public context")

    end_aperture = _aperture(_joints(context))
    if end_aperture is None:
        raise InputUnavailable("the graded call is not a 20-D joint-state reading")

    start_entry = _entry(context, "joints_start")
    start_aperture = _aperture(_joints(_public(start_entry)))
    if start_aperture is None:
        raise InputUnavailable("no earlier readable joint-state reading in this episode")

    tcp_entry = _entry(context, "tcp_reference")
    tcp = _tcp(_public(tcp_entry))
    tcp_block = None if tcp is None else {"gap_public_calls": _gap(tcp_entry),
                                         "position_world": tcp[0],
                                         "quaternion_xyzw": tcp[1]}

    cmd_entry = _entry(context, "motion_command")
    cmd = _command(_public(cmd_entry))
    cmd_block = None if cmd is None else {"gap_public_calls": _gap(cmd_entry),
                                          "target_position_world": cmd[0],
                                          "target_quaternion_wxyz": cmd[1]}

    part_blocks = []
    for role in ("part_start", "part_end"):
        entry = _entry(context, role)
        part = _part(_public(entry))
        if part is None:
            part_blocks.append(None)
        else:
            part_blocks.append({"gap_public_calls": _gap(entry),
                                "center_world": part[0],
                                "quaternion_wxyz": part[1]})

    return {"arm": 0,
            "aperture_start_rad": [float(start_aperture[0]), float(start_aperture[1])],
            "aperture_end_rad": [float(end_aperture[0]), float(end_aperture[1])],
            "aperture_start_gap": _gap(start_entry),
            "tcp_reference": tcp_block,
            "motion_command": cmd_block,
            "part_start": part_blocks[0],
            "part_end": part_blocks[1]}
