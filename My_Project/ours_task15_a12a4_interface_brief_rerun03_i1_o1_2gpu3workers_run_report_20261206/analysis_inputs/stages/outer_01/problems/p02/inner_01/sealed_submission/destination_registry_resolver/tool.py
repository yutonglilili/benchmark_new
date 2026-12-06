"""Resolve a recorded room.point destination through a flattened key registry.

The nested destination table is first projected to a flat ``"room.point"`` to
pose registry; the requested key is then looked up once.  The recorded pose is
returned unchanged as the world SE(2) goal and the planar distance is measured
between the recorded base xy and that same recorded destination xy.
"""
import math


def _unresolved():
    return {"goal_pose_world_xyyaw": None, "planar_distance_m": None}


def _registry(destinations):
    flat = {}
    for room_name, points in destinations.items():
        for point_name, pose in points.items():
            flat[str(room_name) + "." + str(point_name)] = pose
    return flat


def run(inputs):
    """Return the recorded navigation goal decision for one room context."""
    try:
        base = inputs["base_pose_world_xyyaw"]
        destinations = inputs["destinations_world_xyyaw"]
        requested = inputs["requested_destination"]
        if not isinstance(requested, str):
            return _unresolved()
        flat = _registry(destinations)
        pose = flat.get(requested)
        if pose is None:
            return _unresolved()
        base_xy = (float(base[0]), float(base[1]))
        goal = (float(pose[0]), float(pose[1]), float(pose[2]))
    except (KeyError, IndexError, TypeError, ValueError):
        return _unresolved()

    if not all(math.isfinite(v) for v in (goal[0], goal[1], goal[2], base_xy[0], base_xy[1])):
        return _unresolved()
    return {
        "goal_pose_world_xyyaw": [goal[0], goal[1], goal[2]],
        "planar_distance_m": math.dist(base_xy, (goal[0], goal[1])),
    }
