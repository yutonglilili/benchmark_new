"""Resolve a recorded room.point destination by direct nested table lookup.

The function copies the recorded destination pose unchanged into the world-frame
SE(2) goal and reports the xy-only Euclidean distance from the recorded base
pose to that recorded destination.  It never derives, snaps or reinterprets the
destination coordinates.
"""
import math


def _unresolved():
    return {"goal_pose_world_xyyaw": None, "planar_distance_m": None}


def run(inputs):
    """Return the recorded navigation goal decision for one room context.

    Parameters
    ----------
    inputs : mapping
        Frozen p02 input with ``base_pose_world_xyyaw``,
        ``destinations_world_xyyaw`` and ``requested_destination``.

    Returns
    -------
    dict
        ``{"goal_pose_world_xyyaw": [x_m, y_m, yaw_rad],
        "planar_distance_m": metres}`` on success, or the two declared nulls
        when the requested key cannot be resolved.
    """
    try:
        base = inputs["base_pose_world_xyyaw"]
        destinations = inputs["destinations_world_xyyaw"]
        requested = inputs["requested_destination"]
        if not isinstance(requested, str):
            return _unresolved()
        room, separator, point = requested.partition(".")
        if not separator or not room or not point:
            return _unresolved()
        pose = destinations[room][point]
        gx = float(pose[0])
        gy = float(pose[1])
        gyaw = float(pose[2])
        bx = float(base[0])
        by = float(base[1])
    except (KeyError, IndexError, TypeError, ValueError):
        return _unresolved()
    if not all(math.isfinite(v) for v in (gx, gy, gyaw, bx, by)):
        return _unresolved()
    return {
        "goal_pose_world_xyyaw": [gx, gy, gyaw],
        "planar_distance_m": math.hypot(gx - bx, gy - by),
    }
