import numpy as np

APERTURE_MAX = 0.100
HEIGHT_TOL = 0.005
SLAB_HALF = 0.010
MIN_SLAB_POINTS = 6
SIDE_DEADBAND = 0.002
CONTACT_REACH = 0.050
PAIR_TOL = 0.010
PREGRASP_MIN = 0.030
PREGRASP_MAX = 0.180
HORIZONTAL_MAX_ABS_Z = 0.20
ALIGN_MIN_COS = 0.98
JOINT4_MAX = 0.460
TOP_PERCENTILE = 98.0
BOTTOM_PERCENTILE = 5.0


def _vector(value, size):
    if value is None:
        return None
    try:
        arr = np.asarray(value, dtype=float).reshape(-1)
    except (TypeError, ValueError):
        return None
    if arr.size != size:
        return None
    if not bool(np.all(np.isfinite(arr))):
        return None
    return arr


def _unit_quaternion(value):
    q = _vector(value, 4)
    if q is None:
        return None
    norm = float(np.linalg.norm(q))
    if norm < 1e-6:
        return None
    return q / norm


def _tcp_axes(q):
    x = float(q[0])
    y = float(q[1])
    z = float(q[2])
    w = float(q[3])
    approach = np.array([1.0 - 2.0 * (y * y + z * z),
                         2.0 * (x * y + w * z),
                         2.0 * (x * z - w * y)], dtype=float)
    closing = np.array([2.0 * (x * y - w * z),
                        1.0 - 2.0 * (x * x + z * z),
                        2.0 * (y * z + w * x)], dtype=float)
    return approach, closing


def _finite_cloud(points):
    if points is None:
        return None
    try:
        arr = np.asarray(points, dtype=float)
    except (TypeError, ValueError):
        return None
    if arr.size == 0:
        return np.zeros((0, 3), dtype=float)
    if arr.ndim != 2 or arr.shape[1] != 3:
        return None
    return arr[np.all(np.isfinite(arr), axis=1)]


def _contact_estimate(s_values):
    left = s_values[s_values <= -SIDE_DEADBAND]
    right = s_values[s_values >= SIDE_DEADBAND]
    d_left = float(np.min(np.abs(left))) if left.size else None
    d_right = float(np.min(right)) if right.size else None
    left_hits = d_left is not None and d_left <= CONTACT_REACH
    right_hits = d_right is not None and d_right <= CONTACT_REACH
    if left_hits and right_hits:
        return 'bilateral'
    if left_hits or right_hits:
        return 'unilateral'
    return 'none'


def _short_approach(pp, gp, approach, offset, ik_probe):
    delta = pp - gp
    length = float(np.linalg.norm(delta))
    along = float(np.dot(delta, approach))
    if length < PREGRASP_MIN or length > PREGRASP_MAX or abs(length - offset) > PAIR_TOL:
        return 'infeasible', 'approach_length_mismatch'
    if along > -ALIGN_MIN_COS * length:
        return 'infeasible', 'pregrasp_not_behind_grasp'
    if ik_probe == 'not_found':
        return 'infeasible', 'short_approach_ik_infeasible'
    if ik_probe == 'found':
        return 'feasible', None
    return 'not_evaluated', 'ik_probe_unavailable'


def _overall(short_reason, goal_reason):
    if short_reason == 'approach_length_mismatch':
        return 'not_executable', short_reason
    if short_reason == 'pregrasp_not_behind_grasp':
        return 'not_executable', short_reason
    if short_reason == 'short_approach_ik_infeasible':
        return 'not_executable', short_reason
    if goal_reason == 'grasp_height_outside_extent':
        return 'not_executable', goal_reason
    if goal_reason == 'grasp_width_exceeds_aperture':
        return 'not_executable', goal_reason
    if goal_reason == 'no_contact_geometry':
        return 'not_executable', goal_reason
    if goal_reason == 'object_points_unavailable':
        return 'not_evaluated', goal_reason
    if goal_reason == 'insufficient_points_at_grasp_height':
        return 'not_evaluated', goal_reason
    if goal_reason == 'closing_axis_not_horizontal':
        return 'not_evaluated', goal_reason
    if short_reason == 'ik_probe_unavailable':
        return 'not_evaluated', short_reason
    return 'executable', None


def _malformed_record(index):
    return {
        'index': index,
        'status': 'not_executable',
        'reason': 'malformed_candidate',
        'short_approach': {'status': 'infeasible', 'reason': 'malformed_candidate'},
        'goal': {'status': 'not_executable', 'reason': 'malformed_candidate'},
        'grasp_height_relative_m': None,
        'width_at_grasp_height_m': None,
        'predicted_contact': 'not_evaluated',
        'unavailable_reason': {
            'grasp_height_relative_m': 'malformed_candidate',
            'width_at_grasp_height_m': 'malformed_candidate',
            'predicted_contact': 'malformed_candidate',
        },
    }


def run(inputs):
    inputs = inputs if isinstance(inputs, dict) else {}
    candidates = inputs.get('candidates')
    if not isinstance(candidates, (list, tuple)):
        candidates = []

    cloud = _finite_cloud(inputs.get('object_points'))
    cloud_ok = cloud is not None and cloud.shape[0] >= 3
    top = None
    bottom = None
    if cloud_ok:
        top = float(np.percentile(cloud[:, 2], TOP_PERCENTILE))
        bottom = float(np.percentile(cloud[:, 2], BOTTOM_PERCENTILE))

    try:
        offset = float(inputs.get('approach_offset_m'))
    except (TypeError, ValueError):
        offset = float('nan')

    records = []
    for index, raw in enumerate(candidates):
        cand = raw if isinstance(raw, dict) else {}
        pp = _vector(cand.get('pregrasp_position'), 3)
        gp = _vector(cand.get('grasp_position'), 3)
        pq = _unit_quaternion(cand.get('pregrasp_quaternion_xyzw'))
        gq = _unit_quaternion(cand.get('grasp_quaternion_xyzw'))
        if pp is None or gp is None or pq is None or gq is None:
            records.append(_malformed_record(index))
            continue

        approach, closing = _tcp_axes(gq)
        short_status, short_reason = _short_approach(pp, gp, approach, offset, cand.get('ik_probe'))

        record = {
            'index': index,
            'status': None,
            'reason': None,
            'short_approach': {'status': short_status, 'reason': short_reason},
            'goal': {'status': None, 'reason': None},
            'grasp_height_relative_m': None,
            'width_at_grasp_height_m': None,
            'predicted_contact': 'not_evaluated',
            'unavailable_reason': {
                'grasp_height_relative_m': None,
                'width_at_grasp_height_m': None,
                'predicted_contact': None,
            },
        }

        width = None
        if cloud_ok:
            grasp_z = float(gp[2])
            record['grasp_height_relative_m'] = grasp_z - top
            slab = cloud[np.abs(cloud[:, 2] - grasp_z) <= SLAB_HALF]
            if slab.shape[0] < MIN_SLAB_POINTS:
                width_reason = 'insufficient_points_at_grasp_height'
            elif abs(float(closing[2])) > HORIZONTAL_MAX_ABS_Z:
                width_reason = 'closing_axis_not_horizontal'
            else:
                width_reason = None
                s_values = (slab - gp) @ closing
                width = float(s_values.max() - s_values.min())
                record['width_at_grasp_height_m'] = width
                record['predicted_contact'] = _contact_estimate(s_values)
            if width_reason is not None:
                record['unavailable_reason']['width_at_grasp_height_m'] = width_reason
                record['unavailable_reason']['predicted_contact'] = width_reason
        else:
            record['unavailable_reason']['grasp_height_relative_m'] = 'object_points_unavailable'
            record['unavailable_reason']['width_at_grasp_height_m'] = 'object_points_unavailable'
            record['unavailable_reason']['predicted_contact'] = 'object_points_unavailable'

        if not cloud_ok:
            goal_status, goal_reason = 'not_evaluated', 'object_points_unavailable'
        elif float(gp[2]) > top + HEIGHT_TOL or float(gp[2]) < bottom - HEIGHT_TOL:
            goal_status, goal_reason = 'not_executable', 'grasp_height_outside_extent'
        elif width is None:
            goal_status, goal_reason = 'not_evaluated', record['unavailable_reason']['width_at_grasp_height_m']
        elif width > APERTURE_MAX:
            goal_status, goal_reason = 'not_executable', 'grasp_width_exceeds_aperture'
        elif record['predicted_contact'] == 'none':
            goal_status, goal_reason = 'not_executable', 'no_contact_geometry'
        else:
            goal_status, goal_reason = 'executable', None
        record['goal'] = {'status': goal_status, 'reason': goal_reason}
        record['status'], record['reason'] = _overall(short_reason, goal_reason)
        records.append(record)

    joint4 = None
    headroom = None
    joint_reason = 'joint_state_unavailable'
    joints = inputs.get('joint_positions')
    if joints is not None:
        try:
            jarr = np.asarray(joints, dtype=float).reshape(-1)
        except (TypeError, ValueError):
            jarr = None
        if jarr is not None and jarr.size == 20 and bool(np.all(np.isfinite(jarr))):
            joint4 = float(jarr[3])
            headroom = float(JOINT4_MAX - joint4)
            joint_reason = None

    return {
        'candidates': records,
        'joint4_position_m': joint4,
        'lift_headroom_m': headroom,
        'unavailable_reason': {
            'joint4_position_m': joint_reason,
            'lift_headroom_m': joint_reason,
        },
    }
