"""Resolve a recorded room.point destination by scanning the nested room table.

Rooms and points are matched as recorded mapping keys rather than through a
single indexing expression.  The matched pose is copied component-for-component
into the world SE(2) goal, and the planar travel distance uses the two planar
components of the recorded base and destination poses.
"""
import math


def _unresolved():
    return {"goal_pose_world_xyyaw": None, "planar_distance_m": None}


def run(inputs):
    """Return the exact recorded goal and planar distance, or declared nulls."""
    try:
        base = inputs["base_pose_world_xyyaw"]
        destinations = inputs["destinations_world_xyyaw"]
        requested = inputs["requested_destination"]
        if not isinstance(requested, str):
            return _unresolved()
        room_name, dot, point_name = requested.partition(".")
        if dot != "." or not room_name or not point_name:
            return _unresolved()

        pose = None
        for candidate_room, points in destinations.items():
            if candidate_room != room_name:
                continue
            for candidate_point, candidate_pose in points.items():
                if candidate_point == point_name:
                    pose = candidate_pose
                    break
            break
        if pose is None:
            return _unresolved()

        gx = float(pose[0])
        gy = float(pose[1])
        gyaw = float(pose[2])
        bx = float(base[0])
        by = float(base[1])
    except (KeyError, IndexError, TypeError, ValueError):
        return _unresolved()

    if not all(math.isfinite(v) for v in (gx, gy, gyaw, bx, by)):
        return _unresolved()
    dx = gx - bx
    dy = gy - by
    return {
        "goal_pose_world_xyyaw": [gx, gy, gyaw],
        "planar_distance_m": math.sqrt(dx * dx + dy * dy),
    }
