"""Prepare docking-pose inputs from one saved public get_object_pose capture.

The saved context is the only evidence: one capture of a known target entity
(``context.target_entity``) whose observation carries the observed world-frame
surface geometry of that entity.  Anything else is an incompatible context.

Returned tool inputs (see target.json):
  object_name         text label of the observed target entity
  object_center_world [x, y, z] metres, world frame, observed OBB centre
  object_extent_m     [ex, ey, ez] metres along the observed OBB axes, or None
  observation_frame   int camera frame index of the saved capture, or None
  observation_camera  text camera name of the saved capture, or None
"""
import math

from ours_public_api import InputUnavailable

OPERATION = "get_object_pose"
POSITION_KEYS = ("position", "center", "centre", "position_world", "obb_center",
                 "center_world", "centre_world")
EXTENT_KEYS = ("extent", "extent_m", "obb_extent", "bbox_extent")
BOX_KEYS = ("obb", "oriented_box", "oriented_bbox")
POINT_KEYS = ("points", "points_world")


def _number(value):
    """Finite float from a scalar-like value, else None."""
    if isinstance(value, bool) or isinstance(value, (str, bytes, dict)):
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
    """Finite float list of exactly ``length`` entries, else None."""
    if value is None or isinstance(value, (str, bytes, dict)):
        return None
    try:
        items = list(value)
    except TypeError:
        return None
    if len(items) != length:
        return None
    numbers = [_number(item) for item in items]
    if any(number is None for number in numbers):
        return None
    return numbers


def _first_vector(mapping, keys, length):
    """First finite vector among ``keys`` of a mapping, else None."""
    if not isinstance(mapping, dict):
        return None
    for key in keys:
        vector = _vector(mapping.get(key), length)
        if vector is not None:
            return vector
    return None


def _centroid(points):
    """Mean of the finite (N, 3) rows of a point array, else None."""
    if points is None or isinstance(points, (str, bytes, dict)):
        return None
    try:
        rows = list(points)
    except TypeError:
        return None
    total = [0.0, 0.0, 0.0]
    count = 0
    for row in rows:
        vector = _vector(row, 3)
        if vector is None:
            continue
        total = [acc + value for acc, value in zip(total, vector)]
        count += 1
    if not count:
        return None
    return [value / count for value in total]


def _observed_geometry(observation):
    """(centre_world, extent_m) from a recorded get_object_pose result."""
    centre = extent = None
    points = None
    box = None
    if isinstance(observation, dict):
        centre = _first_vector(observation, POSITION_KEYS, 3)
        extent = _first_vector(observation, EXTENT_KEYS, 3)
        for key in POINT_KEYS:
            if points is None and observation.get(key) is not None:
                points = observation.get(key)
        for key in BOX_KEYS:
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
            extent = _first_vector(box, EXTENT_KEYS, 3)
    if centre is None:
        centre = _centroid(points)
    if centre is None:
        raise InputUnavailable("no finite observed world position at this capture")
    return centre, extent


def _rounded(values):
    return [round(float(value), 6) for value in values]


def prepare_inputs(context):
    """Tool inputs for one saved get_object_pose capture, else InputUnavailable."""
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
        "observation_frame": frame,
        "observation_camera": camera,
    }
