"""p01 preparer: one recorded public get_object_pose capture -> one grasp query.

Extraction only, no candidate algorithm: the recorded world-frame cup cloud and
the recorded OBB side lengths are copied losslessly, the recorded object centre
and quaternion (which would give the answer away) are dropped, and provenance
strings are kept. Nothing is fabricated, re-sampled or read from another case.
"""
import numpy as np

try:  # lossless public codec: the recorded context may arrive encoded
    from public_codec import restore_public
except Exception:  # pragma: no cover
    def restore_public(value):
        return value

try:  # published public signal for "no compatible public capture"
    from ours_public_api import InputUnavailable
except Exception:  # pragma: no cover - standalone import in local checks
    class InputUnavailable(ValueError):
        pass

MIN_POINTS = 8
MAX_POINTS = 4096
SOURCE_OPERATION = "get_object_pose"


def _as_mapping(context):
    if isinstance(context, dict):
        return context
    data = getattr(context, "__dict__", None)
    if isinstance(data, dict):
        return dict(data)
    try:
        return dict(context)
    except Exception as exc:  # pragma: no cover
        raise InputUnavailable("context is not a readable public mapping") from exc


def _first_label(args):
    if isinstance(args, (list, tuple)) and args:
        return args[0]
    return None


def prepare_inputs(context):
    """Convert exactly one saved public context into the declared input object."""
    ctx = _as_mapping(context)
    for key in ("context", "capture", "record"):
        inner = ctx.get(key)
        if isinstance(inner, dict) and "observation" in inner:
            ctx = inner
            break
    operation = ctx.get("operation")
    if operation is not None and operation != SOURCE_OPERATION:
        raise InputUnavailable("no compatible public capture: operation %r is not %s"
                               % (operation, SOURCE_OPERATION))
    observation = restore_public(ctx.get("observation"))
    if not isinstance(observation, (list, tuple)) or len(observation) < 5:
        raise InputUnavailable("no compatible public capture: get_object_pose observation missing")
    label = restore_public(ctx.get("target_entity"))
    if label is None:
        label = _first_label(ctx.get("args"))
    if not isinstance(label, str) or "cup" not in label.lower():
        raise InputUnavailable("no compatible public capture: recorded target %r is not the cup" % (label,))
    _centre, _quaternion, extent, points, _obb = observation[:5]
    try:
        cloud = np.asarray(points, dtype=float)
        sides = np.asarray(extent, dtype=float).reshape(-1)
    except (TypeError, ValueError) as exc:
        raise InputUnavailable("no compatible public capture: undecodable cloud/extent") from exc
    if cloud.ndim != 2 or cloud.shape[0] < MIN_POINTS or cloud.shape[0] > MAX_POINTS or cloud.shape[1] != 3:
        raise InputUnavailable("no compatible public capture: cloud shape %r unusable" % (cloud.shape,))
    if sides.shape != (3,) or not np.isfinite(sides).all() or not (sides > 0.0).all():
        raise InputUnavailable("no compatible public capture: OBB extent %r unusable" % (sides.tolist(),))
    if not np.isfinite(cloud).all():
        raise InputUnavailable("no compatible public capture: cloud contains non-finite coordinates")
    camera_id = ctx.get("input_camera")
    camera_id = camera_id if isinstance(camera_id, str) else ""
    frame = ctx.get("input_frame")
    camera_frame = int(frame) if isinstance(frame, (int, np.integer)) and not isinstance(frame, bool) else -1
    return {
        "cup_cloud_world": cloud.astype(np.float32),
        "cup_obb_extent_m": sides.astype(np.float32),
        "source_operation": SOURCE_OPERATION,
        "camera_id": camera_id,
        "camera_frame": camera_frame,
    }
