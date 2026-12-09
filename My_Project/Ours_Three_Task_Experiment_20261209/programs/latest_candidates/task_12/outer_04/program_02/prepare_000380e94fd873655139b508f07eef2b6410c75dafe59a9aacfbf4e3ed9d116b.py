"""Freeze real pinch-frame cases from recorded lift2.get_object_pose contexts.

Each recorded context is one public segmentation call: observation[3] is the
world-frame segmented point cloud in metres. Only genuinely unusable evidence
(no detection, too few samples, degenerate spread) is excluded.
"""
import numpy as np

try:
    from ours_public_api import InputUnavailable
except ImportError:  # pragma: no cover - published helper path
    class InputUnavailable(ValueError):
        pass

MIN_POINTS = 12


def _points(observation):
    if not isinstance(observation, (list, tuple)) or len(observation) < 5:
        raise InputUnavailable("recorded get_object_pose return has no segmented points")
    raw = observation[3]
    if raw is None:
        raise InputUnavailable("no detection: observation[3] is null")
    points = np.asarray(raw, dtype=float)
    if points.ndim != 2 or points.shape[1] != 3:
        raise InputUnavailable("segmented points are not (N, 3)")
    if not np.isfinite(points).all():
        raise InputUnavailable("segmented points contain non-finite samples")
    if points.shape[0] < MIN_POINTS:
        raise InputUnavailable("fewer than %d segmented samples" % MIN_POINTS)
    centred = points - points.mean(axis=0)
    spread = np.linalg.svd(centred, compute_uv=False)
    if spread.size < 3 or not float(spread[0]) > 1e-6:
        raise InputUnavailable("degenerate patch with zero spatial spread")
    return points


def prepare_inputs(context):
    if not isinstance(context, dict):
        raise InputUnavailable("recorded context is not an object")
    if context.get("operation") not in (None, "get_object_pose"):
        raise InputUnavailable("context is not a get_object_pose call")
    points = _points(context.get("observation"))
    label = context.get("target_entity")
    if not isinstance(label, str) or not label.strip():
        args = context.get("args")
        label = args[0] if isinstance(args, (list, tuple)) and args and isinstance(args[0], str) else "segmented patch"
    frame = context.get("input_frame")
    frame = int(frame) if isinstance(frame, (int, float)) and not isinstance(frame, bool) else -1
    return {"points_world": [[float(x), float(y), float(z)] for x, y, z in points],
            "target_entity": label, "input_frame": frame}
