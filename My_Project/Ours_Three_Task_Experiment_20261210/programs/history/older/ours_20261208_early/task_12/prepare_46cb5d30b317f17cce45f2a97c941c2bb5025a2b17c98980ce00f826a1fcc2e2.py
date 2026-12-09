"""Extract one saved public door-panel cloud into the p01 input contract."""
import numpy as np

try:
    from ours_public_api import InputUnavailable
except Exception:  # pragma: no cover - Host provides the published signal
    class InputUnavailable(ValueError):
        pass


def prepare_inputs(context):
    """Decoded public get_object_pose context -> input_schema dictionary."""
    if not isinstance(context, dict):
        raise InputUnavailable("context is not a decoded observation record")
    observation = context.get("observation")
    points = None
    if isinstance(observation, (tuple, list)) and len(observation) >= 4:
        points = observation[3]
    elif isinstance(observation, dict):
        points = observation.get("points")
    if points is None:
        raise InputUnavailable("recorded observation carries no segmented point cloud")
    cloud = np.asarray(points, dtype=np.float64)
    if cloud.size == 0:
        raise InputUnavailable("segmented point cloud is empty")
    if cloud.ndim != 2 or cloud.shape[1] != 3:
        raise InputUnavailable("segmented point cloud is not shaped (N, 3)")
    operation = context.get("operation") or "get_object_pose"
    try:
        frame = int(context.get("input_frame"))
    except (TypeError, ValueError):
        frame = -1
    return {
        "operation": str(operation),
        "source_entity": str(context.get("target_entity") or ""),
        "input_camera": str(context.get("input_camera") or ""),
        "input_frame": frame,
        "points": np.ascontiguousarray(cloud, dtype=np.float64),
        "point_count": int(cloud.shape[0]),
    }
