import math

import numpy as np


def classify_case(case, api):
    return {'evaluation_status': 'quality',
            'reason': 'in-domain planning case: the public base pose, TCP pose and optional segmented furniture cloud determine the whole published placement estimate'}


def _wrap(angle):
    return (float(angle) + math.pi) % (2.0 * math.pi) - math.pi


def _approach_axis(quaternion_wxyz):
    w, x, y, z = (float(value) for value in np.asarray(quaternion_wxyz, dtype=float).reshape(4))
    norm = math.hypot(math.hypot(w, x), math.hypot(y, z))
    if not math.isfinite(norm) or norm <= 0.0:
        raise ValueError('degenerate TCP quaternion')
    w, x, y, z = w / norm, x / norm, y / norm, z / norm
    return (1.0 - 2.0 * (y * y + z * z),
            2.0 * (x * y + z * w),
            2.0 * (x * z - y * w))


def expected_output(case, api):
    inputs = case.inputs
    p = api.parameters
    base = inputs['base']
    target = inputs['tcp_target']
    x = float(base['x_m'])
    y = float(base['y_m'])
    z = float(base['z_m'])
    yaw = float(base['yaw_rad'])
    position = np.asarray(target['position_m'], dtype=float).reshape(3)
    axis = _approach_axis(target['quaternion_wxyz'])
    arm = int(inputs['arm'])
    raw_points = np.asarray(inputs.get('furniture_points_m', []), dtype=float)
    if raw_points.ndim != 2 or raw_points.shape[0] == 0:
        raw_points = None

    footprint = float(p['footprint_radius_m'])
    reach_max = float(p['reach_max_m'])
    reach_min = float(p['reach_min_m'])
    height_offset = float(p['tcp_z_at_joint4_zero_m'])
    joint4_min = float(p['joint4_min_m'])
    joint4_max = float(p['joint4_max_m'])
    required_clearance = float(p['required_clearance_m'])
    position_ok = float(p['position_ok_m'])
    orientation_ok = float(p['orientation_ok_rad'])
    axis_min = float(p['horizontal_axis_min'])
    position_sigma = float(p['seat_position_residual_sigma_m'])
    orientation_sigma = float(p['seat_orientation_residual_sigma_rad'])
    clearance_sigma = float(p['clearance_sigma_m'])

    horizontal = math.hypot(axis[0], axis[1])
    axis_bearing = math.atan2(axis[1], axis[0])
    raw_joint4 = float(position[2]) - z - height_offset
    joint4_in_range = bool(joint4_min <= raw_joint4 <= joint4_max)
    joint4 = min(max(raw_joint4, joint4_min), joint4_max)

    candidates = []
    for forward_value in p['forward_offsets_m']:
        forward = float(forward_value)
        for lateral_value in p['lateral_offsets_m']:
            lateral = float(lateral_value)
            bx = x + forward * math.cos(yaw) - lateral * math.sin(yaw)
            by = y + forward * math.sin(yaw) + lateral * math.cos(yaw)
            if raw_points is None:
                clearance = None
                clearance_ok = None
                clearance_reason = 'furniture_surface_unavailable'
            else:
                nearest = float(np.min(np.hypot(raw_points[:, 0] - bx, raw_points[:, 1] - by)))
                clearance = nearest - footprint
                clearance_ok = bool(clearance >= required_clearance)
                clearance_reason = None
            for yaw_value in p['yaw_offsets_rad']:
                dyaw = float(yaw_value)
                psi = _wrap(yaw + dyaw)
                radius = math.hypot(float(position[0]) - bx, float(position[1]) - by)
                position_residual = max(0.0, radius - reach_max) + max(0.0, reach_min - radius)
                if horizontal <= axis_min:
                    orientation_residual = None
                    orientation_reason = 'approach_axis_vertical'
                else:
                    orientation_residual = abs(_wrap(axis_bearing - psi))
                    orientation_reason = None
                reach_ok = bool(position_residual <= position_ok
                                and orientation_residual is not None
                                and orientation_residual <= orientation_ok
                                and joint4_in_range)
                feasible = bool(reach_ok and clearance_ok is True)
                score = None if orientation_residual is None else position_residual + 0.25 * orientation_residual
                candidates.append({
                    'arm': arm,
                    'forward_m': forward,
                    'lateral_m': lateral,
                    'yaw_rad': dyaw,
                    'seat_position_residual_m': position_residual,
                    'seat_position_residual_sigma_m': position_sigma,
                    'seat_orientation_residual_rad': orientation_residual,
                    'seat_orientation_residual_sigma_rad': None if orientation_residual is None else orientation_sigma,
                    'joint4_m': joint4,
                    'joint4_in_range': joint4_in_range,
                    'clearance_m': clearance,
                    'clearance_sigma_m': None if clearance is None else clearance_sigma,
                    'clearance_ok': clearance_ok,
                    'reach_ok': reach_ok,
                    'feasible': feasible,
                    'score_m': score,
                    'unavailable_reason': {
                        'seat_position_residual_m': None,
                        'seat_orientation_residual_rad': orientation_reason,
                        'clearance_m': clearance_reason,
                    },
                })

    def order(row):
        score = row['score_m']
        return (0 if score is not None else 1,
                0.0 if score is None else score,
                abs(row['forward_m']) + abs(row['lateral_m']) + abs(row['yaw_rad']),
                row['forward_m'], row['lateral_m'], row['yaw_rad'])

    candidates.sort(key=order)
    placements = candidates[:int(p['placement_count'])]

    if any(row['feasible'] for row in candidates):
        verdict = 'placement_found'
    elif any(row['unavailable_reason']['seat_orientation_residual_rad'] is not None for row in candidates):
        verdict = 'reach_unverifiable'
    elif any(row['reach_ok'] and row['clearance_ok'] is None for row in candidates):
        verdict = 'clearance_unverifiable'
    else:
        verdict = 'no_placement_within_bounds'

    return {
        'verdict': verdict,
        'placements': placements,
        'search_bounds': {
            'forward_m': max(abs(float(value)) for value in p['forward_offsets_m']),
            'lateral_m': max(abs(float(value)) for value in p['lateral_offsets_m']),
            'yaw_rad': max(abs(float(value)) for value in p['yaw_offsets_rad']),
            'joint4_range_m': [joint4_min, joint4_max],
        },
        'required_clearance_m': required_clearance,
        'footprint_radius_m': footprint,
        'motion_commanded': False,
    }


# Host-generated deterministic comparison; scientific settings in critic.json.
from types import SimpleNamespace as _HostCase
from critic_math import compare_expected as _host_compare
from validation import validate_output as _host_validate_output
_HOST_OUTPUT_SCHEMA = {'normal': {'additionalProperties': False, 'properties': {'footprint_radius_m': {'type': 'number'}, 'motion_commanded': {'type': 'boolean'}, 'placements': {'items': {'additionalProperties': False, 'properties': {'arm': {'enum': [0, 1], 'type': 'integer'}, 'clearance_m': {'type': ['number', 'null']}, 'clearance_ok': {'type': ['boolean', 'null']}, 'clearance_sigma_m': {'type': ['number', 'null']}, 'feasible': {'type': 'boolean'}, 'forward_m': {'type': 'number'}, 'joint4_in_range': {'type': 'boolean'}, 'joint4_m': {'type': 'number'}, 'lateral_m': {'type': 'number'}, 'reach_ok': {'type': 'boolean'}, 'score_m': {'type': ['number', 'null']}, 'seat_orientation_residual_rad': {'type': ['number', 'null']}, 'seat_orientation_residual_sigma_rad': {'type': ['number', 'null']}, 'seat_position_residual_m': {'type': ['number', 'null']}, 'seat_position_residual_sigma_m': {'type': 'number'}, 'unavailable_reason': {'additionalProperties': False, 'properties': {'clearance_m': {'enum': [None, 'furniture_surface_unavailable'], 'type': ['string', 'null']}, 'seat_orientation_residual_rad': {'enum': [None, 'approach_axis_vertical'], 'type': ['string', 'null']}, 'seat_position_residual_m': {'enum': [None, 'target_at_base_origin'], 'type': ['string', 'null']}}, 'required': ['seat_position_residual_m', 'seat_orientation_residual_rad', 'clearance_m'], 'type': 'object'}, 'yaw_rad': {'type': 'number'}}, 'required': ['arm', 'forward_m', 'lateral_m', 'yaw_rad', 'seat_position_residual_m', 'seat_position_residual_sigma_m', 'seat_orientation_residual_rad', 'seat_orientation_residual_sigma_rad', 'joint4_m', 'joint4_in_range', 'clearance_m', 'clearance_sigma_m', 'clearance_ok', 'reach_ok', 'feasible', 'score_m', 'unavailable_reason'], 'type': 'object'}, 'maxItems': 3, 'minItems': 3, 'type': 'array'}, 'required_clearance_m': {'type': 'number'}, 'search_bounds': {'additionalProperties': False, 'properties': {'forward_m': {'type': 'number'}, 'joint4_range_m': {'items': {'type': 'number'}, 'maxItems': 2, 'minItems': 2, 'type': 'array'}, 'lateral_m': {'type': 'number'}, 'yaw_rad': {'type': 'number'}}, 'required': ['forward_m', 'lateral_m', 'yaw_rad', 'joint4_range_m'], 'type': 'object'}, 'verdict': {'enum': ['placement_found', 'clearance_unverifiable', 'reach_unverifiable', 'no_placement_within_bounds'], 'type': 'string'}}, 'required': ['verdict', 'placements', 'search_bounds', 'required_clearance_m', 'footprint_radius_m', 'motion_commanded'], 'type': 'object'}, 'rejection': None}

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
