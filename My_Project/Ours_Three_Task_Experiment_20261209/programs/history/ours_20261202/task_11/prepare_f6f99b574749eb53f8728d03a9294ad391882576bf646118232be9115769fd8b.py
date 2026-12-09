"""Prepare one drawer-part patch-estimation input from a saved get_object_pose capture.

Goal (see target.json): from the public detection record of a named part of the
white bedside table's drawer, estimate the world-frame centre of the drawer's
observed visible patch, its oriented extents/axes, and the horizontal pull axis.

A saved context is ONE capture.  Only get_object_pose captures carry segmented
part geometry, and only captures that keep the camera/frame identity of the
saved view can be checked against the recorded visible-patch centre, so other
captures raise InputUnavailable.
"""
import numpy as np

from ours_public_api import InputUnavailable

MIN_POINTS = 3
POSE_TOL = 1e-9


def _numeric(value, name):
    try:
        return np.asarray(value, dtype=float)
    except (TypeError, ValueError) as exc:
        raise InputUnavailable(name + " is not numeric") from exc


def _vector(value, size, name):
    array = _numeric(value, name)
    if array.shape != (size,):
        raise InputUnavailable(name + " has shape " + str(array.shape) + ", expected " + str((size,)))
    if not np.isfinite(array).all():
        raise InputUnavailable(name + " contains non-finite values")
    return [float(x) for x in array]


def _points(value):
    array = _numeric(value, "points_world")
    if array.ndim != 2 or array.shape[1] != 3:
        raise InputUnavailable("points_world has shape " + str(array.shape) + ", expected (N, 3)")
    array = array[np.isfinite(array).all(axis=1)]
    if len(array) < MIN_POINTS:
        raise InputUnavailable("fewer than %d finite segmented points" % MIN_POINTS)
    return [[float(x) for x in row] for row in array]


def _obb(value):
    if value is None:
        return None
    if not isinstance(value, dict):
        raise InputUnavailable("obb record is not an object")
    center = value.get("center", value.get("center_world"))
    extent = value.get("extent", value.get("extent_m"))
    rotation = value.get("R", value.get("rotation", value.get("rotation_world")))
    if center is None or extent is None or rotation is None:
        raise InputUnavailable("obb record lacks center/extent/rotation")
    rotation = _numeric(rotation, "obb.rotation_world")
    if rotation.shape != (3, 3):
        raise InputUnavailable("obb.rotation_world has shape " + str(rotation.shape))
    if not np.isfinite(rotation).all():
        raise InputUnavailable("obb.rotation_world contains non-finite values")
    return {
        "center_world": _vector(center, 3, "obb.center_world"),
        "extent_m": _vector(extent, 3, "obb.extent_m"),
        "rotation_world": [[float(x) for x in row] for row in rotation],
    }


def _fields(observation):
    """Return (position, quaternion, extent, points, obb) from the public record."""
    if isinstance(observation, dict):
        position = observation.get("position", observation.get("position_world"))
        quaternion = observation.get("quaternion", observation.get("quaternion_wxyz"))
        extent = observation.get("extent", observation.get("extent_m"))
        points = observation.get("points", observation.get("points_world"))
        obb = observation.get("obb", observation.get("oriented_box"))
        return position, quaternion, extent, points, obb
    if isinstance(observation, (list, tuple)):
        if len(observation) != 5:
            raise InputUnavailable("observation has %d entries, expected the 5-tuple" % len(observation))
        return tuple(observation)
    raise InputUnavailable("observation type %s is not a get_object_pose record"
                           % type(observation).__name__)


def prepare_inputs(context):
    if not isinstance(context, dict):
        raise InputUnavailable("context must be an object")
    if context.get("operation") != "get_object_pose":
        raise InputUnavailable("only get_object_pose captures carry segmented part geometry")

    camera = context.get("input_camera")
    frame = context.get("input_frame")
    if not isinstance(camera, str) or not camera:
        raise InputUnavailable("capture has no input_camera")
    if type(frame) is not int:
        raise InputUnavailable("capture has no integer input_frame")

    args = context.get("args") or []
    entity = context.get("target_entity")
    if not isinstance(entity, str) or not entity:
        entity = args[0] if isinstance(args, (list, tuple)) and args and isinstance(args[0], str) else None
    if not entity:
        raise InputUnavailable("capture has no target part name")

    position, quaternion, extent, points, obb = _fields(context.get("observation"))
    if position is None or quaternion is None:
        raise InputUnavailable("detector returned no confident part pose (below-threshold detection)")
    if points is None:
        raise InputUnavailable("detector returned no segmented point cloud")

    quat = _vector(quaternion, 4, "quaternion_wxyz")
    norm = float(np.linalg.norm(np.asarray(quat)))
    if not np.isfinite(norm) or norm < POSE_TOL:
        raise InputUnavailable("quaternion_wxyz is degenerate")

    prepared = {
        "entity": entity,
        "camera": camera,
        "frame": int(frame),
        "position_world": _vector(position, 3, "position_world"),
        "quaternion_wxyz": quat,
        "extent_m": None if extent is None else _vector(extent, 3, "extent_m"),
        "points_world": _points(points),
        "obb": _obb(obb),
    }
    return prepared
