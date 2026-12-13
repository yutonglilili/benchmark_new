import math
import numpy as np

CONST = {
    'APERTURE_MAX': 0.100,
    'HEIGHT_TOL': 0.005,
    'SLAB_HALF': 0.010,
    'MIN_SLAB_POINTS': 6,
    'SIDE_DEADBAND': 0.002,
    'CONTACT_REACH': 0.050,
    'PAIR_TOL': 0.010,
    'PREGRASP_MIN': 0.030,
    'PREGRASP_MAX': 0.180,
    'HORIZONTAL_MAX_ABS_Z': 0.20,
    'ALIGN_MIN_COS': 0.98,
    'JOINT4_MAX': 0.460,
    'TOP_PERCENTILE': 98.0,
    'BOTTOM_PERCENTILE': 5.0,
}


def _to_float(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return float('nan')


def _sequence(value):
    if value is None:
        return None
    try:
        return [float(value[i]) for i in range(len(value))]
    except (TypeError, ValueError):
        return None


def _triplet(value):
    seq = _sequence(value)
    if seq is None or len(seq) != 3:
        return None
    for item in seq:
        if not math.isfinite(item):
            return None
    return tuple(seq)


def _quaternion(value):
    seq = _sequence(value)
    if seq is None or len(seq) != 4:
        return None
    for item in seq:
        if not math.isfinite(item):
            return None
    norm = math.hypot(math.hypot(seq[0], seq[1]), math.hypot(seq[2], seq[3]))
    if norm < 1e-6:
        return None
    return tuple(item / norm for item in seq)


class _CloudFrame(object):
    def __init__(self, raw):
        self.points = None
        self.available = False
        self.top = None
        self.bottom = None
        if raw is None:
            return
        try:
            arr = np.asarray(raw, dtype=float)
        except (TypeError, ValueError):
            return
        if arr.size == 0:
            self.points = np.zeros((0, 3), dtype=float)
            return
        if arr.ndim != 2 or arr.shape[1] != 3:
            return
        kept = arr[np.all(np.isfinite(arr), axis=1)]
        self.points = kept
        if kept.shape[0] >= 3:
            self.available = True
            self.top = float(np.percentile(kept[:, 2], CONST['TOP_PERCENTILE']))
            self.bottom = float(np.percentile(kept[:, 2], CONST['BOTTOM_PERCENTILE']))


class _Pose(object):
    def __init__(self, pregrasp, pregrasp_q, grasp, grasp_q):
        self.pregrasp = pregrasp
        self.grasp = grasp
        self.valid = (pregrasp is not None and pregrasp_q is not None
                      and grasp is not None and grasp_q is not None)
        if not self.valid:
            self.approach = None
            self.closing = None
            return
        x, y, z, w = grasp_q
        self.approach = (1.0 - 2.0 * (y * y + z * z), 2.0 * (x * y + w * z), 2.0 * (x * z - w * y))
        self.closing = (2.0 * (x * y - w * z), 1.0 - 2.0 * (x * x + z * z), 2.0 * (y * z + w * x))


def _contact(offsets):
    d_left = None
    d_right = None
    for value in offsets:
        s = float(value)
        if s <= -CONST['SIDE_DEADBAND']:
            distance = abs(s)
            if d_left is None or distance < d_left:
                d_left = distance
        elif s >= CONST['SIDE_DEADBAND']:
            if d_right is None or s < d_right:
                d_right = s
    left_hits = d_left is not None and d_left <= CONST['CONTACT_REACH']
    right_hits = d_right is not None and d_right <= CONST['CONTACT_REACH']
    if left_hits and right_hits:
        return 'bilateral'
    if left_hits or right_hits:
        return 'unilateral'
    return 'none'


def _short_approach(pose, offset, ik_probe):
    dx = pose.pregrasp[0] - pose.grasp[0]
    dy = pose.pregrasp[1] - pose.grasp[1]
    dz = pose.pregrasp[2] - pose.grasp[2]
    length = math.hypot(math.hypot(dx, dy), dz)
    along = dx * pose.approach[0] + dy * pose.approach[1] + dz * pose.approach[2]
    rules = (
        (length < CONST['PREGRASP_MIN'] or length > CONST['PREGRASP_MAX']
         or abs(length - offset) > CONST['PAIR_TOL'], 'infeasible', 'approach_length_mismatch'),
        (along > -CONST['ALIGN_MIN_COS'] * length, 'infeasible', 'pregrasp_not_behind_grasp'),
        (ik_probe == 'not_found', 'infeasible', 'short_approach_ik_infeasible'),
        (ik_probe == 'found', 'feasible', None),
        (True, 'not_evaluated', 'ik_probe_unavailable'),
    )
    for condition, status, reason in rules:
        if condition:
            return status, reason
    return 'not_evaluated', 'ik_probe_unavailable'


def _geometry(frame, pose):
    result = {
        'grasp_height_relative_m': None,
        'width_at_grasp_height_m': None,
        'predicted_contact': 'not_evaluated',
        'reasons': {
            'grasp_height_relative_m': None,
            'width_at_grasp_height_m': None,
            'predicted_contact': None,
        },
    }
    if not frame.available:
        result['reasons']['grasp_height_relative_m'] = 'object_points_unavailable'
        result['reasons']['width_at_grasp_height_m'] = 'object_points_unavailable'
        result['reasons']['predicted_contact'] = 'object_points_unavailable'
        return result
    grasp = pose.grasp
    result['grasp_height_relative_m'] = float(grasp[2] - frame.top)
    slab = frame.points[np.abs(frame.points[:, 2] - grasp[2]) <= CONST['SLAB_HALF']]
    if slab.shape[0] < CONST['MIN_SLAB_POINTS']:
        reason = 'insufficient_points_at_grasp_height'
    elif abs(pose.closing[2]) > CONST['HORIZONTAL_MAX_ABS_Z']:
        reason = 'closing_axis_not_horizontal'
    else:
        reason = None
        offsets = ((slab[:, 0] - grasp[0]) * pose.closing[0]
                   + (slab[:, 1] - grasp[1]) * pose.closing[1]
                   + (slab[:, 2] - grasp[2]) * pose.closing[2])
        result['width_at_grasp_height_m'] = float(offsets.max() - offsets.min())
        result['predicted_contact'] = _contact(offsets)
    if reason is not None:
        result['reasons']['width_at_grasp_height_m'] = reason
        result['reasons']['predicted_contact'] = reason
    return result


def _goal(frame, pose, geom):
    if not frame.available:
        return 'not_evaluated', 'object_points_unavailable'
    z = pose.grasp[2]
    if z > frame.top + CONST['HEIGHT_TOL'] or z < frame.bottom - CONST['HEIGHT_TOL']:
        return 'not_executable', 'grasp_height_outside_extent'
    width = geom['width_at_grasp_height_m']
    if width is None:
        return 'not_evaluated', geom['reasons']['width_at_grasp_height_m']
    if width > CONST['APERTURE_MAX']:
        return 'not_executable', 'grasp_width_exceeds_aperture'
    if geom['predicted_contact'] == 'none':
        return 'not_executable', 'no_contact_geometry'
    return 'executable', None


def _overall(malformed, short_reason, goal_reason):
    if malformed:
        return 'not_executable', 'malformed_candidate'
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


def run(inputs):
    inputs = inputs if isinstance(inputs, dict) else {}
    candidates = inputs.get('candidates')
    if not isinstance(candidates, (list, tuple)):
        candidates = []
    frame = _CloudFrame(inputs.get('object_points'))
    offset = _to_float(inputs.get('approach_offset_m'))

    records = []
    for index, raw in enumerate(candidates):
        cand = raw if isinstance(raw, dict) else {}
        pose = _Pose(_triplet(cand.get('pregrasp_position')),
                     _quaternion(cand.get('pregrasp_quaternion_xyzw')),
                     _triplet(cand.get('grasp_position')),
                     _quaternion(cand.get('grasp_quaternion_xyzw')))
        if not pose.valid:
            records.append({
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
            })
            continue

        short_status, short_reason = _short_approach(pose, offset, cand.get('ik_probe'))
        geom = _geometry(frame, pose)
        goal_status, goal_reason = _goal(frame, pose, geom)
        status, reason = _overall(False, short_reason, goal_reason)
        records.append({
            'index': index,
            'status': status,
            'reason': reason,
            'short_approach': {'status': short_status, 'reason': short_reason},
            'goal': {'status': goal_status, 'reason': goal_reason},
            'grasp_height_relative_m': geom['grasp_height_relative_m'],
            'width_at_grasp_height_m': geom['width_at_grasp_height_m'],
            'predicted_contact': geom['predicted_contact'],
            'unavailable_reason': geom['reasons'],
        })

    joint4 = None
    headroom = None
    joint_reason = 'joint_state_unavailable'
    joints = inputs.get('joint_positions')
    if joints is not None:
        values = _sequence(joints)
        if values is not None and len(values) == 20 and all(math.isfinite(v) for v in values):
            joint4 = float(values[3])
            headroom = float(CONST['JOINT4_MAX'] - joint4)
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
