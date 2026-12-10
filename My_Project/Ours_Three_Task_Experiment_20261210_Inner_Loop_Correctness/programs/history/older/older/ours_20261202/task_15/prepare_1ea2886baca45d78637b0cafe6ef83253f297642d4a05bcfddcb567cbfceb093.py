"""Prepare docking-pose inputs from one saved public get_object_pose capture.

The saved context is the only evidence: a capture of a known target entity
(context.target_entity) whose observation carries the observed world-frame
surface geometry.  Anything else is an incompatible context.

Returned tool inputs (see target.json):
  object_name        text label of the observed target entity
  object_center_world [x, y, z] metres, world frame (observed OBB centre)
  object_extent_m    [ex, ey, ez] metres along the OBB axes, or None
  observation_frame  int camera frame index of the saved capture, or None
  observation_camera text camera name of the saved capture, or None
"""
import math

from ours_public_api import InputUnavailable

OPERATION = "get_object_pose"


def _scalar(value):
    """Finite float from a scalar-like value, or None."""
    if isinstance(value, (str, bytes)):
        return None
    if isinstance(value, dict):
        return None
    if hasattr(value, "__len__"):
        try:
            items = list(value)
        except TypeError:
            return None
        if len(items) != 1:
            return None
        value = items[0]
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _vector(value, length):
    """Finite float list of exactly ``length`` entries, or None."""
    if value is None or isinstance(value, (str, bytes, dict)):
        return None
    try:
        items = list(value)
    except TypeError:
        return None
    if len(items) != length:
        return None
    numbers = [_scalar(item) for item in items]
    if any(number is None for number in numbers):
        return None
    return numbers


def _rows(value):
    """Iterate a (N, M) array-like as a list of rows, or None."""
    if value is None or isinstance(value, (str, bytes, dict)):
        return None
    try:
        return [row for row in value]
    except TypeError:
        return None


def _centroid(points):
    """Mean of a finite (N, 3) point list, or None."""
    rows = _rows(points)
    if rows is None:
        return None
    total = [0.0, 0.0, 0.0]
    count = 0
    for row in rows:
        vector = _vector(row, 3)
        if vector is None:
            continue
        total = [a + b for a, b in zip(total, vector)]
        count += 1
    if not count:
        return None
    return [value / count for value in total]


def _first_vector(container, keys, length):
    """First finite vector among ``keys`` of a mapping, or None."""
    if not isinstance(container, dict):
        return None
    for key in keys:
        vector = _vector(container.get(key), length)
        if vector is not None:
            return vector
    return None


def _observed_geometry(observation):
    """(centre_world, extent_m, points) from a recorded get_object_pose result."""
    centre = extent = points = None
    box = None
    if isinstance(observation, dict):
        centre = _first_vector(observation, ("position", "center", "centre",
                                             "position_world", "obb_center"), 3)
        extent = _first_vector(observation, ("extent", "extent_m", "obb_extent",
                                             "bbox_extent"), 3)
        for key in ("points", "points_world"):
            if points is None and observation.get(key) is not None:
                points = observation.get(key)
        for key in ("obb", "oriented_box", "oriented_bbox"):
            if isinstance(observation.get(key), dict):
                box = observation[key]
                break
    elif isinstance(observation, (list, tuple)):
        items = list(observation)
        if items:
            centre = _vector(items[0], 3)
        if len(items) >= 3:
            extent = _vector(items[2], 3)
        if len(items) >= 4:
            points = items[3]
        if len(items) >= 5 and isinstance(items[4], dict):
            box = items[4]
    if box is not None:
        if centre is None:
            centre = _first_vector(box, ("center", "centre", "position"), 3)
        if extent is None:
            extent = _first_vector(box, ("extent", "extent_m"), 3)
    if centre is None:
        centre = _centroid(points)
    if centre is None:
        raise InputUnavailable("no finite observed world position at this capture")
    return centre, extent


def _rounded(values):
    return [round(float(value), 6) for value in values]


def prepare_inputs(context):
    if not isinstance(context, dict):
        raise InputUnavailable("saved context is not an object")
    if context.get("operation") != OPERATION:
        raise InputUnavailable("supported operation is " + OPERATION + " only")

    entity = context.get("target_entity")
    if not isinstance(entity, str) or not entity.strip():
        raise InputUnavailable("capture has no target_entity label for its observation")

    centre, extent = _observed_geometry(context.get("observation"))

    frame = context.get("input_frame")
    if isinstance(frame, bool) or not isinstance(frame, int):
        frame = None

    camera = context.get("input_camera")
    if not isinstance(camera, str) or not camera.strip():
        camera = None

    return {
        "object_name": entity.strip(),
        "object_center_world": _rounded(centre),
        "object_extent_m": None if extent is None else _rounded(extent),
        "observation_frame": None if frame is None else int(frame),
        "observation_camera": camera,
    }
