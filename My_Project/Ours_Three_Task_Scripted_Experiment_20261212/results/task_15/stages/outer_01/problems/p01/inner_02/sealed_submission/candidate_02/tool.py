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


def _number(value):
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(out):
        return None
    return out


def _rows(raw):
    rows = []
    if not isinstance(raw, (list, tuple)):
        return rows
    for item in raw:
        if not isinstance(item, (list, tuple)) or len(item) < 3:
            continue
        x = _number(item[0])
        y = _number(item[1])
        z = _number(item[2])
        if x is None or y is None or z is None:
            continue
        rows.append((x, y, z))
    return rows


def _to_base(rows, bx, by, bz, yaw):
    cos_yaw = math.cos(yaw)
    sin_yaw = math.sin(yaw)
    converted = []
    for x, y, z in rows:
        dx = x - bx
        dy = y - by
        converted.append((cos_yaw * dx + sin_yaw * dy,
                          -sin_yaw * dx + cos_yaw * dy,
                          z - bz))
    return converted


def _rejected(reason, axis=None, blocked_by=None):
    return {'status': 'rejected', 'reason': reason,
            'axis': axis, 'blocked_by': blocked_by}


def _echo(raw):
    if not isinstance(raw, (list, tuple)) or len(raw) != 4:
        return None
    values = []
    for item in raw:
        value = _number(item)
        if value is None:
            return None
        values.append(value)
    return values


def _opening(ahead):
    info = {'front': None, 'interior': [], 'center': None,
            'lateral_reason': None, 'lateral_lo': None, 'lateral_hi': None,
            'vertical_reason': None, 'vertical_lo': None, 'vertical_hi': None,
            'floor': None, 'floor_reason': None,
            'depth': None, 'depth_reason': None}
    forwards = sorted(row[0] for row in ahead)
    info['front'] = forwards[min(len(forwards) - 1,
                                 int(math.floor(0.05 * len(forwards))))]
    interior = [row for row in ahead if row[0] > info['front'] + FRONT_BAND_M]
    info['interior'] = interior
    if len(interior) < MIN_INTERIOR_POINTS:
        info['lateral_reason'] = 'interior_points_below_minimum'
    else:
        lo = min(row[1] for row in interior)
        hi = max(row[1] for row in interior)
        if hi - lo < MIN_OPENING_LATERAL_SPAN_M:
            info['lateral_reason'] = 'interior_lateral_span_below_resolution'
        else:
            info['lateral_lo'] = lo
            info['lateral_hi'] = hi
            info['center'] = 0.5 * (lo + hi)
    if info['lateral_reason'] is not None:
        info['depth_reason'] = 'opening_lateral_interval_unresolved'
    else:
        back = max(row[0] for row in interior)
        cap = math.sqrt(max(0.0, REACH_MAX_RADIUS_M ** 2 - info['center'] ** 2))
        info['depth'] = max(0.0, min(back - BACK_MARGIN_M, cap) - info['front'])
    if info['lateral_reason'] is not None:
        info['vertical_reason'] = 'opening_lateral_interval_unresolved'
    else:
        lo = min(row[2] for row in interior)
        hi = max(row[2] for row in interior)
        if hi - lo < MIN_OPENING_VERTICAL_SPAN_M:
            info['vertical_reason'] = 'interior_vertical_span_below_resolution'
        else:
            info['vertical_lo'] = lo
            info['vertical_hi'] = hi
    if info['vertical_reason'] is not None:
        info['floor_reason'] = 'opening_vertical_interval_unresolved'
    else:
        lowest = min(row[2] for row in interior)
        support = 0
        for row in interior:
            if row[2] <= lowest + FLOOR_SUPPORT_RADIUS_M:
                support += 1
        if support >= MIN_FLOOR_SUPPORT_POINTS:
            info['floor'] = lowest
        else:
            info['floor_reason'] = 'interior_floor_surface_not_resolved'
    return info


def _held_extent(held_base):
    if len(held_base) < MIN_HELD_POINTS:
        return None, None, 'held_object_cloud_unavailable'
    heights = [row[2] for row in held_base]
    laterals = [row[1] for row in held_base]
    forwards = [row[0] for row in held_base]
    height = max(heights) - min(heights)
    width = max(max(laterals) - min(laterals), max(forwards) - min(forwards))
    if height < MIN_HELD_EXTENT_M or width < MIN_HELD_EXTENT_M:
        return None, None, 'held_object_extent_below_resolution'
    return height, width, None


def _make_waypoints(info, cross_bottom, rest_bottom, offset,
                    bx, by, bz, cos_yaw, sin_yaw):
    advance = None
    if info['depth'] is not None:
        advance = min(max(0.5 * info['depth'], INSERT_ADVANCE_MIN_M),
                      INSERT_ADVANCE_MAX_M,
                      info['depth'] - INSERT_ADVANCE_END_MARGIN_M)
    deep = None
    half = None
    if advance is not None:
        deep = info['front'] + advance
        half = info['front'] + 0.5 * advance
    specs = [('pre_insert', info['front'] - PRE_INSERT_BACKOFF_M, cross_bottom),
             ('through_opening', half, cross_bottom),
             ('inserted', deep, cross_bottom),
             ('release', deep, rest_bottom)]
    waypoints = []
    for name, forward, bottom in specs:
        tcp = None
        if (forward is not None and info['center'] is not None
                and bottom is not None and offset is not None):
            tcp = [bx + cos_yaw * forward - sin_yaw * info['center'],
                   by + sin_yaw * forward + cos_yaw * info['center'],
                   bz + bottom + offset]
        waypoints.append({'name': name,
                          'forward_m': forward,
                          'lateral_m': info['center'],
                          'object_bottom_height_m': bottom,
                          'tcp_position_world': tcp,
                          'reachable': None,
                          'blocked_by': None,
                          'clearance_m': None})
    return waypoints


def _judge(waypoint, ahead, info, height, width, offset, joint4_remaining):
    forward = waypoint['forward_m']
    lateral = waypoint['lateral_m']
    bottom = waypoint['object_bottom_height_m']
    contact = False
    if (forward is not None and lateral is not None and bottom is not None
            and info['lateral_lo'] is not None and info['vertical_lo'] is not None
            and height is not None and width is not None):
        half = 0.5 * width
        for pf, pl, ph in ahead:
            if (abs(pf - forward) < half and abs(pl - lateral) < half
                    and bottom < ph < bottom + height):
                contact = True
                break
        margins = [lateral - half - info['lateral_lo'],
                   info['lateral_hi'] - (lateral + half),
                   bottom - info['vertical_lo'],
                   info['vertical_hi'] - (bottom + height)]
        smallest = min(margins)
        waypoint['clearance_m'] = 0.0 if (smallest < 0.0 or contact) else max(0.0, smallest)
    if forward is None or lateral is None or bottom is None or offset is None:
        return
    if height is None or width is None:
        return
    tcp_height = bottom + offset
    radius = math.hypot(forward, lateral)
    if (radius < REACH_MIN_RADIUS_M or radius > REACH_MAX_RADIUS_M
            or tcp_height < TCP_MIN_HEIGHT_M):
        waypoint['reachable'] = False
        waypoint['blocked_by'] = 'target_unreachable'
    elif tcp_height > ARM_MAX_HEIGHT_M + joint4_remaining:
        waypoint['reachable'] = False
        waypoint['blocked_by'] = 'joint4_headroom_insufficient'
    elif contact:
        waypoint['reachable'] = False
        waypoint['blocked_by'] = 'held_volume_collides'
    else:
        waypoint['reachable'] = True
        waypoint['blocked_by'] = None


def run(inputs):
    data = inputs if isinstance(inputs, dict) else {}
    cloud = _rows(data.get('destination_cloud'))
    if len(cloud) < MIN_DEST_POINTS:
        return _rejected('destination_cloud_insufficient')
    base = data.get('base')
    base = base if isinstance(base, dict) else {}
    bx = _number(base.get('x'))
    by = _number(base.get('y'))
    bz = _number(base.get('z'))
    yaw = _number(base.get('yaw_rad'))
    if bx is None or by is None or bz is None or yaw is None:
        return _rejected('base_pose_invalid')
    cos_yaw = math.cos(yaw)
    sin_yaw = math.sin(yaw)
    cloud_base = _to_base(cloud, bx, by, bz, yaw)
    ahead = [row for row in cloud_base if row[0] >= MIN_FRONT_FORWARD_M]
    if len(ahead) < MIN_DEST_POINTS:
        return _rejected('destination_not_ahead_of_base')
    info = _opening(ahead)
    held_base = _to_base(_rows(data.get('held_object_points')), bx, by, bz, yaw)
    height, width, dims_reason = _held_extent(held_base)
    offset = _number(data.get('tcp_to_object_bottom_m'))
    offset_reason = None
    if offset is None:
        offset_reason = 'offset_not_measured_while_held'
    joint4 = _number(data.get('joint4_position_m'))
    if joint4 is None:
        joint4 = 0.0
    joint4_remaining = max(0.0, JOINT4_TRAVEL_MAX_M - joint4)

    if (info['lateral_reason'] is None and info['vertical_reason'] is None
            and height is not None and width is not None):
        if (info['lateral_hi'] - info['lateral_lo']) - width < LATERAL_CLEARANCE_REQUIRED_M:
            return _rejected('held_object_cannot_pass_opening', 'lateral', 'opening_lateral_span')
        if (info['vertical_hi'] - info['vertical_lo']) - height < VERTICAL_CLEARANCE_REQUIRED_M:
            return _rejected('held_object_cannot_pass_opening', 'vertical', 'opening_vertical_span')
    if info['depth'] is not None and info['depth'] < MIN_INSERTION_DEPTH_M:
        return _rejected('held_object_cannot_pass_opening', None, 'insertion_depth_below_minimum')

    rest_bottom = None
    if info['floor'] is not None:
        rest_bottom = info['floor'] + REST_CLEARANCE_M
    cross_bottom = None
    if info['vertical_reason'] is None and height is not None and width is not None:
        wanted = 0.5 * (info['vertical_lo'] + info['vertical_hi'] - height)
        low = info['vertical_lo'] + CROSS_CLEARANCE_M
        high = info['vertical_hi'] - height - CROSS_CLEARANCE_M
        cross_bottom = min(max(wanted, low), high)

    waypoints = _make_waypoints(info, cross_bottom, rest_bottom, offset,
                                bx, by, bz, cos_yaw, sin_yaw)
    for waypoint in waypoints:
        _judge(waypoint, ahead, info, height, width, offset, joint4_remaining)

    orientation = _echo(data.get('approach_orientation_xyzw'))
    release_waypoint = waypoints[3]
    release_pose = None
    if release_waypoint['reachable'] is True:
        release_pose = {'position_world': release_waypoint['tcp_position_world'],
                        'orientation_xyzw': orientation,
                        'object_bottom_height_m': rest_bottom}
        release_reason = None
    else:
        if info['lateral_reason'] is not None:
            release_reason = 'opening_lateral_interval_unresolved'
        elif info['vertical_reason'] is not None:
            release_reason = 'opening_vertical_interval_unresolved'
        elif info['floor_reason'] is not None:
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
        return _rejected('no_reachable_waypoint', None, release_waypoint['blocked_by'])

    reasons = {'opening_lateral_interval': info['lateral_reason'],
               'opening_vertical_interval': info['vertical_reason'],
               'interior_floor_height_m': info['floor_reason'],
               'max_insertion_depth_m': info['depth_reason'],
               'held_object_dimensions': dims_reason,
               'tcp_to_object_bottom_m': offset_reason,
               'release_pose': release_reason}
    return {'status': 'planned',
            'destination': {'front_forward_m': info['front'],
                            'lateral_center_m': info['center']},
            'opening': {'lateral_lo_m': info['lateral_lo'],
                        'lateral_hi_m': info['lateral_hi'],
                        'vertical_lo_m': info['vertical_lo'],
                        'vertical_hi_m': info['vertical_hi']},
            'interior_floor_height_m': info['floor'],
            'max_insertion_depth_m': info['depth'],
            'joint4_travel_remaining_m': joint4_remaining,
            'held_object': {'height_m': height, 'max_width_m': width},
            'approach_orientation_xyzw': orientation,
            'waypoints': waypoints,
            'release_pose': release_pose,
            'unavailable_reason': reasons}
