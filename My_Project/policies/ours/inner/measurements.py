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
