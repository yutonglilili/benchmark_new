import math


def _reject(reason, axis=None, blocked_by=None):
    return {"status": "rejected", "reason": reason, "axis": axis,
            "blocked_by": blocked_by}


def _rows(points):
    rows = []
    if points is None:
        return rows
    try:
        items = list(points)
    except Exception:
        return rows
    for item in items:
        if item is None:
            continue
        try:
            if len(item) != 3:
                continue
            x = float(item[0])
            y = float(item[1])
            z = float(item[2])
        except Exception:
            continue
        if math.isfinite(x) and math.isfinite(y) and math.isfinite(z):
            rows.append((x, y, z))
    return rows


def _base_of(value):
    try:
        x = float(value["x"])
        y = float(value["y"])
        z = float(value["z"])
        yaw = float(value["yaw_rad"])
    except Exception:
        return None
    if not all(math.isfinite(v) for v in (x, y, z, yaw)):
        return None
    return x, y, z, yaw


def _to_frame(rows, base):
    bx, by, bz, yaw = base
    c = math.cos(yaw)
    s = math.sin(yaw)
    out = []
    for px, py, pz in rows:
        dx = px - bx
        dy = py - by
        out.append((c * dx + s * dy, -s * dx + c * dy, pz - bz))
    return out


def _echo(value):
    if value is None:
        return None
    try:
        items = list(value)
    except Exception:
        return None
    if len(items) != 4:
        return None
    out = []
    for item in items:
        try:
            number = float(item)
        except Exception:
            return None
        if not math.isfinite(number):
            return None
        out.append(number)
    return out


def _swept_contact(grid, forward, lateral, bottom, width, height):
    half = 0.5 * width
    top = bottom + height
    for pf, pl, ph in grid:
        if abs(pf - forward) < half and abs(pl - lateral) < half and bottom < ph < top:
            return True
    return False


def _waypoint(name, lateral, forward, bottom, offset, grid, obj_w, obj_h,
              lat_lo, lat_hi, vert_lo, vert_hi, vertical_ok, joint4_left, base):
    bx, by, bz, yaw = base
    c = math.cos(yaw)
    s = math.sin(yaw)
    tcp_height = None
    tcp_position = None
    if (forward is not None and lateral is not None and bottom is not None
            and offset is not None):
        tcp_height = bottom + offset
        tcp_position = [bx + c * forward - s * lateral,
                        by + s * forward + c * lateral,
                        bz + tcp_height]
    contact = None
    if (forward is not None and lateral is not None and bottom is not None
            and obj_w is not None and obj_h is not None):
        contact = _swept_contact(grid, forward, lateral, bottom, obj_w, obj_h)
    reachable = None
    blocked_by = None
    if tcp_height is not None and obj_w is not None and obj_h is not None:
        radius = math.hypot(forward, lateral)
        if radius < 0.10 or radius > 0.65 or tcp_height < 0.02:
            reachable = False
            blocked_by = "target_unreachable"
        elif tcp_height > 0.35 + joint4_left:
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
            and bottom is not None and vertical_ok):
        margin = min(lateral - 0.5 * obj_w - lat_lo,
                     lat_hi - (lateral + 0.5 * obj_w),
                     bottom - vert_lo,
                     vert_hi - (bottom + obj_h))
        clearance = 0.0 if (margin < 0.0 or contact) else max(0.0, margin)
    return {"name": name,
            "forward_m": forward,
            "lateral_m": lateral,
            "object_bottom_height_m": bottom,
            "tcp_position_world": tcp_position,
            "reachable": reachable,
            "blocked_by": blocked_by,
            "clearance_m": clearance}


def run(inputs):
    data = inputs if isinstance(inputs, dict) else {}

    destination = _rows(data.get("destination_cloud"))
    if len(destination) < 20:
        return _reject("destination_cloud_insufficient")

    base = _base_of(data.get("base"))
    if base is None:
        return _reject("base_pose_invalid")

    grid = [p for p in _to_frame(destination, base) if p[0] >= 0.05]
    if len(grid) < 20:
        return _reject("destination_not_ahead_of_base")

    forward_values = sorted(p[0] for p in grid)
    count = len(forward_values)
    front = forward_values[min(count - 1, int(math.floor(0.05 * count)))]
    interior = [p for p in grid if p[0] > front + 0.05]

    if len(interior) < 8:
        lateral_reason = "interior_points_below_minimum"
        lateral_lo = None
        lateral_hi = None
    else:
        lateral_lo = min(p[1] for p in interior)
        lateral_hi = max(p[1] for p in interior)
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
        vertical_lo = min(p[2] for p in interior)
        vertical_hi = max(p[2] for p in interior)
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
        lowest = min(p[2] for p in interior)
        support = sum(1 for p in interior if p[2] <= lowest + 0.010)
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
        back = max(p[0] for p in interior)
        reach_cap = math.sqrt(max(0.0, 0.65 * 0.65 - lateral_center * lateral_center))
        max_depth = max(0.0, min(back - 0.020, reach_cap) - front)

    try:
        joint4 = float(data.get("joint4_position_m"))
    except Exception:
        joint4 = 0.0
    joint4_remaining = max(0.0, 0.46 - joint4)

    held = _rows(data.get("held_object_points"))
    obj_h = None
    obj_w = None
    held_reason = None
    if len(held) < 8:
        held_reason = "held_object_cloud_unavailable"
    else:
        held_local = _to_frame(held, base)
        heights = [p[2] for p in held_local]
        laterals = [p[1] for p in held_local]
        forwards = [p[0] for p in held_local]
        obj_h = max(heights) - min(heights)
        obj_w = max(max(laterals) - min(laterals),
                    max(forwards) - min(forwards))
        if obj_h < 0.005 or obj_w < 0.005:
            obj_h = None
            obj_w = None
            held_reason = "held_object_extent_below_resolution"

    offset = None
    raw_offset = data.get("tcp_to_object_bottom_m")
    if raw_offset is not None:
        try:
            value = float(raw_offset)
        except Exception:
            value = None
        if value is not None and math.isfinite(value):
            offset = value
    offset_reason = None if offset is not None else "offset_not_measured_while_held"

    if (lateral_reason is None and vertical_reason is None
            and obj_h is not None and obj_w is not None):
        if (lateral_hi - lateral_lo) - obj_w < 0.020:
            return _reject("held_object_cannot_pass_opening", "lateral",
                           "opening_lateral_span")
        if (vertical_hi - vertical_lo) - obj_h < 0.010:
            return _reject("held_object_cannot_pass_opening", "vertical",
                           "opening_vertical_span")
        if max_depth is not None and max_depth < 0.020:
            return _reject("held_object_cannot_pass_opening", None,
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

    vertical_ok = vertical_reason is None

    if advance is None:
        specs = [("pre_insert", front - 0.100, cross_bottom),
                 ("through_opening", None, cross_bottom),
                 ("inserted", None, cross_bottom),
                 ("release", None, rest_bottom)]
    else:
        specs = [("pre_insert", front - 0.100, cross_bottom),
                 ("through_opening", front + 0.5 * advance, cross_bottom),
                 ("inserted", front + advance, cross_bottom),
                 ("release", front + advance, rest_bottom)]

    waypoints = []
    for name, forward, bottom in specs:
        waypoints.append(_waypoint(name, lateral_center, forward, bottom, offset,
                                   grid, obj_w, obj_h, lateral_lo, lateral_hi,
                                   vertical_lo, vertical_hi, vertical_ok,
                                   joint4_remaining, base))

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
        return _reject("no_reachable_waypoint", None,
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
