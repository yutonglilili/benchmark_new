"""Extract one recorded get_object_pose public context into the frozen p01 inputs.

Only the already-decoded public call is read: the recorded query label and the
recorded observation (world OBB centre, WXYZ quaternion, segmented world point
cloud).  Nothing is synthesized, no detection is re-run and the recorded result
is not reinterpreted as a task verdict.
"""
import math

POINT_LIMIT = 64


def _numbers(value, size):
    """Finite float list of an exact length from a decoded public ndarray/list."""
    import numpy as np

    array = np.asarray(value, dtype=float).reshape(-1)
    if array.size != size:
        raise ValueError("recorded vector does not have " + str(size) + " entries")
    out = [float(x) for x in array]
    if not all(math.isfinite(x) for x in out):
        raise ValueError("recorded geometry is not finite")
    return out


def _point_sample(value):
    """Stride sample of the recorded segmented cloud, plus the recorded count."""
    import numpy as np

    array = np.asarray(value, dtype=float)
    if array.ndim != 2 or array.shape[1] != 3:
        raise ValueError("recorded segmented cloud is not (N, 3)")
    count = int(array.shape[0])
    if count == 0:
        return [], 0
    keep = array[np.isfinite(array).all(axis=1)]
    if keep.shape[0] == 0:
        return [], count
    stride = max(1, int(math.ceil(keep.shape[0] / float(POINT_LIMIT))))
    sample = keep[::stride][:POINT_LIMIT]
    return [[float(x) for x in row] for row in sample], count


def _observation_parts(observation):
    """(centre, quaternion, points) from the recorded get_object_pose return."""
    if observation is None:
        return None, None, []
    if isinstance(observation, dict):
        centre = observation.get("position")
        if centre is None:
            centre = observation.get("center")
        quaternion = observation.get("quaternion_wxyz")
        if quaternion is None:
            quaternion = observation.get("quaternion")
        points = observation.get("points")
    elif isinstance(observation, (list, tuple)):
        if len(observation) == 5:
            centre, quaternion, _extent, points = (observation[0], observation[1],
                                                   observation[2], observation[3])
        elif len(observation) == 4:
            centre, quaternion, points = observation[0], observation[1], observation[2]
        else:
            raise ValueError("unexpected recorded get_object_pose return arity")
    else:
        raise ValueError("unexpected recorded get_object_pose return")
    centre = None if centre is None else _numbers(centre, 3)
    quaternion = None if quaternion is None else _numbers(quaternion, 4)
    points, count = ([], 0) if points is None else _point_sample(points)
    return centre, quaternion, (points, count)


def prepare_inputs(context):
    """Decoded public context -> the frozen p01 input_schema dictionary."""
    if not isinstance(context, dict):
        raise ValueError("recorded public context must be an object")
    args = context.get("args") or []
    label = args[0] if len(args) > 0 else context.get("target_entity")
    if not isinstance(label, str) or not label.strip():
        raise ValueError("recorded get_object_pose call has no object label")
    centre, quaternion, (points, count) = _observation_parts(context.get("observation"))
    return {
        "object_label": label,
        "obb_center_world": centre,
        "obb_quaternion_wxyz": quaternion,
        "surface_points_world": points,
        "source_point_count": count,
    }
