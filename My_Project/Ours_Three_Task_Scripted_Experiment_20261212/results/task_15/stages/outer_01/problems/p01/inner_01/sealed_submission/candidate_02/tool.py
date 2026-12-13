import math

import numpy as np


def _rejected(reason, axis=None, blocked=None):
    return {"status": "rejected", "reason": reason, "axis": axis,
            "blocked_by": blocked}


def _points(value):
    empty = np.zeros((0, 3), dtype=float)
    if value is None:
        return empty
    try:
        items = list(value)
    except Exception:
        return empty
    rows = []
    for item in items:
        if item is None:
            continue
        try:
            vector = np.asarray(item, dtype=float).reshape(-1)
        except Exception:
            continue
        if vector.size != 3:
            continue
        if not bool(np.all(np.isfinite(vector))):
            continue
        rows.append((float(vector[0]), float(vector[1]), float(vector[2])))
    if not rows:
        return empty
    return np.asarray(rows, dtype=float)


def _base(value):
    try:
        numbers = [float(value["x"]), float(value["y"]),
                   float(value["z"]), float(value["yaw_rad"])]
    except Exception:
        return None
    if not all(math.isfinite(number) for number in numbers):
        return None
    return numbers[0], numbers[1], numbers[2], numbers[3]


def _to_base(points, base):
    bx, by, bz, yaw = base
    c = math.cos(yaw)
    s = math.sin(yaw)
    dx = points[:, 0] - bx
    dy = points[:, 1] - by
    result = np.empty((points.shape[0], 3), dtype=float)
    result[:, 0] = c * dx + s * dy
    result[:, 1] = -s * dx + c * dy
    result[:, 2] = points[:, 2] - bz
    return result


def _echo(value):
    if value is None:
        return None
    try:
        items = [float(item) for item in list(value)]
    except Exception:
        return None
    if len(items) != 4:
        return None
    if not all(math.isfinite(item) for item in items):
        return None
    return items


def run(inputs):
    data = inputs if isinstance(inputs, dict) else {}

    cloud = _points(data.get("destination_cloud"))
    if cloud.shape[0] < 20:
        return _rejected("destination_cloud_insufficient")

    base = _base(data.get("base"))
    if base is None:
        return _rejected("base_pose_invalid")
    bx, by, bz, yaw = base
    cos_yaw = math.cos(yaw)
    sin_yaw = math.sin(yaw)

    ahead = _to_base(cloud, base)
    ahead = ahead[ahead[:, 0] >= 0.05]
    if ahead.shape[0] < 20:
        return _rejected("destination_not_ahead_of_base")

    rank = np.sort(ahead[:, 0])
    total = int(rank.size)
    front = float(rank[min(total - 1, int(math.floor(0.05 * total)))])
    interior = ahead[ahead[:, 0] > front + 0.05]
    interior_count = int(interior.shape[0])

    if interior_count < 8:
        lateral_reason = "interior_points_below_minimum"
        lateral_lo = None
        lateral_hi = None
    else:
        lateral_lo = float(interior[:, 1].min())
        lateral_hi = float(interior[:, 1].max())
        if lateral_hi - lateral_lo < 0.020:
            lateral_reason = "interior_lateral_span_below_resolution"
            lateral_lo = None
            lateral_hi = None
        else:
            lateral_reason = None
    if lateral_reason is None:
        lateral_center = 0.5 * (lateral_lo + lateral_hi)
    else:
        lateral_center = None

    if lateral_reason is not None:
        vertical_reason = "opening_lateral_interval_unresolved"
        vertical_lo = None
        vertical_hi = None
    else:
        vertical_lo = float(interior[:, 2].min())
        vertical_hi = float(interior[:, 2].max())
        if vertical_hi - vertical_lo < 0.030:
            vertical_reason = "interior_vertical_span_below_resolution"
            vertical_lo = None
            vertical_hi = None
        else:
            vertical_reason = None

    if vertical_reason is not None:
        floor_reason = "opening_vertical_interval_unresolved"
        floor_height = None
    else:
        lowest = float(interior[:, 2].min())
        support = int(np.count_nonzero(interior[:, 2] <= lowest + 0.010))
        if support >= 4:
            floor_reason = None
            floor_height = lowest
        else:
            floor_reason = "interior_floor_surface_not_resolved"
            floor_height = None

    if lateral_reason is not None:
        depth_reason = "opening_lateral_interval_unresolved"
        max_depth = None
    else:
        depth_reason = None
        back = float(interior[:, 0].max())
        reach_cap = math.sqrt(max(0.0, 0.65 * 0.65 - lateral_center * lateral_center))
        max_depth = max(0.0, min(back - 0.020, reach_cap) - front)

    try:
        joint4 = float(data.get("joint4_position_m"))
    except Exception:
        joint4 = 0.0
    joint4_remaining = max(0.0, 0.46 - joint4)

    held = _points(data.get("held_object_points"))
    obj_h = None
    obj_w = None
    held_reason = None
    if held.shape[0] < 8:
        held_reason = "held_object_cloud_unavailable"
    else:
        held_local = _to_base(held, base)
        obj_h = float(held_local[:, 2].max() - held_local[:, 2].min())
        obj_w = float(max(held_local[:, 1].max() - held_local[:, 1].min(),
                          held_local[:, 0].max() - held_local[:, 0].min()))
        if obj_h < 0.005 or obj_w < 0.005:
            obj_h = None
            obj_w = None
            held_reason = "held_object_extent_below_resolution"

    offset = None
    raw_offset = data.get("tcp_to_object_bottom_m")
    if raw_offset is not None:
        try:
            candidate_offset = float(raw_offset)
        except Exception:
            candidate_offset = None
        if candidate_offset is not None and math.isfinite(candidate_offset):
            offset = candidate_offset
    offset_reason = None if offset is not None else "offset_not_measured_while_held"

    if (lateral_reason is None and vertical_reason is None
            and obj_h is not None and obj_w is not None):
        if (lateral_hi - lateral_lo) - obj_w < 0.020:
            return _rejected("held_object_cannot_pass_opening", "lateral",
                             "opening_lateral_span")
        if (vertical_hi - vertical_lo) - obj_h < 0.010:
            return _rejected("held_object_cannot_pass_opening", "vertical",
                             "opening_vertical_span")
        if max_depth is not None and max_depth < 0.020:
            return _rejected("held_object_cannot_pass_opening", None,
                             "insertion_depth_below_minimum")

    rest_bottom = None if floor_height is None else floor_height + 0.004
    cross_bottom = None
    if vertical_reason is None and obj_h is not None and obj_w is not None:
        raw_cross = 0.5 * (vertical_lo + vertical_hi - obj_h)
        low = vertical_lo + 0.004
        high = vertical_hi - obj_h - 0.004
        cross_bottom = min(max(raw_cross, low), high)

    advance = None
    if max_depth is not None:
        advance = min(max(0.5 * max_depth, 0.010), 0.090, max_depth - 0.005)

    def waypoint(name, forward, bottom):
        lateral = lateral_center
        tcp_height = None
        tcp_position = None
        if (forward is not None and lateral is not None and bottom is not None
                and offset is not None):
            tcp_height = bottom + offset
            tcp_position = [bx + cos_yaw * forward - sin_yaw * lateral,
                            by + sin_yaw * forward + cos_yaw * lateral,
                            bz + tcp_height]
        contact = None
        if (forward is not None and lateral is not None and bottom is not None
                and obj_w is not None and obj_h is not None):
            half = 0.5 * obj_w
            mask = ((np.abs(ahead[:, 0] - forward) < half)
                    & (np.abs(ahead[:, 1] - lateral) < half)
                    & (ahead[:, 2] > bottom)
                    & (ahead[:, 2] < bottom + obj_h))
            contact = bool(mask.any())
        reachable = None
        blocked_by = None
        if tcp_height is not None and obj_w is not None and obj_h is not None:
            radius = math.hypot(forward, lateral)
            if radius < 0.10 or radius > 0.65 or tcp_height < 0.02:
                reachable = False
                blocked_by = "target_unreachable"
            elif tcp_height > 0.35 + joint4_remaining:
                reachable = False
                blocked_by = "joint4_headroom_insufficient"
            elif contact:
                reachable = False
                blocked_by = "held_volume_collides"
            else:
                reachable = True
                blocked_by = None
        clearance = None
        if (lateral is not None and obj_w is not None and obj_h is not None
                and bottom is not None and vertical_reason is None):
            margin = min(lateral - 0.5 * obj_w - lateral_lo,
                         lateral_hi - (lateral + 0.5 * obj_w),
                         bottom - vertical_lo,
                         vertical_hi - (bottom + obj_h))
            clearance = 0.0 if (margin < 0.0 or contact) else max(0.0, margin)
        return {"name": name,
                "forward_m": forward,
                "lateral_m": lateral,
                "object_bottom_height_m": bottom,
                "tcp_position_world": tcp_position,
                "reachable": reachable,
                "blocked_by": blocked_by,
                "clearance_m": clearance}

    waypoints = [waypoint("pre_insert", front - 0.100, cross_bottom)]
    if advance is None:
        waypoints.append(waypoint("through_opening", None, cross_bottom))
        waypoints.append(waypoint("inserted", None, cross_bottom))
        waypoints.append(waypoint("release", None, rest_bottom))
    else:
        waypoints.append(waypoint("through_opening", front + 0.5 * advance,
                                  cross_bottom))
        waypoints.append(waypoint("inserted", front + advance, cross_bottom))
        waypoints.append(waypoint("release", front + advance, rest_bottom))

    echo = _echo(data.get("approach_orientation_xyzw"))
    release_waypoint = waypoints[3]
    if release_waypoint["reachable"] is True:
        release_pose = {"position_world": list(release_waypoint["tcp_position_world"]),
                        "orientation_xyzw": echo,
                        "object_bottom_height_m": rest_bottom}
        release_reason = None
    else:
        release_pose = None
        if lateral_reason is not None:
            release_reason = "opening_lateral_interval_unresolved"
        elif vertical_reason is not None:
            release_reason = "opening_vertical_interval_unresolved"
        elif floor_height is None:
            release_reason = "interior_floor_height_m_unresolved"
        elif obj_h is None or obj_w is None:
            release_reason = "held_object_dimensions_unavailable"
        elif offset is None:
            release_reason = "tcp_to_object_bottom_m_unavailable"
        else:
            release_reason = "release_waypoint_not_reachable"

    if all(w["reachable"] is False for w in waypoints):
        return _rejected("no_reachable_waypoint", None,
                         release_waypoint["blocked_by"])

    return {
        "status": "planned",
        "destination": {"front_forward_m": front,
                        "lateral_center_m": lateral_center},
        "opening": {"lateral_lo_m": lateral_lo,
                    "lateral_hi_m": lateral_hi,
                    "vertical_lo_m": vertical_lo,
                    "vertical_hi_m": vertical_hi},
        "interior_floor_height_m": floor_height,
        "max_insertion_depth_m": max_depth,
        "joint4_travel_remaining_m": joint4_remaining,
        "held_object": {"height_m": obj_h, "max_width_m": obj_w},
        "approach_orientation_xyzw": echo,
        "waypoints": waypoints,
        "release_pose": release_pose,
        "unavailable_reason": {
            "opening_lateral_interval": lateral_reason,
            "opening_vertical_interval": vertical_reason,
            "interior_floor_height_m": floor_reason,
            "max_insertion_depth_m": depth_reason,
            "held_object_dimensions": held_reason,
            "tcp_to_object_bottom_m": offset_reason,
            "release_pose": release_reason,
        },
    }
