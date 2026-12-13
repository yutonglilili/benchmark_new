import math

_SLAB_HALF_M = 0.01
_DEGENERATE_M = 1e-6
_PATCH_N = 40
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
    ax, ay, az, aw = (c / na for c in qa)
    bx, by, bz, bw = (c / nb for c in qb)
    cw, cx, cy, cz = bw, -bx, -by, -bz
    w = aw * cw - ax * cx - ay * cy - az * cz
    x = aw * cx + ax * cw + ay * cz - az * cy
    y = aw * cy - ax * cz + ay * cw + az * cx
    z = aw * cz + ax * cy - ay * cx + az * cw
    vnorm = math.sqrt(x * x + y * y + z * z)
    return math.degrees(2.0 * math.atan2(vnorm, abs(w)))


def _width(points, grasp, axis):
    if grasp is None or axis is None:
        return None, 'no_points'
    slab = [p for p in points if abs(p[2] - grasp[2]) <= _SLAB_HALF_M]
    if len(slab) < 3:
        patch = sorted(points, key=lambda p: abs(p[2] - grasp[2]))[:_PATCH_N]
        if len(patch) < 3:
            return None, 'few_points'
        slab = patch
    proj = [
        (p[0] - grasp[0]) * axis[0] + (p[1] - grasp[1]) * axis[1] + (p[2] - grasp[2]) * axis[2]
        for p in slab
    ]
    span = max(proj) - min(proj)
    if not math.isfinite(span) or span < 0.0:
        return None, 'few_points'
    return span, None


def _verdict(pose_ok, degenerate, orient, tcp, joints, bounds, shortfall):
    table = []
    if not pose_ok:
        table.append((0, 'no_pose'))
    if degenerate:
        table.append((1, 'degenerate'))
    if tcp is None:
        table.append((2, 'no_tcp'))
    if joints is None:
        table.append((3, 'no_joints'))
    if bounds is None:
        table.append((4, 'no_bounds'))
    if orient is None:
        table.append((5, 'orient'))
    if table:
        return 'unknown', min(table)[1]
    if shortfall > 0.0:
        return 'unrealizable', 'lift_budget'
    return 'realizable', 'none'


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

    pose_ok = pregrasp is not None and grasp is not None
    degenerate = bool(pose_ok and _dist(pregrasp, grasp) <= _DEGENERATE_M)

    orient = None
    if degenerate:
        orient_reason = 'degenerate'
    elif q_pre is not None and q_gr is not None:
        orient = _angle_deg(q_pre, q_gr)
        orient_reason = None if orient is not None else 'orient'
    else:
        orient_reason = 'orient'

    rise = None
    if not pose_ok or tcp is None:
        rise_reason = 'no_tcp'
    elif joints is None:
        rise_reason = 'no_joints'
    else:
        rise_reason = None
        rise = pregrasp[2] - tcp[2]

    remaining = None
    if joints is None:
        remaining_reason = 'no_joints'
    elif bounds is None:
        remaining_reason = 'no_bounds'
    else:
        remaining_reason = None
        lift = min(max(joints[3], bounds[0]), bounds[1])
        if rise is not None and rise < 0.0:
            remaining = lift - bounds[0]
        else:
            remaining = bounds[1] - lift

    shortfall = None
    if not pose_ok or tcp is None:
        shortfall_reason = 'no_tcp'
    elif joints is None:
        shortfall_reason = 'no_joints'
    elif bounds is None:
        shortfall_reason = 'no_bounds'
    else:
        shortfall_reason = None
        shortfall = max(0.0, rise - remaining)

    status, limitation = _verdict(
        pose_ok, degenerate, orient, tcp, joints, bounds, shortfall
    )

    width = None
    sigma = None
    margin = None
    if points is None:
        width_reason = 'no_points'
        margin_reason = 'no_points'
    else:
        axis = _opening_axis(q_gr) if q_gr is not None else None
        if axis is None:
            axis = (0.0, 1.0, 0.0)
        width, width_reason = _width(points, grasp, axis)
        if width is None:
            margin_reason = width_reason
        else:
            sigma = 0.0
            if aperture is None:
                margin_reason = 'no_aperture'
            else:
                margin_reason = None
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

    reasons = {
        'orient_deg': orient_reason,
        'rise_m': rise_reason,
        'remaining_m': remaining_reason,
        'shortfall_m': shortfall_reason,
        'width_m': width_reason,
        'margin_m': margin_reason,
    }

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
