"""Prepare one grasp-planner input from a single saved public cup observation.

The preparer receives exactly one saved public context.  For the recorded cup
reads that context is a ``get_object_pose`` call whose observation carries the
detected object model: world position, world XYZW orientation, full
bounding-box extents and the segmented object point cloud (plus the recorded
Open3D box record).  This module turns that recording into the planner's
``observed`` model and returns the tool-input dictionary; it never fetches a
new observation, never combines two captures and never reads reference truth.

Values are passed through in their recorded units and frame: every position is
world-frame metres and every quaternion is a unit XYZW quaternion in the world
frame.  Points are subsampled for transport but the AABB extremes are kept.
"""

import base64
import io
import math

import numpy as np

from ours_public_api import InputUnavailable

# Saved public operations this preparer can turn into a planner input.
SUPPORTED_OPERATIONS = ("get_object_pose",)
DEFAULT_STANDOFF_M = 0.06
MAX_POINTS = 512
MAX_EXTENT_M = 0.5


def _decode(value):
    """Restore a saved public value (nested __ours_type__ records included)."""
    if isinstance(value, dict):
        kind = value.get("__ours_type__")
        if kind is None:
            return {key: _decode(item) for key, item in value.items()}
        if kind == "ndarray":
            payload = value.get("npy")
            if not isinstance(payload, str):
                raise InputUnavailable("saved array has no payload")
            return np.load(io.BytesIO(base64.b64decode(payload)), allow_pickle=False)
        if kind == "dict":
            return {key: _decode(item) for key, item in value.get("items", {}).items()}
        if kind in ("list", "tuple"):
            items = [_decode(item) for item in value.get("items", [])]
            return tuple(items) if kind == "tuple" else items
        if kind in ("pointcloud", "oriented_box"):
            return {key: _decode(item) for key, item in value.items() if key != "__ours_type__"}
        if kind == "float":
            return float(value.get("value"))
        if kind == "bytes":
            return base64.b64decode(value.get("data", ""))
        raise InputUnavailable("unsupported saved value type: " + str(kind))
    if isinstance(value, (list, tuple)):
        return [_decode(item) for item in value]
    return value


def _vector(value, count):
    """Finite float list of the requested length, or None."""
    if value is None or isinstance(value, (str, bytes)):
        return None
    try:
        items = list(np.asarray(value, dtype=float).reshape(-1))
    except (TypeError, ValueError):
        return None
    if len(items) < count:
        return None
    out = [float(items[i]) for i in range(count)]
    return out if all(math.isfinite(v) for v in out) else None


def _points(value):
    """Nx3 finite world points, subsampled with the AABB extremes preserved."""
    if value is None:
        return []
    try:
        array = np.asarray(np.asarray(value, dtype=float))
    except (TypeError, ValueError):
        return []
    if array.ndim != 2 or array.shape[1] < 3 or array.shape[0] == 0:
        return []
    array = array[:, :3]
    keep = np.isfinite(array).all(axis=1)
    array = array[keep]
    if array.shape[0] == 0:
        return []
    if array.shape[0] > MAX_POINTS:
        stride = int(math.ceil(array.shape[0] / float(MAX_POINTS)))
        chosen = list(range(0, array.shape[0], stride))
        for axis in range(3):
            chosen.append(int(np.argmin(array[:, axis])))
            chosen.append(int(np.argmax(array[:, axis])))
        array = array[sorted(set(chosen))]
    return [[float(v) for v in row] for row in array]


def _label(context):
    label = context.get("target_entity")
    if isinstance(label, str) and label.strip():
        return label.strip()
    args = context.get("args")
    if isinstance(args, (list, tuple)) and args and isinstance(args[0], str) and args[0].strip():
        return args[0].strip()
    return "orange cup"


def _standoff(context):
    kwargs = context.get("kwargs")
    if isinstance(kwargs, dict):
        for key in ("pregrasp_distance_m", "approach_standoff_m"):
            value = kwargs.get(key)
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                value = float(value)
                if math.isfinite(value) and 0.0 < value <= 0.5:
                    return value
    return DEFAULT_STANDOFF_M


def _from_record(record):
    """Build the `observed` model from a decoded detection record."""
    if not isinstance(record, dict):
        return None
    position = _vector(record.get("position_world"), 3)
    orientation = _vector(record.get("orientation_xyzw"), 4)
    extent = _vector(record.get("extent_m"), 3)
    points = _points(record.get("points_world"))
    if position is None and not points:
        return None
    if position is None:
        array = np.asarray(points, dtype=float)
        position = [float(v) for v in 0.5 * (array.min(axis=0) + array.max(axis=0))]
    if orientation is None:
        orientation = [0.0, 0.0, 0.0, 1.0]
    norm = math.sqrt(sum(v * v for v in orientation))
    if not norm or not math.isfinite(norm):
        orientation = [0.0, 0.0, 0.0, 1.0]
    else:
        orientation = [v / norm for v in orientation]
    if extent is None:
        if points:
            array = np.asarray(points, dtype=float)
            extent = [float(v) for v in (array.max(axis=0) - array.min(axis=0))]
        else:
            extent = [0.1, 0.1, 0.1]
    if max(extent) <= 0.0 or max(extent) > MAX_EXTENT_M:
        if max(extent) > MAX_EXTENT_M:
            raise InputUnavailable("observed model is larger than a cup")
    return {
        "position_world": position,
        "orientation_xyzw": orientation,
        "extent_m": extent,
        "points_world": points,
    }


def prepare_inputs(context):
    """One planner input from one saved public cup observation."""
    if not isinstance(context, dict):
        raise InputUnavailable("no saved public context")
    operation = context.get("operation")
    if operation not in SUPPORTED_OPERATIONS:
        raise InputUnavailable("unsupported saved operation: " + str(operation))

    observation = _decode(context.get("observation"))
    if observation is None:
        raise InputUnavailable("saved context carries no observation")

    candidates = []
    record = None
    if isinstance(observation, dict):
        if isinstance(observation.get("candidates"), (list, tuple)):
            candidates = [_candidate(entry) for entry in observation["candidates"]]
            candidates = [entry for entry in candidates if entry is not None]
        record = observation if "position_world" in observation else observation.get("observed")
    elif isinstance(observation, (list, tuple)):
        if len(observation) < 3:
            raise InputUnavailable("saved observation record is too short")
        record = {
            "position_world": observation[0],
            "orientation_xyzw": observation[1],
            "extent_m": observation[2],
            "points_world": observation[3] if len(observation) > 3 else None,
        }
        # The recorded 5th element is the Open3D box record; it repeats the
        # geometry already carried by fields 0-3, so it is not needed here.

    observed = _from_record(record)
    if observed is None:
        raise InputUnavailable("saved observation carries no object model")

    return {
        "source_operation": str(operation),
        "object_label": _label(context),
        "approach_standoff_m": _standoff(context),
        "candidates": candidates,
        "observed": observed,
    }


def _candidate(entry):
    """Normalise one recorded GraspNet proposal, or None when unusable."""
    if not isinstance(entry, dict):
        return None
    grasp = _vector(entry.get("grasp_position_world"), 3)
    pregrasp = _vector(entry.get("pregrasp_position_world"), 3)
    grasp_q = _vector(entry.get("grasp_quaternion_xyzw"), 4)
    pregrasp_q = _vector(entry.get("pregrasp_quaternion_xyzw"), 4)
    if grasp is None or pregrasp is None:
        return None
    if grasp_q is None or pregrasp_q is None:
        return None
    out = {
        "pregrasp_position_world": pregrasp,
        "grasp_position_world": grasp,
        "pregrasp_quaternion_xyzw": pregrasp_q,
        "grasp_quaternion_xyzw": grasp_q,
    }
    index = entry.get("index")
    if isinstance(index, int) and not isinstance(index, bool):
        out["index"] = index
    return out
