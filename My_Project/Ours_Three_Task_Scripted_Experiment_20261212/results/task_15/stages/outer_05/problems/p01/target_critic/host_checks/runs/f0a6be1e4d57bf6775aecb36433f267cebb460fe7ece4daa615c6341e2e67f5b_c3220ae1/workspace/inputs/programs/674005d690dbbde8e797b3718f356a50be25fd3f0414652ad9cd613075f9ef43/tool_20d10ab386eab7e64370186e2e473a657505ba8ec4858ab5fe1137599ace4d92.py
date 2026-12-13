import math

FRICTION = 0.60
RIM_INSET_M = 0.005
SIGMA_FLOOR_M = 0.010
TOP_BOTTOM_AXIS = 0.85
MIN_POINTS_MARGIN = 3
MIN_POINTS_SIGMA = 2
CALIBRATION_N = 0


def _vec(value, size):
    if value is None:
        return None
    if isinstance(value, dict):
        keys = ('x', 'y', 'z', 'w') if size == 4 else ('x', 'y', 'z')
        value = [value.get(key) for key in keys]
    try:
        seq = list(value)
    except TypeError:
        return None
    if len(seq) != size:
        return None
    result = []
    for item in seq:
        try:
            number = float(item)
        except (TypeError, ValueError):
            return None
        if not math.isfinite(number):
            return None
        result.append(number)
    return result


def _finite_cloud(raw):
    if raw is None:
        return []
    if isinstance(raw, dict):
        raw = raw.get('points', raw.get('object_points'))
        if raw is None:
            return []
    try:
        items = list(raw)
    except TypeError:
        return []
    cloud = []
    for item in items:
        point = _vec(item, 3)
        if point is not None:
            cloud.append(point)
    return cloud


def _stats(cloud):
    count = len(cloud)
    try:
        import numpy as np
    except Exception:
        np = None
    if np is not None:
        array = np.array(cloud, dtype=float)
        centre = array.mean(axis=0)
        cx = float(centre[0])
        cy = float(centre[1])
        cz = float(centre[2])
        top_z = float(array[:, 2].max())
        spread = None
        if count >= 2:
            dev = array - centre
            var = (dev * dev).sum(axis=0) / float(count - 1)
            scaled = np.sqrt(var) / math.sqrt(float(count))
            spread = (float(scaled[0]), float(scaled[1]), float(scaled[2]))
        return (cx, cy, cz), top_z, spread
    xs = [p[0] for p in cloud]
    ys = [p[1] for p in cloud]
    zs = [p[2] for p in cloud]
    cx = sum(xs) / float(count)
    cy = sum(ys) / float(count)
    cz = sum(zs) / float(count)
    top_z = max(zs)
    spread = None
    if count >= 2:
        def _scaled(values, centre_value):
            acc = 0.0
            for value in values:
                diff = value - centre_value
                acc += diff * diff
            return math.sqrt(acc / float(count - 1)) / math.sqrt(float(count))

        spread = (_scaled(xs, cx), _scaled(ys, cy), _scaled(zs, cz))
    return (cx, cy, cz), top_z, spread


def _contact_side(quaternion):
    if quaternion is None:
        return 'unresolved'
    norm = 0.0
    for value in quaternion:
        norm += value * value
    norm = math.sqrt(norm)
    if not math.isfinite(norm) or norm <= 0.0:
        return 'unresolved'
    x = quaternion[0] / norm
    y = quaternion[1] / norm
    z = quaternion[2] / norm
    w = quaternion[3] / norm
    bx = 2.0 * (x * y - w * z)
    by = 1.0 - 2.0 * (x * x + z * z)
    bz = 2.0 * (y * z + w * x)
    if abs(bz) > TOP_BOTTOM_AXIS:
        return 'top_and_bottom'
    if abs(bx) >= abs(by):
        return 'plus_minus_x'
    return 'plus_minus_y'


def run(inputs):
    data = inputs if isinstance(inputs, dict) else {}
    raw_candidates = data.get('candidates')
    if isinstance(raw_candidates, (list, tuple)):
        candidates = list(raw_candidates)
    elif raw_candidates is None:
        candidates = []
    else:
        try:
            candidates = list(raw_candidates)
        except TypeError:
            candidates = []

    cloud = _finite_cloud(data.get('object_points'))
    n_points = len(cloud)

    lift = data.get('commanded_lift_m')
    try:
        lift_echo = float(lift)
    except (TypeError, ValueError):
        lift_echo = lift

    mean = None
    top_z = None
    spread = None
    if n_points >= MIN_POINTS_SIGMA:
        mean, top_z, spread = _stats(cloud)

    out = []
    for order, candidate in enumerate(candidates):
        entry = candidate if isinstance(candidate, dict) else {}
        index = entry.get('index')
        if isinstance(index, bool) or not isinstance(index, int):
            try:
                index = int(index)
            except (TypeError, ValueError):
                index = order
        grasp = _vec(entry.get('grasp_position'), 3)
        quaternion = _vec(entry.get('grasp_quaternion_xyzw'), 4)
        side = _contact_side(quaternion)

        margin = None
        sigma = None
        drop = None
        offset = None
        reason_margin = None
        reason_sigma = None
        reason_drop = None
        reason_offset = None

        if n_points == 0:
            reason_margin = 'object_cloud_missing'
            reason_sigma = 'object_cloud_missing'
            reason_drop = 'object_cloud_missing'
            reason_offset = 'object_cloud_missing'
        else:
            if n_points < MIN_POINTS_SIGMA:
                reason_sigma = 'object_cloud_too_sparse_for_uncertainty'
            if n_points < MIN_POINTS_MARGIN:
                reason_margin = 'object_cloud_too_sparse'
                reason_drop = 'object_cloud_too_sparse'
                reason_offset = 'object_cloud_too_sparse'
            elif grasp is None:
                reason_margin = 'grasp_position_unavailable'
                reason_drop = 'grasp_position_unavailable'
                reason_offset = 'grasp_position_unavailable'
            else:
                drop = grasp[2] - mean[2]
                offset = math.hypot(grasp[0] - mean[0], grasp[1] - mean[1])
                cone = FRICTION * drop - offset
                capture = top_z - grasp[2] - RIM_INSET_M
                margin = min(cone, capture)
            if n_points >= MIN_POINTS_SIGMA:
                sx = spread[0]
                sy = spread[1]
                sz = spread[2]
                sigma = math.sqrt(
                    (FRICTION * sz) * (FRICTION * sz)
                    + sz * sz
                    + sx * sx
                    + sy * sy
                    + SIGMA_FLOOR_M * SIGMA_FLOOR_M
                )

        out.append(
            {
                'index': index,
                'predicted_retention_margin_m': margin,
                'retention_sigma_m': sigma,
                'calibration_n': CALIBRATION_N,
                'contact_side': side,
                'mass_center_drop_m': drop,
                'mass_center_horizontal_offset_m': offset,
                'unavailable_reason': {
                    'predicted_retention_margin_m': reason_margin,
                    'retention_sigma_m': reason_sigma,
                    'mass_center_drop_m': reason_drop,
                    'mass_center_horizontal_offset_m': reason_offset,
                },
            }
        )

    return {
        'commanded_lift_m': lift_echo,
        'object_points_used': n_points,
        'candidates': out,
    }
