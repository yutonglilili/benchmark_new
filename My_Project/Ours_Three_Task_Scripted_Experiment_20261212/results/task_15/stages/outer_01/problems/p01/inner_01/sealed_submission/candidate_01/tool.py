import math


def _reject(reason, axis=None, blocked_by=None):
    return {"status": "rejected", "reason": reason, "axis": axis,
            "blocked_by": blocked_by}


def _triples(points):
    """Finite (x, y, z) triples only; everything else is discarded."""
    out = []
    if points is None:
        return out
    try:
        items = list(points)
    except Exception:
        return out
    for item in items:
        if item is None:
            continue
        try:
            if len(item) != 3:
                continue
            px = float(item[0])
            py = float(item[1])
            pz = float(item[2])
        except Exception:
            continue
        if math.isfinite(px) and math.isfinite(py) and math.isfinite(pz):
            out.append((px, py, pz))
    return out


def _orientation(value):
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


def run(inputs):
    data = inputs if isinstance(inputs, dict) else {}

    destination = _triples(data.get("destination_cloud"))
    if len(destination) < 20:
        return _reject("destination_cloud_insufficient")

    try:
        base_x = float(data["base"]["x"])
        base_y = float(data["base"]["y"])
        base_z = float(data["base"]["z"])
        yaw = float(data["base"]["yaw_rad"])
    except Exception:
        return _reject("base_pose_invalid")
    if not (math.isfinite(base_x) and math.isfinite(base_y)
            and math.isfinite(base_z) and math.isfinite(yaw)):
        return _reject("base_pose_invalid")

    cos_yaw = math.cos(yaw)
    sin_yaw = math.sin(yaw)

    forward_points = []
    for px, py, pz in destination:
        dx = px - base_x
        dy = py - base_y
        forward = cos_yaw * dx + sin_yaw * dy
        if forward >= 0.05:
            lateral = -sin_yaw * dx + cos_yaw * dy
            forward_points.append((forward, lateral, pz - base_z))
    if len(forward_points) < 20:
        return _reject("destination_not_ahead_of_base")

    forward_sorted = sorted(p[0] for p in forward_points)
    total = len(forward_sorted)
    front_forward = forward_sorted[min(total - 1, int(math.floor(0.05 * total)))]
    interior = [p for p in forward_points if p[0] > front_forward + 0.05]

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
    lateral_center = (None if lateral_reason is not None
                      else 0.5 * (lateral_lo + lateral_hi))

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
        support = 0
        for p in interior:
            if p[2] <= lowest + 0.010:
                support += 1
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
        max_depth = max(0.0, min(back - 0.020, reach_cap) - front_forward)

    try:
        joint4 = float(data.get("joint4_position_m"))
    except Exception:
        joint4 = 0.0
    joint4_remaining = max(0.0, 0.46 - joint4)

    held = _triples(data.get("held_object_points"))
    held_height = None
    held_width = None
    held_reason = None
    if len(held) < 8:
        held_reason = "held_object_cloud_unavailable"
    else:
        heights = []
        laterals = []
        forwards = []
        for px, py, pz in held:
            dx = px - base_x
            dy = py - base_y
            forwards.append(cos_yaw * dx + sin_yaw * dy)
            laterals.append(-sin_yaw * dx + cos_yaw * dy)
            heights.append(pz - base_z)
        held_height = max(heights) - min(heights)
        held_width = max(max(laterals) - min(laterals),
                         max(forwards) - min(forwards))
        if held_height < 0.005 or held_width < 0.005:
            held_height = None
            held_width = None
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
            and held_height is not None and held_width is not None):
        if (lateral_hi - lateral_lo) - held_width < 0.020:
            return _reject("held_object_cannot_pass_opening", "lateral",
                           "opening_lateral_span")
        if (vertical_hi - vertical_lo) - held_height < 0.010:
            return _reject("held_object_cannot_pass_opening", "vertical",
                           "opening_vertical_span")
        if max_depth is not None and max_depth < 0.020:
            return _reject("held_object_cannot_pass_opening", None,
                           "insertion_depth_below_minimum")

    rest_bottom = None if floor_height is None else floor_height + 0.004
    cross_bottom = None
    if vertical_reason is None and held_height is not None and held_width is not None:
        raw_cross = 0.5 * (vertical_lo + vertical_hi - held_height)
        low = vertical_lo + 0.004
        high = vertical_hi - held_height - 0.004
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
            tcp_position = [base_x + cos_yaw * forward - sin_yaw * lateral,
                            base_y + sin_yaw * forward + cos_yaw * lateral,
                            base_z + tcp_height]
        contact = None
        if (forward is not None and lateral is not None and bottom is not None
                and held_width is not None and held_height is not None):
            half = 0.5 * held_width
            contact = False
            for pf, pl, ph in forward_points:
                if (abs(pf - forward) < half and abs(pl - lateral) < half
                        and bottom < ph < bottom + held_height):
                    contact = True
                    break
        reachable = None
        blocked_by = None
        if (tcp_height is not None and held_width is not None
                and held_height is not None):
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
        if (lateral is not None and held_width is not None
                and held_height is not None and bottom is not None
                and vertical_reason is None):
            margin = min(lateral - 0.5 * held_width - lateral_lo,
                         lateral_hi - (lateral + 0.5 * held_width),
                         bottom - vertical_lo,
                         vertical_hi - (bottom + held_height))
            clearance = 0.0 if (margin < 0.0 or contact) else max(0.0, margin)
        return {"name": name,
                "forward_m": forward,
                "lateral_m": lateral,
                "object_bottom_height_m": bottom,
                "tcp_position_world": tcp_position,
                "reachable": reachable,
                "blocked_by": blocked_by,
                "clearance_m": clearance}

    waypoints = [waypoint("pre_insert", front_forward - 0.100, cross_bottom)]
    if advance is None:
        waypoints.append(waypoint("through_opening", None, cross_bottom))
        waypoints.append(waypoint("inserted", None, cross_bottom))
        waypoints.append(waypoint("release", None, rest_bottom))
    else:
        waypoints.append(waypoint("through_opening",
                                  front_forward + 0.5 * advance, cross_bottom))
        waypoints.append(waypoint("inserted",
                                  front_forward + advance, cross_bottom))
        waypoints.append(waypoint("release",
                                  front_forward + advance, rest_bottom))

    echo = _orientation(data.get("approach_orientation_xyzw"))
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
        elif held_height is None or held_width is None:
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
        "destination": {"front_forward_m": front_forward,
                        "lateral_center_m": lateral_center},
        "opening": {"lateral_lo_m": lateral_lo,
                    "lateral_hi_m": lateral_hi,
                    "vertical_lo_m": vertical_lo,
                    "vertical_hi_m": vertical_hi},
        "interior_floor_height_m": floor_height,
        "max_insertion_depth_m": max_depth,
        "joint4_travel_remaining_m": joint4_remaining,
        "held_object": {"height_m": held_height, "max_width_m": held_width},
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
