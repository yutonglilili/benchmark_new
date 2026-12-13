import math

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

SHORT_REASONS = frozenset([
    'approach_length_mismatch',
    'pregrasp_not_behind_grasp',
    'short_approach_ik_infeasible',
    'ik_probe_unavailable',
])

OVERALL_ORDER = (
    ('malformed_candidate', 'not_executable'),
    ('approach_length_mismatch', 'not_executable'),
    ('pregrasp_not_behind_grasp', 'not_executable'),
    ('short_approach_ik_infeasible', 'not_executable'),
    ('grasp_height_outside_extent', 'not_executable'),
    ('grasp_width_exceeds_aperture', 'not_executable'),
    ('no_contact_geometry', 'not_executable'),
    ('object_points_unavailable', 'not_evaluated'),
    ('insufficient_points_at_grasp_height', 'not_evaluated'),
    ('closing_axis_not_horizontal', 'not_evaluated'),
    ('ik_probe_unavailable', 'not_evaluated'),
)


def _to_float(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return float('nan')


def _percentile_linear(values, q):
    ordered = sorted(values)
    n = len(ordered)
    if n == 1:
        return ordered[0]
    position = (n - 1) * (q / 100.0)
    lower = int(math.floor(position))
    upper = lower + 1
    if upper > n - 1:
        upper = n - 1
    fraction = position - lower
    a = ordered[lower]
    b = ordered[upper]
    gap = b - a
    if fraction >= 0.5:
        return b - gap * (1.0 - fraction)
    return a + gap * fraction


def _triplet(value):
    if value is None:
        return None
    try:
        if len(value) != 3:
            return None
        out = (float(value[0]), float(value[1]), float(value[2]))
    except (TypeError, ValueError):
        return None
    for item in out:
        if not math.isfinite(item):
            return None
    return out


def _quaternion(value):
    if value is None:
        return None
    try:
        if len(value) != 4:
            return None
        raw = (float(value[0]), float(value[1]), float(value[2]), float(value[3]))
    except (TypeError, ValueError):
        return None
    for item in raw:
        if not math.isfinite(item):
            return None
    norm = math.sqrt(raw[0] * raw[0] + raw[1] * raw[1] + raw[2] * raw[2] + raw[3] * raw[3])
    if norm < 1e-6:
        return None
    return tuple(item / norm for item in raw)


def _finite_points(points):
    if points is None:
        return None
    try:
        rows = list(points)
    except TypeError:
        return None
    kept = []
    for row in rows:
        try:
            if len(row) != 3:
                return None
            x = float(row[0])
            y = float(row[1])
            z = float(row[2])
        except (TypeError, ValueError):
            return None
        if not (math.isfinite(x) and math.isfinite(y) and math.isfinite(z)):
            continue
        kept.append((x, y, z))
    return kept


def _axes(q):
    x, y, z, w = q
    approach = (1.0 - 2.0 * (y * y + z * z), 2.0 * (x * y + w * z), 2.0 * (x * z - w * y))
    closing = (2.0 * (x * y - w * z), 1.0 - 2.0 * (x * x + z * z), 2.0 * (y * z + w * x))
    return approach, closing


def _short_approach(pp, gp, approach, offset, ik_probe):
    dx = pp[0] - gp[0]
    dy = pp[1] - gp[1]
    dz = pp[2] - gp[2]
    length = math.hypot(math.hypot(dx, dy), dz)
    along = dx * approach[0] + dy * approach[1] + dz * approach[2]
    if length < PREGRASP_MIN or length > PREGRASP_MAX:
        return 'infeasible', 'approach_length_mismatch'
    if abs(length - offset) > PAIR_TOL:
        return 'infeasible', 'approach_length_mismatch'
    if along > -ALIGN_MIN_COS * length:
        return 'infeasible', 'pregrasp_not_behind_grasp'
    if ik_probe == 'not_found':
        return 'infeasible', 'short_approach_ik_infeasible'
    if ik_probe == 'found':
        return 'feasible', None
    return 'not_evaluated', 'ik_probe_unavailable'


def _contact(offsets):
    d_left = None
    d_right = None
    for value in offsets:
        if value <= -SIDE_DEADBAND:
            distance = -value
            if d_left is None or distance < d_left:
                d_left = distance
        elif value >= SIDE_DEADBAND:
            if d_right is None or value < d_right:
                d_right = value
    left_hits = d_left is not None and d_left <= CONTACT_REACH
    right_hits = d_right is not None and d_right <= CONTACT_REACH
    if left_hits and right_hits:
        return 'bilateral'
    if left_hits or right_hits:
        return 'unilateral'
    return 'none'


def _resolve(malformed, short_reason, goal_reason):
    for reason, status in OVERALL_ORDER:
        if reason == 'malformed_candidate':
            hit = malformed
        elif reason in SHORT_REASONS:
            hit = short_reason == reason
        else:
            hit = goal_reason == reason
        if hit:
            return status, reason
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

    points = _finite_points(inputs.get('object_points'))
    cloud_ok = points is not None and len(points) >= 3
    top = None
    bottom = None
    if cloud_ok:
        heights = [p[2] for p in points]
        top = _percentile_linear(heights, TOP_PERCENTILE)
        bottom = _percentile_linear(heights, BOTTOM_PERCENTILE)

    offset = _to_float(inputs.get('approach_offset_m'))

    records = []
    for index, candidate in enumerate(candidates):
        cand = candidate if isinstance(candidate, dict) else {}
        pp = _triplet(cand.get('pregrasp_position'))
        pq = _quaternion(cand.get('pregrasp_quaternion_xyzw'))
        gp = _triplet(cand.get('grasp_position'))
        gq = _quaternion(cand.get('grasp_quaternion_xyzw'))
        if pp is None or pq is None or gp is None or gq is None:
            records.append(_malformed_record(index))
            continue

        approach, closing = _axes(gq)
        short_status, short_reason = _short_approach(pp, gp, approach, offset, cand.get('ik_probe'))

        height = None
        width = None
        contact = 'not_evaluated'
        reasons = {
            'grasp_height_relative_m': None,
            'width_at_grasp_height_m': None,
            'predicted_contact': None,
        }
        if not cloud_ok:
            reasons['grasp_height_relative_m'] = 'object_points_unavailable'
            reasons['width_at_grasp_height_m'] = 'object_points_unavailable'
            reasons['predicted_contact'] = 'object_points_unavailable'
        else:
            height = gp[2] - top
            slab = [p for p in points if abs(p[2] - gp[2]) <= SLAB_HALF]
            width_reason = None
            if len(slab) < MIN_SLAB_POINTS:
                width_reason = 'insufficient_points_at_grasp_height'
            elif abs(closing[2]) > HORIZONTAL_MAX_ABS_Z:
                width_reason = 'closing_axis_not_horizontal'
            else:
                offsets = [(p[0] - gp[0]) * closing[0]
                           + (p[1] - gp[1]) * closing[1]
                           + (p[2] - gp[2]) * closing[2] for p in slab]
                width = max(offsets) - min(offsets)
                contact = _contact(offsets)
            if width_reason is not None:
                reasons['width_at_grasp_height_m'] = width_reason
                reasons['predicted_contact'] = width_reason

        if not cloud_ok:
            goal_status, goal_reason = 'not_evaluated', 'object_points_unavailable'
        elif gp[2] > top + HEIGHT_TOL or gp[2] < bottom - HEIGHT_TOL:
            goal_status, goal_reason = 'not_executable', 'grasp_height_outside_extent'
        elif width is None:
            goal_status, goal_reason = 'not_evaluated', reasons['width_at_grasp_height_m']
        elif width > APERTURE_MAX:
            goal_status, goal_reason = 'not_executable', 'grasp_width_exceeds_aperture'
        elif contact == 'none':
            goal_status, goal_reason = 'not_executable', 'no_contact_geometry'
        else:
            goal_status, goal_reason = 'executable', None

        status, reason = _resolve(False, short_reason, goal_reason)

        records.append({
            'index': index,
            'status': status,
            'reason': reason,
            'short_approach': {'status': short_status, 'reason': short_reason},
            'goal': {'status': goal_status, 'reason': goal_reason},
            'grasp_height_relative_m': height,
            'width_at_grasp_height_m': width,
            'predicted_contact': contact,
            'unavailable_reason': reasons,
        })

    joint4 = None
    headroom = None
    joint_reason = 'joint_state_unavailable'
    joints = inputs.get('joint_positions')
    if joints is not None:
        try:
            values = [float(item) for item in joints]
        except (TypeError, ValueError):
            values = None
        if values is not None and len(values) == 20 and all(math.isfinite(v) for v in values):
            joint4 = values[3]
            headroom = JOINT4_MAX - joint4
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
