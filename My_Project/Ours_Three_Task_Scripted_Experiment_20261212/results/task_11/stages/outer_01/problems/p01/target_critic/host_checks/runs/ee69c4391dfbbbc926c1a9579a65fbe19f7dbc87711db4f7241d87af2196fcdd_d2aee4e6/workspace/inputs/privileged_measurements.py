"""Explicit analysis of sampled facts, without task labels or action answers.

Copied only into the inner developer workspace. These calculations are not
native simulator readings and do not add a live capability to candidate code.
"""
import numpy as np
from scipy.spatial.transform import Rotation


def joint_coordinate(axis_data, limits):
    """Geometric coordinate with residuals; never relabel it as native q."""
    f0, f1, axis = (np.asarray(axis_data[k], dtype=float)
                    for k in ('frame0_world', 'frame1_world', 'axis_local'))
    if (f0.shape != (4, 4) or f1.shape != (4, 4) or axis.shape != (3,)
            or not all(np.isfinite(v).all() for v in (f0, f1, axis))
            or not np.isclose(np.linalg.norm(axis), 1., atol=1e-6, rtol=0)):
        raise ValueError('invalid measured joint frames or unit axis')
    for frame in (f0, f1):
        r = frame[:3, :3]
        if (not np.allclose(frame[3], [0, 0, 0, 1], atol=1e-6, rtol=0)
                or not np.allclose(r.T @ r, np.eye(3), atol=1e-6, rtol=0)
                or not np.isclose(np.linalg.det(r), 1., atol=1e-6, rtol=0)):
            raise ValueError('joint frame is not a rigid transform; no fitted rotation')
    lower, upper = float(limits['lower']), float(limits['upper'])
    if np.isnan([lower, upper]).any() or lower > upper:
        raise ValueError('invalid authored limits')
    displacement = f0[:3, :3].T @ (f1[:3, 3] - f0[:3, 3])
    rotation = f0[:3, :3].T @ f1[:3, :3]
    kind = axis_data['kind']
    if kind == 'prismatic':
        value = float(displacement @ axis)
        translation_residual = float(np.linalg.norm(displacement - value * axis))
        rotation_residual = float(Rotation.from_matrix(rotation).magnitude())
    elif kind == 'revolute':
        vector = np.eye(3)[int(np.argmin(np.abs(axis)))]
        vector = vector - axis * (vector @ axis)
        vector /= np.linalg.norm(vector)
        rotated = rotation @ vector
        value = float(np.arctan2(axis @ np.cross(vector, rotated), vector @ rotated))
        if not np.isfinite([lower, upper]).all():
            raise ValueError('cannot infer winding from unbounded limits')
        if upper - lower >= 2 * np.pi:
            raise ValueError('multi-turn winding unavailable from two frames')
        turns = ((lower + upper) / 2 - value) / (2 * np.pi)
        if abs(abs(turns - np.round(turns)) - .5) < 1e-10:
            raise ValueError('angle winding ambiguous')
        value += 2 * np.pi * np.round(turns)
        translation_residual = float(np.linalg.norm(displacement))
        rotation_residual = float(Rotation.from_matrix(
            Rotation.from_rotvec(axis * value).as_matrix().T @ rotation).magnitude())
    else:
        raise ValueError('unsupported joint kind')
    return {'position': value, 'unit': 'm' if kind == 'prismatic' else 'rad',
            'translation_residual_m': translation_residual, 'rotation_residual_rad': rotation_residual,
            'measurement': 'geometric_analysis_not_native_joint_state',
            'winding_assumption': 'single_turn_near_authored_interval' if kind == 'revolute' else None,
            'outside_authored_limits': bool(value < lower or value > upper)}


def pose_change(first, last):
    """Endpoint displacement only; no inferred intermediate path or slip time."""
    if first.data['reference_point'] != last.data['reference_point']:
        raise ValueError('pose reference points differ')
    a, b = first.stamp, last.stamp
    if a['env_id'] != b['env_id']:
        raise ValueError('pose samples belong to different environments')
    for key in ('sim_step', 'episode_step', 'simulation_time_s'):
        if not np.isfinite([a[key], b[key]]).all() or b[key] < a[key]:
            raise ValueError('pose samples are reversed or cross an episode reset')
    delta = np.asarray(last.data['position']) - np.asarray(first.data['position'])
    dt = float(b['simulation_time_s'] - a['simulation_time_s'])
    rotation = (Rotation.from_quat(last.data['quaternion_xyzw'])
                * Rotation.from_quat(first.data['quaternion_xyzw']).inv())
    return {'translation_world_m': delta, 'rotation_change_xyzw': rotation.as_quat(),
            'rotation_magnitude_rad': float(rotation.magnitude()), 'sample_interval_s': dt,
            'mean_linear_velocity_world_m_s': delta / dt if dt > 0 else None,
            'same_simulation_stamp': a == b,
            'measurement': 'derived_from_recorded_pose_endpoints_not_native_velocity',
            'sampling_scope': 'endpoints_only_no_intermediate_path_or_event_time',
            'first_stamp': dict(a), 'last_stamp': dict(b), 'sources': [first.source, last.source]}


def state_transition(first, last, *, entities=(), joints=()):
    """Compare recorded endpoint facts without inventing intermediate state."""
    result = {'measurement': 'derived_from_recorded_endpoints', 'entities': {}, 'joints': {},
              'first_stamp': dict(first.sample['stamp']), 'last_stamp': dict(last.sample['stamp'])}
    for entity_id in entities:
        result['entities'][entity_id] = pose_change(first.get_pose(entity_id), last.get_pose(entity_id))
    for joint_id in joints:
        a, b = first.get_joint_axis(joint_id), last.get_joint_axis(joint_id)
        if (a.stamp['env_id'] != b.stamp['env_id'] or
                b.stamp['sim_step'] < a.stamp['sim_step'] or
                b.stamp['episode_step'] < a.stamp['episode_step']):
            raise ValueError('joint transition samples are reversed or cross environments')
        da = np.array(a.data['direction_world'], dtype=float, copy=True)
        db = np.array(b.data['direction_world'], dtype=float, copy=True)
        if (da.shape != (3,) or db.shape != (3,) or not np.isfinite(da).all()
                or not np.isfinite(db).all() or np.linalg.norm(da) < 1e-12
                or np.linalg.norm(db) < 1e-12):
            raise ValueError('joint transition has an invalid axis direction')
        da /= np.linalg.norm(da)
        db /= np.linalg.norm(db)
        result['joints'][joint_id] = {
            'axis_point_delta_world_m': np.asarray(b.data['point_world']) - np.asarray(a.data['point_world']),
            'axis_direction_change_rad': float(np.arccos(np.clip(abs(np.dot(da, db)), 0, 1))),
            'kind': a.data['kind'], 'sources': [a.source, b.source],
        }
    return result


def contact_transition(first, last, body_a, body_b, *, detail='forces'):
    """Summarize endpoint contact readings; no hidden contact event is inferred."""
    a, b = first.get_contact(body_a, body_b, detail=detail), last.get_contact(body_a, body_b, detail=detail)
    af = np.asarray(a.data.get('normal_forces_world', []), dtype=float)
    bf = np.asarray(b.data.get('normal_forces_world', []), dtype=float)
    if af.size and (af.shape[-1] != 3 or not np.isfinite(af).all()):
        raise ValueError('before contact force array is invalid')
    if bf.size and (bf.shape[-1] != 3 or not np.isfinite(bf).all()):
        raise ValueError('after contact force array is invalid')
    return {'body_a': body_a, 'body_b': body_b, 'detail': detail,
            'before_force_threshold_exceeded': bool(a.data.get('force_threshold_exceeded', False)),
            'after_force_threshold_exceeded': bool(b.data.get('force_threshold_exceeded', False)),
            'before_max_normal_force_n': float(np.linalg.norm(af, axis=-1).max()) if af.size else 0.,
            'after_max_normal_force_n': float(np.linalg.norm(bf, axis=-1).max()) if bf.size else 0.,
            'endpoint_scope': 'before_after_only_no_event_time_or_duration',
            'sources': [a.source, b.source], 'stamps': [dict(a.stamp), dict(b.stamp)]}


def geometric_relation(first, entity_a, entity_b, *, relation='distance'):
    """Deterministic relation between two captured entity origins."""
    if relation not in ('distance', 'direction'):
        raise ValueError('relation must be distance or direction')
    pa = np.asarray(first.get_pose(entity_a).data['position'], dtype=float)
    pb = np.asarray(first.get_pose(entity_b).data['position'], dtype=float)
    delta = pb - pa
    distance = float(np.linalg.norm(delta))
    return {'entity_a': entity_a, 'entity_b': entity_b, 'delta_world_m': delta,
            'distance_m': distance,
            'unit_direction_world': delta / distance if distance > 0 else None,
            'relation': relation, 'measurement': 'entity_origin_relation'}


def _candidate_position(candidate):
    if not isinstance(candidate, dict) or 'position' not in candidate:
        raise ValueError('candidate requires a position field')
    value = np.asarray(candidate['position'], dtype=float)
    if value.shape != (3,) or not np.isfinite(value).all():
        raise ValueError('candidate position must be finite world XYZ')
    return value


def candidate_pose_check(scene, candidate, *, clearance_m=0.):
    """Check a candidate point or supplied world AABB against conservative bounds."""
    if clearance_m < 0 or not np.isfinite(clearance_m):
        raise ValueError('clearance_m must be finite and nonnegative')
    point = _candidate_position(candidate)
    candidate_bounds = None
    if 'bounds_world' in candidate:
        candidate_bounds = np.asarray(candidate['bounds_world'], dtype=float)
        if candidate_bounds.shape != (2, 3) or not np.isfinite(candidate_bounds).all() or np.any(candidate_bounds[0] > candidate_bounds[1]):
            raise ValueError('candidate bounds_world must be an ordered finite (2,3) AABB')
    elif 'half_extents' in candidate:
        half = np.asarray(candidate['half_extents'], dtype=float)
        if half.shape != (3,) or not np.isfinite(half).all() or np.any(half < 0):
            raise ValueError('candidate half_extents must be a finite nonnegative XYZ vector')
        candidate_bounds = np.array([point - half, point + half])
    collisions = scene.get_collision_geometry(detail='bounds').data['shapes']
    return _candidate_bounds_check(point,candidate_bounds,collisions,clearance_m)


def _candidate_bounds_check(point,candidate_bounds,collisions,clearance_m):
    violations = []
    for shape in collisions:
        bounds = np.asarray(shape['bounds_world'], dtype=float)
        expanded = np.array([bounds[0] - clearance_m, bounds[1] + clearance_m])
        overlap = (np.all(point >= expanded[0]) and np.all(point <= expanded[1])) if candidate_bounds is None else (
            np.all(candidate_bounds[1] >= expanded[0]) and np.all(candidate_bounds[0] <= expanded[1]))
        if overlap:
            violations.append({'prim_path': shape.get('prim_path'), 'bounds_world': bounds})
    return {'collision_free': not violations, 'collision_free_at_point': candidate_bounds is None and not violations,
            'violations': violations,
            'clearance_m': float(clearance_m),
            'check_scope': 'aabb_or_point_against_conservative_bounds',
            'candidate_bounds_world': candidate_bounds}


def candidate_trajectory_check(scene, trajectory, *, clearance_m=0.):
    """Check sampled trajectory points against captured conservative bounds."""
    points = np.asarray(trajectory, dtype=float)
    if points.ndim != 2 or points.shape[1] != 3 or not len(points) or not np.isfinite(points).all():
        raise ValueError('trajectory must be a finite nonempty N by 3 array')
    if clearance_m < 0 or not np.isfinite(clearance_m):
        raise ValueError('clearance_m must be finite and nonnegative')
    collisions=scene.get_collision_geometry(detail='bounds').data['shapes']
    rows = [_candidate_bounds_check(point,None,collisions,clearance_m)
            for point in points]
    first = next((i for i, row in enumerate(rows) if not row['collision_free_at_point']), None)
    return {'collision_free': first is None, 'first_violation_index': first,
            'sample_count': int(len(points)), 'clearance_m': float(clearance_m),
            'violations': rows[first]['violations'] if first is not None else [],
            'check_scope': 'sampled_points_against_conservative_bounds'}
