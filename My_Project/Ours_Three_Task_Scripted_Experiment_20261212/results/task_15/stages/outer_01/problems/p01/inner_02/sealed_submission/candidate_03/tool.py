import math

MIN_DEST_POINTS = 20
MIN_FRONT_FORWARD_M = 0.05
FRONT_BAND_M = 0.05
MIN_INTERIOR_POINTS = 8
MIN_OPENING_LATERAL_SPAN_M = 0.020
MIN_OPENING_VERTICAL_SPAN_M = 0.030
FLOOR_SUPPORT_RADIUS_M = 0.010
MIN_FLOOR_SUPPORT_POINTS = 4
LATERAL_CLEARANCE_REQUIRED_M = 0.020
VERTICAL_CLEARANCE_REQUIRED_M = 0.010
BACK_MARGIN_M = 0.020
MIN_INSERTION_DEPTH_M = 0.020
REST_CLEARANCE_M = 0.004
CROSS_CLEARANCE_M = 0.004
PRE_INSERT_BACKOFF_M = 0.100
INSERT_ADVANCE_MIN_M = 0.010
INSERT_ADVANCE_MAX_M = 0.090
INSERT_ADVANCE_END_MARGIN_M = 0.005
JOINT4_TRAVEL_MAX_M = 0.46
REACH_MIN_RADIUS_M = 0.10
REACH_MAX_RADIUS_M = 0.65
TCP_MIN_HEIGHT_M = 0.02
ARM_MAX_HEIGHT_M = 0.35
MIN_HELD_EXTENT_M = 0.005
MIN_HELD_POINTS = 8


def _num(value):
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(out):
        return None
    return out


def _finite_triples(raw):
    out = []
    if not isinstance(raw, (list, tuple)):
        return out
    for row in raw:
        if not isinstance(row, (list, tuple)) or len(row) < 3:
            continue
        x = _num(row[0])
        y = _num(row[1])
        z = _num(row[2])
        if x is None or y is None or z is None:
            continue
        out.append((x, y, z))
    return out


def _reject(reason, axis=None, blocked_by=None):
    return {'status': 'rejected', 'reason': reason,
            'axis': axis, 'blocked_by': blocked_by}


def _echo_orientation(raw):
    if not isinstance(raw, (list, tuple)) or len(raw) != 4:
        return None
    vals = []
    for item in raw:
        val = _num(item)
        if val is None:
            return None
        vals.append(val)
    return vals


def run(inputs):
    data = inputs if isinstance(inputs, dict) else {}
    cloud = _finite_triples(data.get('destination_cloud'))
    if len(cloud) < MIN_DEST_POINTS:
        return _reject('destination_cloud_insufficient')
    base = data.get('base')
    base = base if isinstance(base, dict) else {}
    bx = _num(base.get('x'))
    by = _num(base.get('y'))
    bz = _num(base.get('z'))
    yaw = _num(base.get('yaw_rad'))
    if bx is None or by is None or bz is None or yaw is None:
        return _reject('base_pose_invalid')
    cos_yaw = math.cos(yaw)
    sin_yaw = math.sin(yaw)
    fwd = []
    for px, py, pz in cloud:
        dx = px - bx
        dy = py - by
        f = cos_yaw * dx + sin_yaw * dy
        if f < MIN_FRONT_FORWARD_M:
            continue
        lat = -sin_yaw * dx + cos_yaw * dy
        fwd.append((f, lat, pz - bz))
    if len(fwd) < MIN_DEST_POINTS:
        return _reject('destination_not_ahead_of_base')
    f_values = sorted(point[0] for point in fwd)
    rank = min(len(f_values) - 1, int(math.floor(0.05 * len(f_values))))
    front_forward = f_values[rank]
    interior = [point for point in fwd if point[0] > front_forward + FRONT_BAND_M]

    lateral_reason = None
    lateral_lo = None
    lateral_hi = None
    if len(interior) < MIN_INTERIOR_POINTS:
        lateral_reason = 'interior_points_below_minimum'
    else:
        lateral_lo = min(point[1] for point in interior)
        lateral_hi = max(point[1] for point in interior)
        if lateral_hi - lateral_lo < MIN_OPENING_LATERAL_SPAN_M:
            lateral_reason = 'interior_lateral_span_below_resolution'
            lateral_lo = None
            lateral_hi = None
    lateral_center = None
    if lateral_reason is None:
        lateral_center = 0.5 * (lateral_lo + lateral_hi)

    vertical_reason = None
    vertical_lo = None
    vertical_hi = None
    if lateral_reason is not None:
        vertical_reason = 'opening_lateral_interval_unresolved'
    else:
        vertical_lo = min(point[2] for point in interior)
        vertical_hi = max(point[2] for point in interior)
        if vertical_hi - vertical_lo < MIN_OPENING_VERTICAL_SPAN_M:
            vertical_reason = 'interior_vertical_span_below_resolution'
            vertical_lo = None
            vertical_hi = None

    floor_height = None
    floor_reason = None
    if vertical_reason is not None:
        floor_reason = 'opening_vertical_interval_unresolved'
    else:
        lowest = min(point[2] for point in interior)
        support = 0
        for point in interior:
            if point[2] <= lowest + FLOOR_SUPPORT_RADIUS_M:
                support += 1
        if support >= MIN_FLOOR_SUPPORT_POINTS:
            floor_height = lowest
        else:
            floor_reason = 'interior_floor_surface_not_resolved'

    max_depth = None
    depth_reason = None
    if lateral_reason is not None:
        depth_reason = 'opening_lateral_interval_unresolved'
    else:
        back = max(point[0] for point in interior)
        cap_sq = REACH_MAX_RADIUS_M * REACH_MAX_RADIUS_M - lateral_center * lateral_center
        cap = math.sqrt(max(0.0, cap_sq))
        max_depth = max(0.0, min(back - BACK_MARGIN_M, cap) - front_forward)

    joint4 = _num(data.get('joint4_position_m'))
    if joint4 is None:
        joint4 = 0.0
    joint4_remaining = max(0.0, JOINT4_TRAVEL_MAX_M - joint4)

    held_raw = data.get('held_object_points')
    held = []
    if held_raw is not None:
        held = _finite_triples(held_raw)
    height = None
    width = None
    dims_reason = None
    if len(held) < MIN_HELD_POINTS:
        dims_reason = 'held_object_cloud_unavailable'
    else:
        heights = []
        laterals = []
        forwards = []
        for px, py, pz in held:
            dx = px - bx
            dy = py - by
            forwards.append(cos_yaw * dx + sin_yaw * dy)
            laterals.append(-sin_yaw * dx + cos_yaw * dy)
            heights.append(pz - bz)
        held_height = max(heights) - min(heights)
        held_width = max(max(laterals) - min(laterals), max(forwards) - min(forwards))
        if held_height < MIN_HELD_EXTENT_M or held_width < MIN_HELD_EXTENT_M:
            dims_reason = 'held_object_extent_below_resolution'
        else:
            height = held_height
            width = held_width

    offset = _num(data.get('tcp_to_object_bottom_m'))
    offset_reason = None
    if offset is None:
        offset_reason = 'offset_not_measured_while_held'

    if (lateral_reason is None and vertical_reason is None
            and height is not None and width is not None):
        if (lateral_hi - lateral_lo) - width < LATERAL_CLEARANCE_REQUIRED_M:
            return _reject('held_object_cannot_pass_opening', 'lateral', 'opening_lateral_span')
        if (vertical_hi - vertical_lo) - height < VERTICAL_CLEARANCE_REQUIRED_M:
            return _reject('held_object_cannot_pass_opening', 'vertical', 'opening_vertical_span')
        if max_depth is not None and max_depth < MIN_INSERTION_DEPTH_M:
            return _reject('held_object_cannot_pass_opening', None, 'insertion_depth_below_minimum')

    rest_bottom = None
    if floor_height is not None:
        rest_bottom = floor_height + REST_CLEARANCE_M
    cross_bottom = None
    if vertical_reason is None and height is not None and width is not None:
        wanted = 0.5 * (vertical_lo + vertical_hi - height)
        low = vertical_lo + CROSS_CLEARANCE_M
        high = vertical_hi - height - CROSS_CLEARANCE_M
        cross_bottom = min(max(wanted, low), high)

    advance = None
    if max_depth is not None:
        advance = min(max(0.5 * max_depth, INSERT_ADVANCE_MIN_M),
                      INSERT_ADVANCE_MAX_M,
                      max_depth - INSERT_ADVANCE_END_MARGIN_M)

    def make_waypoint(name, forward, object_bottom):
        tcp = None
        if (forward is not None and lateral_center is not None
                and object_bottom is not None and offset is not None):
            tcp_height = object_bottom + offset
            tcp = [bx + cos_yaw * forward - sin_yaw * lateral_center,
                   by + sin_yaw * forward + cos_yaw * lateral_center,
                   bz + tcp_height]
        return {'name': name,
                'forward_m': forward,
                'lateral_m': lateral_center,
                'object_bottom_height_m': object_bottom,
                'tcp_position_world': tcp,
                'reachable': None,
                'blocked_by': None,
                'clearance_m': None}

    deep_forward = None
    half_forward = None
    if advance is not None:
        deep_forward = front_forward + advance
        half_forward = front_forward + 0.5 * advance
    waypoints = [make_waypoint('pre_insert', front_forward - PRE_INSERT_BACKOFF_M, cross_bottom),
                 make_waypoint('through_opening', half_forward, cross_bottom),
                 make_waypoint('inserted', deep_forward, cross_bottom),
                 make_waypoint('release', deep_forward, rest_bottom)]

    for waypoint in waypoints:
        forward = waypoint['forward_m']
        lateral = waypoint['lateral_m']
        bottom = waypoint['object_bottom_height_m']
        contact = False
        if (forward is not None and lateral is not None and bottom is not None
                and lateral_lo is not None and vertical_lo is not None
                and height is not None and width is not None):
            half_width = 0.5 * width
            for pf, pl, ph in fwd:
                if (abs(pf - forward) < half_width and abs(pl - lateral) < half_width
                        and bottom < ph < bottom + height):
                    contact = True
                    break
            margins = [lateral - half_width - lateral_lo,
                       lateral_hi - (lateral + half_width),
                       bottom - vertical_lo,
                       vertical_hi - (bottom + height)]
            smallest = min(margins)
            if smallest < 0.0 or contact:
                waypoint['clearance_m'] = 0.0
            else:
                waypoint['clearance_m'] = max(0.0, smallest)
        if forward is None or lateral is None:
            continue
        radius = math.hypot(forward, lateral)
        if radius < REACH_MIN_RADIUS_M or radius > REACH_MAX_RADIUS_M:
            waypoint['reachable'] = False
            waypoint['blocked_by'] = 'target_unreachable'
            continue
        if bottom is None or offset is None:
            continue
        tcp_height = bottom + offset
        if tcp_height < TCP_MIN_HEIGHT_M:
            waypoint['reachable'] = False
            waypoint['blocked_by'] = 'target_unreachable'
            continue
        if tcp_height > ARM_MAX_HEIGHT_M + joint4_remaining:
            waypoint['reachable'] = False
            waypoint['blocked_by'] = 'joint4_headroom_insufficient'
            continue
        if height is None or width is None:
            continue
        if contact:
            waypoint['reachable'] = False
            waypoint['blocked_by'] = 'held_volume_collides'
        else:
            waypoint['reachable'] = True
            waypoint['blocked_by'] = None

    orientation = _echo_orientation(data.get('approach_orientation_xyzw'))
    release_waypoint = waypoints[3]
    release_pose = None
    if release_waypoint['reachable'] is True:
        release_pose = {'position_world': release_waypoint['tcp_position_world'],
                        'orientation_xyzw': orientation,
                        'object_bottom_height_m': rest_bottom}
        release_reason = None
    else:
        if lateral_reason is not None:
            release_reason = 'opening_lateral_interval_unresolved'
        elif vertical_reason is not None:
            release_reason = 'opening_vertical_interval_unresolved'
        elif floor_reason is not None:
            release_reason = 'interior_floor_height_m_unresolved'
        elif dims_reason is not None:
            release_reason = 'held_object_dimensions_unavailable'
        elif offset_reason is not None:
            release_reason = 'tcp_to_object_bottom_m_unavailable'
        else:
            release_reason = 'release_waypoint_not_reachable'

    all_blocked = True
    for waypoint in waypoints:
        if waypoint['reachable'] is not False:
            all_blocked = False
            break
    if all_blocked:
        return _reject('no_reachable_waypoint', None, release_waypoint['blocked_by'])

    reasons = {'opening_lateral_interval': lateral_reason,
               'opening_vertical_interval': vertical_reason,
               'interior_floor_height_m': floor_reason,
               'max_insertion_depth_m': depth_reason,
               'held_object_dimensions': dims_reason,
               'tcp_to_object_bottom_m': offset_reason,
               'release_pose': release_reason}
    return {'status': 'planned',
            'destination': {'front_forward_m': front_forward,
                            'lateral_center_m': lateral_center},
            'opening': {'lateral_lo_m': lateral_lo,
                        'lateral_hi_m': lateral_hi,
                        'vertical_lo_m': vertical_lo,
                        'vertical_hi_m': vertical_hi},
            'interior_floor_height_m': floor_height,
            'max_insertion_depth_m': max_depth,
            'joint4_travel_remaining_m': joint4_remaining,
            'held_object': {'height_m': height, 'max_width_m': width},
            'approach_orientation_xyzw': orientation,
            'waypoints': waypoints,
            'release_pose': release_pose,
            'unavailable_reason': reasons}
