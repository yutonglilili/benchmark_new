"""Extract one recorded get_object_pose orange-cup segmentation.

Pure extraction/validation of already-recorded public values. No candidate
algorithm, no fabricated capture and no private reference is used here.
"""
import numpy as np

try:
    from ours_public_api import InputUnavailable
except Exception:  # pragma: no cover - published module is normally importable
    class InputUnavailable(ValueError):
        pass

CUP_LABELS = ("orange cup", "cup")
TCP_REFERENCE = "lift2_tcp:gripper_center;+X approach;world"
GRASP_DEPTH_FRACTION = 0.35
PREGRASP_STANDOFF_M = 0.06
MIN_POINTS = 12


def _vector(value, size):
    array = np.asarray(value, dtype=float)
    if array.shape != (size,) or not np.isfinite(array).all():
        raise InputUnavailable("recorded vector is not %d finite numbers" % size)
    return [float(x) for x in array]


def prepare_inputs(context):
    if not isinstance(context, dict):
        raise InputUnavailable("context is not a decoded mapping")
    if context.get("operation") != "get_object_pose":
        raise InputUnavailable("context is not a recorded get_object_pose read")
    entity = context.get("target_entity")
    if entity not in CUP_LABELS:
        raise InputUnavailable("recorded target entity is not the orange cup: %r" % (entity,))
    observation = context.get("observation")
    if not isinstance(observation, (list, tuple)) or len(observation) < 4:
        raise InputUnavailable("recorded observation lacks position/quaternion/extent/points")
    center_raw, quaternion_raw, extent_raw, points_raw = observation[0], observation[1], observation[2], observation[3]
    if center_raw is None or quaternion_raw is None or extent_raw is None or points_raw is None:
        raise InputUnavailable("recorded low-score detection returned no segmentation")
    center = _vector(center_raw, 3)
    quaternion = _vector(quaternion_raw, 4)
    extent = _vector(extent_raw, 3)
    if any(value < 0.0 for value in extent):
        raise InputUnavailable("recorded extent is negative")
    points = np.asarray(points_raw, dtype=float)
    if points.ndim != 2 or points.shape[1] != 3:
        raise InputUnavailable("recorded point cloud is not (N,3)")
    if points.shape[0] < MIN_POINTS:
        raise InputUnavailable("recorded point cloud has fewer than %d points" % MIN_POINTS)
    if not np.isfinite(points).all():
        raise InputUnavailable("recorded point cloud contains non-finite values")
    return {
        "object_name": str(entity),
        "tcp_reference": TCP_REFERENCE,
        "center_world": center,
        "quaternion_wxyz": quaternion,
        "extent_m": extent,
        "points_world": [[float(x) for x in row] for row in points],
        "grasp_depth_fraction": GRASP_DEPTH_FRACTION,
        "pregrasp_standoff_m": PREGRASP_STANDOFF_M,
    }
