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


def _finite_cloud(raw):
    cloud = []
    if raw is None:
        return cloud
    for item in raw:
        try:
            if len(item) != 3:
                continue
            x = float(item[0])
            y = float(item[1])
            z = float(item[2])
        except (TypeError, ValueError, IndexError):
            continue
        if math.isfinite(x) and math.isfinite(y) and math.isfinite(z):
            cloud.append((x, y, z))
    return cloud


def _nearest_rank(values, quantile):
    ordered = sorted(values)
    count = len(ordered)
    index = int(math.floor(quantile * count))
    index = max(0, min(count - 1, index))
    return ordered[index]


def _rejection(reason, axis=None, blocked_by=None):
    return {'status': 'rejected', 'reason': reason, 'axis': axis, 'blocked_by': blocked_by}


def plan(inputs):
    cloud = _finite_cloud(inputs.get('destination_cloud'))
    if len(cloud) < MIN_DEST_POINTS:
        return _rejection('destination_cloud_insufficient')
    base = inputs.get('base') or {}
    try:
        bx = float(base['x'])
        by = float(base['y'])
        bz = float(base['z'])
        yaw = float(base['yaw_rad'])
    except (KeyError, TypeError, ValueError):
        return _rejection('base_pose_invalid')
    if not (math.isfinite(bx) and math.isfinite(by) and math.isfinite(bz) and math.isfinite(yaw)):
        return _rejection('base_pose_invalid')
    cos_yaw = math.cos(yaw)
    sin_yaw = math.sin(yaw)

    def to_base(point):
        dx = point[0] - bx
        dy = point[1] - by
        return (cos_yaw * dx + sin_yaw * dy, -sin_yaw * dx + cos_yaw * dy, point[2] - bz)

    points = [to_base(p) for p in cloud]
    ahead = [p for p in points if p[0] >= MIN_FRONT_FORWARD_M]
    if len(ahead) < MIN_DEST_POINTS:
        return _rejection('destination_not_ahead_of_base')
    front = _nearest_rank([p[0] for p in ahead], 0.05)
    interior = [p for p in ahead if p[0] > front + FRONT_BAND_M]

    lat_reason = None
    lat_lo = None
    lat_hi = None
    if len(interior) < MIN_INTERIOR_POINTS:
        lat_reason = 'interior_points_below_minimum'
    else:
        lat_lo = min(p[1] for p in interior)
        lat_hi = max(p[1] for p in interior)
        if lat_hi - lat_lo < MIN_OPENING_LATERAL_SPAN_M:
            lat_lo = None
            lat_hi = None
            lat_reason = 'interior_lateral_span_below_resolution'
    lateral_center = None if lat_lo is None else 0.5 * (lat_lo + lat_hi)

    ver_reason = None
    ver_lo = None
    ver_hi = None
    if lat_lo is None:
        ver_reason = 'opening_lateral_interval_unresolved'
    else:
        ver_lo = min(p[2] for p in interior)
        ver_hi = max(p[2] for p in interior)
        if ver_hi - ver_lo < MIN_OPENING_VERTICAL_SPAN_M:
            ver_lo = None
            ver_hi = None
            ver_reason = 'interior_vertical_span_below_resolution'

    floor_reason = None
    floor = None
    if ver_lo is None:
        floor_reason = 'opening_vertical_interval_unresolved'
    else:
        hmin = min(p[2] for p in interior)
        support = 0
        for p in interior:
            if p[2] <= hmin + FLOOR_SUPPORT_RADIUS_M:
                support += 1
        if support >= MIN_FLOOR_SUPPORT_POINTS:
            floor = hmin
        else:
            floor_reason = 'interior_floor_surface_not_resolved'

    depth_reason = None
    depth = None
    if lat_lo is None:
        depth_reason = 'opening_lateral_interval_unresolved'
    else:
        back = max(p[0] for p in interior)
        reach_cap = math.sqrt(max(0.0, REACH_MAX_RADIUS_M * REACH_MAX_RADIUS_M
                                  - lateral_center * lateral_center))
        depth = max(0.0, min(back - BACK_MARGIN_M, reach_cap) - front)

    joint4 = inputs.get('joint4_position_m')
    travel = 0.0 if joint4 is None else max(0.0, JOINT4_TRAVEL_MAX_M - float(joint4))

    held = _finite_cloud(inputs.get('held_object_points'))
    height = None
    width = None
    held_reason = None
    if len(held) < MIN_HELD_POINTS:
        held_reason = 'held_object_cloud_unavailable'
    else:
        held_base = [to_base(p) for p in held]
        height = max(p[2] for p in held_base) - min(p[2] for p in held_base)
        width = max(max(p[1] for p in held_base) - min(p[1] for p in held_base),
                    max(p[0] for p in held_base) - min(p[0] for p in held_base))
        if height < MIN_HELD_EXTENT_M or width < MIN_HELD_EXTENT_M:
            height = None
            width = None
            held_reason = 'held_object_extent_below_resolution'

    offset = inputs.get('tcp_to_object_bottom_m')
    try:
        offset = None if offset is None else float(offset)
    except (TypeError, ValueError):
        offset = None
    if offset is not None and not math.isfinite(offset):
        offset = None
    offset_reason = None if offset is not None else 'offset_not_measured_while_held'

    if lat_lo is not None and ver_lo is not None and height is not None and width is not None:
        if (lat_hi - lat_lo) - width < LATERAL_CLEARANCE_REQUIRED_M:
            return _rejection('held_object_cannot_pass_opening', 'lateral', 'opening_lateral_span')
        if (ver_hi - ver_lo) - height < VERTICAL_CLEARANCE_REQUIRED_M:
            return _rejection('held_object_cannot_pass_opening', 'vertical', 'opening_vertical_span')
    if depth is not None and depth < MIN_INSERTION_DEPTH_M:
        return _rejection('held_object_cannot_pass_opening', None, 'insertion_depth_below_minimum')

    rest_bottom = None if floor is None else floor + REST_CLEARANCE_M
    cross_bottom = None
    if ver_lo is not None and height is not None:
        raw = 0.5 * (ver_lo + ver_hi - height)
        low = ver_lo + CROSS_CLEARANCE_M
        high = ver_hi - height - CROSS_CLEARANCE_M
        cross_bottom = min(max(raw, low), high)

    advance = None
    if depth is not None:
        advance = min(max(0.5 * depth, INSERT_ADVANCE_MIN_M), INSERT_ADVANCE_MAX_M,
                      depth - INSERT_ADVANCE_END_MARGIN_M)
    through_forward = None if advance is None else front + 0.5 * advance
    inserted_forward = None if advance is None else front + advance
    specs = [('pre_insert', front - PRE_INSERT_BACKOFF_M, cross_bottom),
             ('through_opening', through_forward, cross_bottom),
             ('inserted', inserted_forward, cross_bottom),
             ('release', inserted_forward, rest_bottom)]

    waypoints = []
    for name, forward, bottom in specs:
        lateral = lateral_center
        clearance = None
        hit = False
        if (width is not None and height is not None and bottom is not None
                and lateral is not None and lat_lo is not None and ver_lo is not None):
            margins = [lateral - 0.5 * width - lat_lo,
                       lat_hi - (lateral + 0.5 * width),
                       bottom - ver_lo,
                       ver_hi - (bottom + height)]
            if forward is not None:
                half = 0.5 * width
                for p in ahead:
                    if (abs(p[0] - forward) < half and abs(p[1] - lateral) < half
                            and bottom < p[2] and p[2] < bottom + height):
                        hit = True
                        break
            clearance = 0.0 if (min(margins) < 0.0 or hit) else max(0.0, min(margins))
        reachable = None
        blocked_by = None
        position = None
        if (offset is not None and bottom is not None and forward is not None
                and lateral is not None and width is not None and height is not None):
            tcp_height = bottom + offset
            position = [bx + cos_yaw * forward - sin_yaw * lateral,
                        by + sin_yaw * forward + cos_yaw * lateral,
                        bz + tcp_height]
            radius = math.hypot(forward, lateral)
            if (radius < REACH_MIN_RADIUS_M or radius > REACH_MAX_RADIUS_M
                    or tcp_height < TCP_MIN_HEIGHT_M):
                reachable = False
                blocked_by = 'target_unreachable'
            elif tcp_height > ARM_MAX_HEIGHT_M + travel:
                reachable = False
                blocked_by = 'joint4_headroom_insufficient'
            elif hit:
                reachable = False
                blocked_by = 'held_volume_collides'
            else:
                reachable = True
        waypoints.append({'name': name,
                          'forward_m': forward,
                          'lateral_m': lateral,
                          'object_bottom_height_m': bottom,
                          'tcp_position_world': position,
                          'reachable': reachable,
                          'blocked_by': blocked_by,
                          'clearance_m': clearance})

    if all(w['reachable'] is False for w in waypoints):
        return _rejection('no_reachable_waypoint', None, waypoints[3]['blocked_by'])

    orientation = inputs.get('approach_orientation_xyzw')
    if orientation is not None:
        try:
            orientation = [float(v) for v in orientation]
        except (TypeError, ValueError):
            orientation = None
        else:
            if len(orientation) != 4 or not all(math.isfinite(v) for v in orientation):
                orientation = None

    release_pose = None
    release_reason = None
    if waypoints[3]['reachable'] is True:
        release_pose = {'position_world': waypoints[3]['tcp_position_world'],
                        'orientation_xyzw': orientation,
                        'object_bottom_height_m': rest_bottom}
    elif lat_lo is None:
        release_reason = 'opening_lateral_interval_unresolved'
    elif ver_lo is None:
        release_reason = 'opening_vertical_interval_unresolved'
    elif floor is None:
        release_reason = 'interior_floor_height_m_unresolved'
    elif height is None or width is None:
        release_reason = 'held_object_dimensions_unavailable'
    elif offset is None:
        release_reason = 'tcp_to_object_bottom_m_unavailable'
    else:
        release_reason = 'release_waypoint_not_reachable'

    return {'status': 'planned',
            'destination': {'front_forward_m': front, 'lateral_center_m': lateral_center},
            'opening': {'lateral_lo_m': lat_lo, 'lateral_hi_m': lat_hi,
                        'vertical_lo_m': ver_lo, 'vertical_hi_m': ver_hi},
            'interior_floor_height_m': floor,
            'max_insertion_depth_m': depth,
            'joint4_travel_remaining_m': travel,
            'held_object': {'height_m': height, 'max_width_m': width},
            'approach_orientation_xyzw': orientation,
            'waypoints': waypoints,
            'release_pose': release_pose,
            'unavailable_reason': {'opening_lateral_interval': lat_reason,
                                   'opening_vertical_interval': ver_reason,
                                   'interior_floor_height_m': floor_reason,
                                   'max_insertion_depth_m': depth_reason,
                                   'held_object_dimensions': held_reason,
                                   'tcp_to_object_bottom_m': offset_reason,
                                   'release_pose': release_reason}}


def classify_case(case, api):
    return {'evaluation_status': 'quality',
            'reason': 'in-domain public geometry; the decision is checked against the independent planner'}


def expected_output(case, api):
    return plan(case.inputs)


# Host-generated deterministic comparison; scientific settings in critic.json.
from types import SimpleNamespace as _HostCase
from critic_math import compare_expected as _host_compare
from validation import validate_output as _host_validate_output
_HOST_OUTPUT_SCHEMA = {'normal': {'type': 'object', 'additionalProperties': False, 'required': ['status', 'destination', 'opening', 'interior_floor_height_m', 'max_insertion_depth_m', 'joint4_travel_remaining_m', 'held_object', 'approach_orientation_xyzw', 'waypoints', 'release_pose', 'unavailable_reason'], 'properties': {'status': {'const': 'planned'}, 'destination': {'type': 'object', 'additionalProperties': False, 'required': ['front_forward_m', 'lateral_center_m'], 'properties': {'front_forward_m': {'type': 'number'}, 'lateral_center_m': {'type': ['number', 'null']}}}, 'opening': {'type': 'object', 'additionalProperties': False, 'required': ['lateral_lo_m', 'lateral_hi_m', 'vertical_lo_m', 'vertical_hi_m'], 'properties': {'lateral_lo_m': {'type': ['number', 'null']}, 'lateral_hi_m': {'type': ['number', 'null']}, 'vertical_lo_m': {'type': ['number', 'null']}, 'vertical_hi_m': {'type': ['number', 'null']}}}, 'interior_floor_height_m': {'type': ['number', 'null']}, 'max_insertion_depth_m': {'type': ['number', 'null']}, 'joint4_travel_remaining_m': {'type': 'number'}, 'held_object': {'type': 'object', 'additionalProperties': False, 'required': ['height_m', 'max_width_m'], 'properties': {'height_m': {'type': ['number', 'null']}, 'max_width_m': {'type': ['number', 'null']}}}, 'approach_orientation_xyzw': {'type': ['array', 'null'], 'items': {'type': 'number'}, 'minItems': 4, 'maxItems': 4}, 'waypoints': {'type': 'array', 'minItems': 4, 'maxItems': 4, 'items': {'type': 'object', 'additionalProperties': False, 'required': ['name', 'forward_m', 'lateral_m', 'object_bottom_height_m', 'tcp_position_world', 'reachable', 'blocked_by', 'clearance_m'], 'properties': {'name': {'enum': ['pre_insert', 'through_opening', 'inserted', 'release']}, 'forward_m': {'type': ['number', 'null']}, 'lateral_m': {'type': ['number', 'null']}, 'object_bottom_height_m': {'type': ['number', 'null']}, 'tcp_position_world': {'type': ['array', 'null'], 'items': {'type': 'number'}, 'minItems': 3, 'maxItems': 3}, 'reachable': {'type': ['boolean', 'null']}, 'blocked_by': {'enum': [None, 'target_unreachable', 'joint4_headroom_insufficient', 'held_volume_collides']}, 'clearance_m': {'type': ['number', 'null']}}}}, 'release_pose': {'type': ['object', 'null'], 'additionalProperties': False, 'required': ['position_world', 'orientation_xyzw', 'object_bottom_height_m'], 'properties': {'position_world': {'type': 'array', 'items': {'type': 'number'}, 'minItems': 3, 'maxItems': 3}, 'orientation_xyzw': {'type': ['array', 'null'], 'items': {'type': 'number'}, 'minItems': 4, 'maxItems': 4}, 'object_bottom_height_m': {'type': 'number'}}}, 'unavailable_reason': {'type': 'object', 'additionalProperties': False, 'required': ['opening_lateral_interval', 'opening_vertical_interval', 'interior_floor_height_m', 'max_insertion_depth_m', 'held_object_dimensions', 'tcp_to_object_bottom_m', 'release_pose'], 'properties': {'opening_lateral_interval': {'type': ['string', 'null'], 'enum': [None, 'interior_points_below_minimum', 'interior_lateral_span_below_resolution']}, 'opening_vertical_interval': {'type': ['string', 'null'], 'enum': [None, 'opening_lateral_interval_unresolved', 'interior_vertical_span_below_resolution']}, 'interior_floor_height_m': {'type': ['string', 'null'], 'enum': [None, 'opening_vertical_interval_unresolved', 'interior_floor_surface_not_resolved']}, 'max_insertion_depth_m': {'type': ['string', 'null'], 'enum': [None, 'opening_lateral_interval_unresolved']}, 'held_object_dimensions': {'type': ['string', 'null'], 'enum': [None, 'held_object_cloud_unavailable', 'held_object_extent_below_resolution']}, 'tcp_to_object_bottom_m': {'type': ['string', 'null'], 'enum': [None, 'offset_not_measured_while_held']}, 'release_pose': {'type': ['string', 'null'], 'enum': [None, 'opening_lateral_interval_unresolved', 'opening_vertical_interval_unresolved', 'interior_floor_height_m_unresolved', 'held_object_dimensions_unavailable', 'tcp_to_object_bottom_m_unavailable', 'release_waypoint_not_reachable']}}}}}, 'rejection': {'type': 'object', 'additionalProperties': False, 'required': ['status', 'reason', 'axis', 'blocked_by'], 'properties': {'status': {'const': 'rejected'}, 'reason': {'enum': ['destination_cloud_insufficient', 'base_pose_invalid', 'destination_not_ahead_of_base', 'held_object_cannot_pass_opening', 'no_reachable_waypoint']}, 'axis': {'enum': ['lateral', 'vertical', None]}, 'blocked_by': {'type': ['string', 'null'], 'enum': [None, 'opening_lateral_span', 'opening_vertical_span', 'insertion_depth_below_minimum', 'target_unreachable', 'joint4_headroom_insufficient', 'held_volume_collides']}}}}

def _host_measure(output, case, api):
    expected = expected_output(case, api)
    _host_validate_output(expected, _HOST_OUTPUT_SCHEMA)
    return _host_compare(output, expected, api.parameters['host_comparison'])

def evaluate(output, case, api):
    return _host_measure(output, case, api)

def check_effect(event, api):
    if not event.checkpoint.reached:
        return {'status':'unknown','measurements':{},'reason':'output checkpoint unavailable'}
    if len(event.subjects) != 1:
        raise ValueError('expected-output recipe requires one subject')
    subject = event.subjects[0]
    case = _HostCase(inputs=subject.inputs, context=event.public_context)
    measured = _host_measure(subject.output, case, api)
    return {'status':'pass' if measured['score'] >= api.parameters['host_comparison']['effect_min_quality'] else 'fail',
            'measurements':measured['measurements'],'reason':'all independent expected output fields'}
