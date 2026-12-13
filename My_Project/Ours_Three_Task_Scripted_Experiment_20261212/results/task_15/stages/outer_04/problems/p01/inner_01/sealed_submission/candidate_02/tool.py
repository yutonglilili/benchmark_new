import math

FRICTION_COEFFICIENT = 0.6
RIM_INSET_M = 0.005
SIGMA_MODEL_FLOOR_M = 0.01
TOP_AND_BOTTOM_AXIS_THRESHOLD = 0.85
MIN_POINTS_FOR_MARGIN = 3
MIN_POINTS_FOR_SIGMA = 2
PUBLISHED_CALIBRATION_N = 0

REASON_CLOUD_MISSING = 'object_cloud_missing'
REASON_CLOUD_SPARSE = 'object_cloud_too_sparse'
REASON_CLOUD_SPARSE_SIGMA = 'object_cloud_too_sparse_for_uncertainty'
REASON_NO_GRASP = 'grasp_position_unavailable'


def _numbers(raw, size):
    if raw is None:
        return None
    if isinstance(raw, dict):
        if size == 3:
            raw = [raw.get('x'), raw.get('y'), raw.get('z')]
        else:
            raw = [raw.get('x'), raw.get('y'), raw.get('z'), raw.get('w')]
    if not isinstance(raw, (list, tuple)):
        try:
            raw = list(raw)
        except TypeError:
            return None
    if len(raw) != size:
        return None
    values = []
    for item in raw:
        if isinstance(item, bool):
            return None
        try:
            value = float(item)
        except (TypeError, ValueError):
            return None
        if math.isnan(value) or math.isinf(value):
            return None
        values.append(value)
    return values


def _finite_cloud(points):
    if points is None:
        return []
    if isinstance(points, dict):
        points = points.get('points', points.get('object_points'))
        if points is None:
            return []
    try:
        iterator = iter(points)
    except TypeError:
        return []
    cloud = []
    for item in iterator:
        point = _numbers(item, 3)
        if point is not None:
            cloud.append((point[0], point[1], point[2]))
    return cloud


def _centre_and_top(cloud):
    count = float(len(cloud))
    xs = [p[0] for p in cloud]
    ys = [p[1] for p in cloud]
    zs = [p[2] for p in cloud]
    centre = (sum(xs) / count, sum(ys) / count, sum(zs) / count)
    return centre, max(zs), xs, ys, zs


def _scaled_sample_spread(values, centre_value):
    count = float(len(values))
    acc = 0.0
    for value in values:
        diff = value - centre_value
        acc += diff * diff
    return math.sqrt(acc / (count - 1.0)) / math.sqrt(count)


def _contact_side(quaternion):
    if quaternion is None:
        return 'unresolved'
    norm = math.sqrt(
        quaternion[0] * quaternion[0]
        + quaternion[1] * quaternion[1]
        + quaternion[2] * quaternion[2]
        + quaternion[3] * quaternion[3]
    )
    if not math.isfinite(norm) or norm <= 0.0:
        return 'unresolved'
    x = quaternion[0] / norm
    y = quaternion[1] / norm
    z = quaternion[2] / norm
    w = quaternion[3] / norm
    axis_x = 2.0 * (x * y - w * z)
    axis_y = 1.0 - 2.0 * (x * x + z * z)
    axis_z = 2.0 * (y * z + w * x)
    if abs(axis_z) > TOP_AND_BOTTOM_AXIS_THRESHOLD:
        return 'top_and_bottom'
    if abs(axis_x) >= abs(axis_y):
        return 'plus_minus_x'
    return 'plus_minus_y'


def _margin_columns(n_points, grasp):
    if n_points == 0:
        return REASON_CLOUD_MISSING, REASON_CLOUD_MISSING, REASON_CLOUD_MISSING, REASON_CLOUD_MISSING
    if n_points < MIN_POINTS_FOR_MARGIN:
        return REASON_CLOUD_SPARSE, REASON_CLOUD_SPARSE, REASON_CLOUD_SPARSE, _sigma_reason(n_points)
    if grasp is None:
        return REASON_NO_GRASP, REASON_NO_GRASP, REASON_NO_GRASP, _sigma_reason(n_points)
    return None, None, None, _sigma_reason(n_points)


def _sigma_reason(n_points):
    if n_points == 0:
        return REASON_CLOUD_MISSING
    if n_points < MIN_POINTS_FOR_SIGMA:
        return REASON_CLOUD_SPARSE_SIGMA
    return None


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

    centre = None
    top_z = None
    spread = None
    if n_points >= MIN_POINTS_FOR_SIGMA:
        centre, top_z, xs, ys, zs = _centre_and_top(cloud)
        spread = (
            _scaled_sample_spread(xs, centre[0]),
            _scaled_sample_spread(ys, centre[1]),
            _scaled_sample_spread(zs, centre[2]),
        )

    records = []
    for order, candidate in enumerate(candidates):
        entry = candidate if isinstance(candidate, dict) else {}
        index = entry.get('index')
        if isinstance(index, bool) or not isinstance(index, int):
            try:
                index = int(index)
            except (TypeError, ValueError):
                index = order
        grasp = _numbers(entry.get('grasp_position'), 3)
        quaternion = _numbers(entry.get('grasp_quaternion_xyzw'), 4)
        side = _contact_side(quaternion)

        margin = None
        sigma = None
        drop = None
        offset = None

        reason_margin, reason_drop, reason_offset, reason_sigma = _margin_columns(n_points, grasp)

        if reason_margin is None:
            drop = grasp[2] - centre[2]
            offset = math.hypot(grasp[0] - centre[0], grasp[1] - centre[1])
            cone_margin = FRICTION_COEFFICIENT * drop - offset
            capture_margin = top_z - grasp[2] - RIM_INSET_M
            margin = cone_margin if cone_margin <= capture_margin else capture_margin

        if reason_sigma is None:
            sx = spread[0]
            sy = spread[1]
            sz = spread[2]
            sigma = math.sqrt(
                (FRICTION_COEFFICIENT * sz) ** 2
                + sz ** 2
                + sx ** 2
                + sy ** 2
                + SIGMA_MODEL_FLOOR_M ** 2
            )

        records.append(
            {
                'index': index,
                'predicted_retention_margin_m': margin,
                'retention_sigma_m': sigma,
                'calibration_n': PUBLISHED_CALIBRATION_N,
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
        'candidates': records,
    }
