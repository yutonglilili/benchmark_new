import math

FRICTION = 0.6
RIM_INSET = 0.005
SIGMA_FLOOR = 0.01
VERTICAL_CLOSING_THRESHOLD = 0.85


def _finite_vector(raw, size):
    if raw is None:
        return None
    if isinstance(raw, dict):
        names = ['x', 'y', 'z', 'w'][:size]
        raw = [raw.get(name) for name in names]
    try:
        seq = list(raw)
    except TypeError:
        return None
    if len(seq) != size:
        return None
    out = []
    for item in seq:
        try:
            value = float(item)
        except (TypeError, ValueError):
            return None
        if value != value or value in (float('inf'), float('-inf')):
            return None
        out.append(value)
    return out


def _finite_cloud(raw):
    if raw is None:
        return []
    if isinstance(raw, dict):
        raw = raw.get('points', raw.get('object_points'))
        if raw is None:
            return []
    cloud = []
    for item in raw:
        point = _finite_vector(item, 3)
        if point is not None:
            cloud.append(point)
    return cloud


def _accumulate(cloud):
    count = 0
    mean = [0.0, 0.0, 0.0]
    m2 = [0.0, 0.0, 0.0]
    top_z = None
    for point in cloud:
        count += 1
        for axis in range(3):
            delta = point[axis] - mean[axis]
            mean[axis] += delta / float(count)
            m2[axis] += delta * (point[axis] - mean[axis])
        if top_z is None or point[2] > top_z:
            top_z = point[2]
    spread = None
    if count >= 2:
        spread = []
        for axis in range(3):
            variance = m2[axis] / float(count - 1)
            if variance < 0.0:
                variance = 0.0
            spread.append(math.sqrt(variance) / math.sqrt(float(count)))
        spread = tuple(spread)
    return mean, top_z, spread


def _closing_axis(quaternion):
    if quaternion is None:
        return None
    norm_sq = 0.0
    for value in quaternion:
        norm_sq += value * value
    if not math.isfinite(norm_sq) or norm_sq <= 0.0:
        return None
    norm = math.sqrt(norm_sq)
    x = quaternion[0] / norm
    y = quaternion[1] / norm
    z = quaternion[2] / norm
    w = quaternion[3] / norm
    rot = (
        (1.0 - 2.0 * (y * y + z * z), 2.0 * (x * y - z * w), 2.0 * (x * z + y * w)),
        (2.0 * (x * y + z * w), 1.0 - 2.0 * (x * x + z * z), 2.0 * (y * z - x * w)),
        (2.0 * (x * z - y * w), 2.0 * (y * z + x * w), 1.0 - 2.0 * (x * x + y * y)),
    )
    return (rot[0][1], rot[1][1], rot[2][1])


def _margin_reason(n_points, grasp):
    if n_points == 0:
        return 'object_cloud_missing'
    if n_points < 3:
        return 'object_cloud_too_sparse'
    if grasp is None:
        return 'grasp_position_unavailable'
    return None


def _sigma_reason(n_points):
    if n_points == 0:
        return 'object_cloud_missing'
    if n_points < 2:
        return 'object_cloud_too_sparse_for_uncertainty'
    return None


def _side_from_axis(axis):
    if axis is None:
        return 'unresolved'
    if abs(axis[2]) > VERTICAL_CLOSING_THRESHOLD:
        return 'top_and_bottom'
    if abs(axis[0]) >= abs(axis[1]):
        return 'plus_minus_x'
    return 'plus_minus_y'


def run(inputs):
    data = inputs if isinstance(inputs, dict) else {}
    raw = data.get('candidates')
    if isinstance(raw, (list, tuple)):
        candidates = list(raw)
    elif raw is None:
        candidates = []
    else:
        try:
            candidates = list(raw)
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
    if n_points >= 2:
        mean, top_z, spread = _accumulate(cloud)

    records = []
    for order, candidate in enumerate(candidates):
        entry = candidate if isinstance(candidate, dict) else {}
        index = entry.get('index')
        if isinstance(index, bool) or not isinstance(index, int):
            try:
                index = int(index)
            except (TypeError, ValueError):
                index = order

        grasp = _finite_vector(entry.get('grasp_position'), 3)
        quaternion = _finite_vector(entry.get('grasp_quaternion_xyzw'), 4)
        side = _side_from_axis(_closing_axis(quaternion))

        reason_margin = _margin_reason(n_points, grasp)
        reason_sigma = _sigma_reason(n_points)

        margin = None
        drop = None
        offset = None
        if reason_margin is None:
            drop = grasp[2] - mean[2]
            offset = math.hypot(grasp[0] - mean[0], grasp[1] - mean[1])
            margin = min(FRICTION * drop - offset, top_z - grasp[2] - RIM_INSET)

        sigma = None
        if reason_sigma is None:
            sx = spread[0]
            sy = spread[1]
            sz = spread[2]
            sigma = math.sqrt((FRICTION * sz) ** 2 + sz ** 2 + sx ** 2 + sy ** 2 + SIGMA_FLOOR ** 2)

        records.append(
            {
                'index': index,
                'predicted_retention_margin_m': margin,
                'retention_sigma_m': sigma,
                'calibration_n': 0,
                'contact_side': side,
                'mass_center_drop_m': drop,
                'mass_center_horizontal_offset_m': offset,
                'unavailable_reason': {
                    'predicted_retention_margin_m': reason_margin,
                    'retention_sigma_m': reason_sigma,
                    'mass_center_drop_m': reason_margin,
                    'mass_center_horizontal_offset_m': reason_margin,
                },
            }
        )

    return {
        'commanded_lift_m': lift_echo,
        'object_points_used': n_points,
        'candidates': records,
    }
