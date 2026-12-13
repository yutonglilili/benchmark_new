import math

_SLAB_HALF_M = 0.01
_DEGENERATE_M = 1e-6
_STATUS_ORDER = ('realizable', 'unknown', 'unrealizable')
_CLOSING_ORDER = ('enclosed', 'indeterminate', 'unknown', 'exceeds_aperture')


def _vec(value, n):
    if value is None:
        return None
    try:
        items = list(value)
    except TypeError:
        return None
    if len(items) != n:
        return None
    out = []
    for item in items:
        try:
            num = float(item)
        except (TypeError, ValueError):
            return None
        if not math.isfinite(num):
            return None
        out.append(num)
    return out


def _scalar(value):
    if value is None:
        return None
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(num):
        return None
    return num


def _cloud(value):
    if value is None:
        return None
    try:
        rows = list(value)
    except TypeError:
        return None
    pts = []
    for row in rows:
        point = _vec(row, 3)
        if point is not None:
            pts.append(point)
    return pts


def _dist(a, b):
    return math.sqrt((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2)


def _opening_axis(quat):
    x, y, z, w = quat
    norm = math.sqrt(x * x + y * y + z * z + w * w)
    if norm <= 0.0:
        return None
    x, y, z, w = x / norm, y / norm, z / norm, w / norm
    return (2.0 * (x * y + w * z), 1.0 - 2.0 * (x * x + z * z), 2.0 * (y * z - w * x))


def _angle_deg(qa, qb):
    na = math.sqrt(sum(c * c for c in qa))
    nb = math.sqrt(sum(c * c for c in qb))
    if na <= 0.0 or nb <= 0.0:
        return None
    a = [c / na for c in qa]
    b = [c / nb for c in qb]
    dot = sum(p * q for p, q in zip(a, b))
    sign = 1.0 if dot >= 0.0 else -1.0
    diff = math.sqrt(sum((p - sign * q) ** 2 for p, q in zip(a, b)))
    total = math.sqrt(sum((p + sign * q) ** 2 for p, q in zip(a, b)))
    return math.degrees(2.0 * math.atan2(diff, total))


def _width(points, grasp, axis):
    if grasp is None or axis is None:
        return None, 'no_points'
    slab = [p for p in points if abs(p[2] - grasp[2]) <= _SLAB_HALF_M]
    if len(slab) < 3:
        return None, 'few_points'
    proj = [
        (p[0] - grasp[0]) * axis[0] + (p[1] - grasp[1]) * axis[1] + (p[2] - grasp[2]) * axis[2]
        for p in slab
    ]
    span = max(proj) - min(proj)
    if not math.isfinite(span) or span < 0.0:
        return None, 'few_points'
    return span, None


def _entry(raw, tcp, joints, bounds, aperture, points):
    cand = raw if isinstance(raw, dict) else {}
    index = cand.get('candidate_index')
    try:
        index = int(index)
    except (TypeError, ValueError):
        index = -1
    pregrasp = _vec(cand.get('pregrasp_position_m'), 3)
    grasp = _vec(cand.get('grasp_position_m'), 3)
    q_pre = _vec(cand.get('pregrasp_quaternion_xyzw'), 4)
    q_gr = _vec(cand.get('grasp_quaternion_xyzw'), 4)

    reasons = {
        'orient_deg': None,
        'rise_m': None,
        'remaining_m': None,
        'shortfall_m': None,
        'width_m': None,
        'margin_m': None,
    }

    pose_ok = pregrasp is not None and grasp is not None
    degenerate = bool(pose_ok and _dist(pregrasp, grasp) <= _DEGENERATE_M)

    orient = None
    if degenerate:
        reasons['orient_deg'] = 'degenerate'
    elif q_pre is not None and q_gr is not None:
        orient = _angle_deg(q_pre, q_gr)
        if orient is None:
            reasons['orient_deg'] = 'orient'
    else:
        reasons['orient_deg'] = 'orient'

    rise = None
    if not pose_ok or tcp is None:
        reasons['rise_m'] = 'no_tcp'
    elif joints is None:
        reasons['rise_m'] = 'no_joints'
    else:
        rise = pregrasp[2] - tcp[2]

    remaining = None
    if joints is None:
        reasons['remaining_m'] = 'no_joints'
    elif bounds is None:
        reasons['remaining_m'] = 'no_bounds'
    else:
        lift = min(max(joints[3], bounds[0]), bounds[1])
        if rise is not None and rise < 0.0:
            remaining = lift - bounds[0]
        else:
            remaining = bounds[1] - lift

    shortfall = None
    if not pose_ok or tcp is None:
        reasons['shortfall_m'] = 'no_tcp'
    elif joints is None:
        reasons['shortfall_m'] = 'no_joints'
    elif bounds is None:
        reasons['shortfall_m'] = 'no_bounds'
    else:
        shortfall = max(0.0, rise - remaining)

    if not pose_ok:
        status, limitation = 'unknown', 'no_pose'
    elif degenerate:
        status, limitation = 'unknown', 'degenerate'
    elif tcp is None:
        status, limitation = 'unknown', 'no_tcp'
    elif joints is None:
        status, limitation = 'unknown', 'no_joints'
    elif bounds is None:
        status, limitation = 'unknown', 'no_bounds'
    elif orient is None:
        status, limitation = 'unknown', 'orient'
    elif shortfall > 0.0:
        status, limitation = 'unrealizable', 'lift_budget'
    else:
        status, limitation = 'realizable', 'none'

    width = None
    sigma = None
    margin = None
    if points is None:
        reasons['width_m'] = 'no_points'
        reasons['margin_m'] = 'no_points'
    else:
        axis = _opening_axis(q_gr) if q_gr is not None else None
        if axis is None:
            axis = (0.0, 1.0, 0.0)
        width, why = _width(points, grasp, axis)
        if width is None:
            reasons['width_m'] = why
            reasons['margin_m'] = why
        else:
            sigma = 0.0
            if aperture is None:
                reasons['margin_m'] = 'no_aperture'
            else:
                margin = aperture - width

    if width is None or margin is None:
        closing = 'unknown'
    else:
        band = 2.0 * sigma
        if margin > band:
            closing = 'enclosed'
        elif margin < -band:
            closing = 'exceeds_aperture'
        else:
            closing = 'indeterminate'

    return {
        'candidate_index': index,
        'status': status,
        'limitation': limitation,
        'orient_deg': orient,
        'rise_m': rise,
        'remaining_m': remaining,
        'shortfall_m': shortfall,
        'cspace_plan': bool(shortfall is not None and shortfall > 0.0),
        'closing': closing,
        'width_m': width,
        'width_sigma_m': sigma,
        'margin_m': margin,
        'unavailable_reason': reasons,
    }


def run(inputs):
    data = inputs if isinstance(inputs, dict) else {}
    raw_candidates = data.get('candidates')
    if raw_candidates is None:
        raw_candidates = []
    try:
        raw_candidates = list(raw_candidates)
    except TypeError:
        raw_candidates = []
    tcp = _vec(data.get('current_tcp_position_m'), 3)
    joints = _vec(data.get('joint_positions'), 20)
    bounds = _vec(data.get('joint4_bounds_m'), 2)
    if bounds is not None and bounds[0] > bounds[1]:
        bounds = None
    aperture = _scalar(data.get('finger_aperture_full_m'))
    points = _cloud(data.get('object_points'))
    results = [_entry(raw, tcp, joints, bounds, aperture, points) for raw in raw_candidates]
    results.sort(key=lambda r: (_STATUS_ORDER.index(r['status']), _CLOSING_ORDER.index(r['closing'])))
    return {'candidates': results}
