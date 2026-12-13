import math

CLOSED_TOL_RAD = 0.001
OPEN_TOL_RAD = 0.0005
SLIDING_APERTURE_EPS_RAD = 0.0005
SLIDING_TCP_MOTION_M = 0.005
BAR_RADIUS_MIN_M = 0.001
BAR_RADIUS_MAX_M = 0.06
ESCAPE_RATIO_LIMIT = 2.0
BAR_AXIS_GAP_PARALLEL_LIMIT = 0.985

_REASON_KEYS = (
    'pad_a_aperture_rad', 'pad_b_aperture_rad', 'pad_a_gap_m', 'pad_b_gap_m',
    'aperture_margin_rad', 'aperture_margin_m', 'pad_a_aperture_change_rad',
    'pad_b_aperture_change_rad', 'tcp_motion_m', 'obstructed_pad_count',
    'bar_offset_along_axis_m', 'bar_offset_along_axis_sigma_m',
    'bar_offset_perp_axis_m', 'bar_offset_perp_axis_sigma_m',
    'escape_margin_m', 'escape_margin_sigma_m', 'escape_ratio', 'escape_ratio_sigma',
    'commanded_pad_a_rad', 'commanded_pad_b_rad', 'bar_age_s', 'sample_time_s',
)


def _number(value):
    if value is None or isinstance(value, (bool, str, bytes)):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _vector(value, size):
    if value is None or isinstance(value, (str, bytes)):
        return None
    try:
        items = list(value)
    except TypeError:
        return None
    if len(items) != size:
        return None
    numbers = [_number(item) for item in items]
    if any(number is None for number in numbers):
        return None
    return numbers


def _stroke_state(angle, closed, opened, closed_tol, open_tol):
    if angle is None:
        return 'unknown'
    if angle <= closed + closed_tol:
        return 'closed_limit'
    if angle >= opened - open_tol:
        return 'open_limit'
    return 'obstructed'


def _opening_axis(quaternion):
    norm = math.sqrt(sum(component * component for component in quaternion))
    if norm <= 0.0:
        return None
    x, y, z, w = (component / norm for component in quaternion)
    return [2.0 * (x * y - z * w),
            1.0 - 2.0 * (x * x + z * z),
            2.0 * (y * z + x * w)]


def _label(observation):
    if isinstance(observation, dict):
        name = observation.get('track_id')
        if isinstance(name, str) and name != '':
            return name
    return None


def _pose(sample):
    if not isinstance(sample, dict):
        return None, None
    position = _vector(sample.get('tcp_position_m'), 3)
    quaternion = _vector(sample.get('tcp_quaternion_xyzw'), 4)
    if position is None or quaternion is None:
        return None, None
    if sum(value * value for value in quaternion) <= 0.0:
        return None, None
    return position, quaternion


def run(inputs):
    data = inputs if isinstance(inputs, dict) else {}
    limits = data.get('pad_limits_rad')
    limits = limits if isinstance(limits, dict) else {}
    closed = _number(limits.get('closed_rad'))
    opened = _number(limits.get('open_rad'))
    resolution = _number(limits.get('aperture_resolution_rad'))
    closed = 0.0 if closed is None else closed
    opened = 0.0 if opened is None else opened
    resolution = 0.0 if resolution is None else resolution
    closed_tol = max(CLOSED_TOL_RAD, resolution)
    open_tol = max(OPEN_TOL_RAD, resolution)

    current = data.get('sampled')
    current = current if isinstance(current, dict) else {}
    previous = data.get('previous')
    previous = previous if isinstance(previous, dict) else None

    angle_a = _number(current.get('pad_a_angle_rad'))
    angle_b = _number(current.get('pad_b_angle_rad'))
    state_a = _stroke_state(angle_a, closed, opened, closed_tol, open_tol)
    state_b = _stroke_state(angle_b, closed, opened, closed_tol, open_tol)
    aperture_a = None if angle_a is None else angle_a - closed
    aperture_b = None if angle_b is None else angle_b - closed
    if angle_a is None or angle_b is None:
        obstructed = None
    else:
        obstructed = int(state_a == 'obstructed') + int(state_b == 'obstructed')

    prev_angle_a = _number(previous.get('pad_a_angle_rad')) if previous is not None else None
    prev_angle_b = _number(previous.get('pad_b_angle_rad')) if previous is not None else None
    prev_state_a = _stroke_state(prev_angle_a, closed, opened, closed_tol, open_tol)
    prev_state_b = _stroke_state(prev_angle_b, closed, opened, closed_tol, open_tol)
    prior_any = prev_state_a == 'obstructed' or prev_state_b == 'obstructed'
    prior_both = prev_state_a == 'obstructed' and prev_state_b == 'obstructed'

    calibration = data.get('pad_gap_calibration_m_per_rad')
    calibration = calibration if isinstance(calibration, dict) else {}
    gain_a = _number(calibration.get('pad_a'))
    gain_b = _number(calibration.get('pad_b'))

    gap_a = None
    if aperture_a is not None and gain_a is not None:
        gap_a = aperture_a * gain_a
    gap_b = None
    if aperture_b is not None and gain_b is not None:
        gap_b = aperture_b * gain_b
    margin_rad = None
    if aperture_a is not None and aperture_b is not None:
        margin_rad = min(aperture_a, aperture_b)
    margin_m = None
    if aperture_a is not None and aperture_b is not None and gain_a is not None and gain_b is not None:
        margin_m = min(aperture_a * gain_a, aperture_b * gain_b)

    change_a = None
    if aperture_a is not None and prev_angle_a is not None:
        change_a = aperture_a - (prev_angle_a - closed)
    change_b = None
    if aperture_b is not None and prev_angle_b is not None:
        change_b = aperture_b - (prev_angle_b - closed)

    position, quaternion = _pose(current)
    pose_ok = position is not None and quaternion is not None
    prev_position, prev_quaternion = _pose(previous)
    prev_pose_ok = prev_position is not None and prev_quaternion is not None
    motion = None
    if pose_ok and prev_pose_ok:
        motion = math.sqrt(sum((position[i] - prev_position[i]) ** 2 for i in range(3)))

    bar = current.get('bar_observation')
    bar = bar if isinstance(bar, dict) else None
    center = _vector(bar.get('center_m'), 3) if bar is not None else None
    raw_axis = _vector(bar.get('axis_unit'), 3) if bar is not None else None
    radius = _number(bar.get('radius_m')) if bar is not None else None
    center_sigma = _number(bar.get('center_sigma_m')) if bar is not None else None
    radius_sigma = _number(bar.get('radius_sigma_m')) if bar is not None else None
    axis_norm = math.sqrt(sum(value * value for value in raw_axis)) if raw_axis is not None else 0.0
    bar_valid = (center is not None and raw_axis is not None and axis_norm > 0.0
                 and radius is not None and BAR_RADIUS_MIN_M <= radius <= BAR_RADIUS_MAX_M)
    axis = [value / axis_norm for value in raw_axis] if bar_valid else None

    track_id = _label(bar)
    prev_track_id = _label(previous.get('bar_observation')) if previous is not None else None
    if track_id is not None and prev_track_id is not None:
        track_consistent = track_id == prev_track_id
    else:
        track_consistent = None
    attributable = bar_valid and not (prev_track_id is not None and prev_track_id != track_id)

    tcp_sigma = _number(current.get('tcp_position_sigma_m'))
    offset_sigma = None
    if center_sigma is not None and tcp_sigma is not None:
        offset_sigma = math.hypot(center_sigma, tcp_sigma)

    along = None
    perp = None
    axis_y = None
    if bar_valid and pose_ok:
        opening = _opening_axis(quaternion)
        offset = [center[i] - position[i] for i in range(3)]
        along = sum(offset[i] * axis[i] for i in range(3))
        axis_y = sum(axis[i] * opening[i] for i in range(3))
        perp = sum(offset[i] * opening[i] for i in range(3)) - along * axis_y

    geometry_missing = not bar_valid
    correspondence_missing = prev_track_id is not None and prev_track_id != track_id
    pose_missing = not pose_ok
    parallel_bad = axis_y is not None and abs(axis_y) > BAR_AXIS_GAP_PARALLEL_LIMIT

    if geometry_missing:
        reason_along = 'bar_geometry_missing'
    elif correspondence_missing:
        reason_along = 'bar_correspondence_unavailable'
    elif pose_missing:
        reason_along = 'tcp_pose_missing'
    else:
        reason_along = None

    reason_along_sigma = reason_along
    if reason_along_sigma is None:
        if center_sigma is None:
            reason_along_sigma = 'bar_geometry_uncertainty_missing'
        elif tcp_sigma is None:
            reason_along_sigma = 'tcp_position_uncertainty_missing'

    reason_perp = reason_along
    if reason_perp is None and parallel_bad:
        reason_perp = 'bar_axis_parallel_to_gap'

    reason_perp_sigma = reason_perp
    if reason_perp_sigma is None:
        if center_sigma is None:
            reason_perp_sigma = 'bar_geometry_uncertainty_missing'
        elif tcp_sigma is None:
            reason_perp_sigma = 'tcp_position_uncertainty_missing'

    along_sigma = offset_sigma if reason_along_sigma is None else None
    perp_sigma = offset_sigma if reason_perp_sigma is None else None

    escape_margin = None
    escape_ratio = None
    if reason_perp is None:
        escape_margin = 2.0 * radius - abs(perp)
        escape_ratio = abs(perp) / radius

    reason_sigma = reason_perp_sigma
    margin_sigma = None
    ratio_sigma = None
    if reason_sigma is None:
        if radius_sigma is None:
            reason_sigma = 'bar_radius_uncertainty_missing'
        else:
            margin_sigma = math.hypot(offset_sigma, 2.0 * radius_sigma)
            ratio_sigma = math.sqrt((offset_sigma / radius) ** 2
                                    + (abs(perp) * radius_sigma / (radius * radius)) ** 2)

    sample_time = _number(current.get('timestamp_s'))
    bar_time = _number(current.get('bar_observation_time_s'))
    bar_age = None
    if sample_time is None:
        reason_age = 'timestamp_missing'
    elif bar_time is None:
        reason_age = 'bar_time_missing'
    else:
        bar_age = sample_time - bar_time
        reason_age = None

    commanded = data.get('commanded_pad_aperture_rad')
    commanded = commanded if isinstance(commanded, dict) else {}
    commanded_a = _number(commanded.get('pad_a'))
    commanded_b = _number(commanded.get('pad_b'))

    if angle_a is None or angle_b is None:
        state = 'unknown'
        state_reason = 'finger_telemetry_missing'
    elif obstructed == 0:
        if prior_any:
            state = 'escaped'
            state_reason = 'no_pad_obstructed_after_prior_obstruction'
        else:
            state = 'unloaded'
            state_reason = 'no_pad_obstructed_without_prior_obstruction'
    elif obstructed == 1:
        if prior_both:
            state = 'sliding'
            state_reason = 'one_pad_stroke_end_after_both_obstructed'
        elif (attributable and axis_y is not None and abs(axis_y) <= BAR_AXIS_GAP_PARALLEL_LIMIT
              and escape_ratio is not None and escape_ratio >= ESCAPE_RATIO_LIMIT):
            state = 'sliding'
            state_reason = 'bar_axis_beyond_pad_face'
        else:
            state = 'unknown'
            state_reason = 'one_pad_obstructed_without_prior_engagement'
    else:
        geometry_escape = (attributable and axis_y is not None
                           and abs(axis_y) <= BAR_AXIS_GAP_PARALLEL_LIMIT
                           and escape_ratio is not None and escape_ratio >= ESCAPE_RATIO_LIMIT)
        rate_escape = (prior_both and motion is not None and motion >= SLIDING_TCP_MOTION_M
                       and ((change_a is not None and change_a <= -SLIDING_APERTURE_EPS_RAD)
                            or (change_b is not None and change_b <= -SLIDING_APERTURE_EPS_RAD)))
        if geometry_escape:
            state = 'sliding'
            state_reason = 'bar_axis_beyond_pad_face'
        elif rate_escape:
            state = 'sliding'
            state_reason = 'aperture_narrowed_with_tcp_advance'
        else:
            state = 'engaged'
            state_reason = 'both_pads_obstructed'

    contact_a = current.get('pad_a_contact')
    contact_a = contact_a if isinstance(contact_a, bool) else None
    contact_b = current.get('pad_b_contact')
    contact_b = contact_b if isinstance(contact_b, bool) else None
    if angle_a is None or angle_b is None:
        basis = None
    elif (contact_a is not None and contact_b is not None
          and contact_a == (state_a == 'obstructed')
          and contact_b == (state_b == 'obstructed')):
        basis = 'measured_contact'
    else:
        basis = 'inferred_geometry'

    reasons = dict((key, None) for key in _REASON_KEYS)
    reasons['pad_a_aperture_rad'] = None if aperture_a is not None else 'finger_telemetry_missing'
    reasons['pad_b_aperture_rad'] = None if aperture_b is not None else 'finger_telemetry_missing'
    if aperture_a is None:
        reasons['pad_a_gap_m'] = 'finger_telemetry_missing'
    elif gain_a is None:
        reasons['pad_a_gap_m'] = 'pad_gap_calibration_missing'
    if aperture_b is None:
        reasons['pad_b_gap_m'] = 'finger_telemetry_missing'
    elif gain_b is None:
        reasons['pad_b_gap_m'] = 'pad_gap_calibration_missing'
    reasons['aperture_margin_rad'] = None if margin_rad is not None else 'finger_telemetry_missing'
    if aperture_a is None or aperture_b is None:
        reasons['aperture_margin_m'] = 'finger_telemetry_missing'
    elif gain_a is None or gain_b is None:
        reasons['aperture_margin_m'] = 'pad_gap_calibration_missing'
    if aperture_a is None:
        reasons['pad_a_aperture_change_rad'] = 'finger_telemetry_missing'
    elif prev_angle_a is None:
        reasons['pad_a_aperture_change_rad'] = 'previous_finger_telemetry_missing'
    if aperture_b is None:
        reasons['pad_b_aperture_change_rad'] = 'finger_telemetry_missing'
    elif prev_angle_b is None:
        reasons['pad_b_aperture_change_rad'] = 'previous_finger_telemetry_missing'
    if not pose_ok:
        reasons['tcp_motion_m'] = 'tcp_pose_missing'
    elif not prev_pose_ok:
        reasons['tcp_motion_m'] = 'previous_tcp_pose_missing'
    reasons['obstructed_pad_count'] = None if obstructed is not None else 'finger_telemetry_missing'
    reasons['bar_offset_along_axis_m'] = reason_along
    reasons['bar_offset_along_axis_sigma_m'] = reason_along_sigma
    reasons['bar_offset_perp_axis_m'] = reason_perp
    reasons['bar_offset_perp_axis_sigma_m'] = reason_perp_sigma
    reasons['escape_margin_m'] = reason_perp
    reasons['escape_margin_sigma_m'] = reason_sigma
    reasons['escape_ratio'] = reason_perp
    reasons['escape_ratio_sigma'] = reason_sigma
    reasons['commanded_pad_a_rad'] = None if commanded_a is not None else 'commanded_aperture_missing'
    reasons['commanded_pad_b_rad'] = None if commanded_b is not None else 'commanded_aperture_missing'
    reasons['bar_age_s'] = reason_age
    reasons['sample_time_s'] = None if sample_time is not None else 'timestamp_missing'

    return {
        'state': state,
        'state_reason': state_reason,
        'basis': basis,
        'track_id': track_id,
        'track_consistent': track_consistent,
        'pad_a_aperture_rad': aperture_a,
        'pad_b_aperture_rad': aperture_b,
        'pad_a_state': state_a,
        'pad_b_state': state_b,
        'obstructed_pad_count': obstructed,
        'contact_pad_a': contact_a,
        'contact_pad_b': contact_b,
        'commanded_pad_a_rad': commanded_a,
        'commanded_pad_b_rad': commanded_b,
        'pad_a_aperture_change_rad': change_a,
        'pad_b_aperture_change_rad': change_b,
        'tcp_motion_m': motion,
        'aperture_margin_rad': margin_rad,
        'pad_a_gap_m': gap_a,
        'pad_b_gap_m': gap_b,
        'aperture_margin_m': margin_m,
        'bar_offset_along_axis_m': along if reason_along is None else None,
        'bar_offset_along_axis_sigma_m': along_sigma,
        'bar_offset_perp_axis_m': perp if reason_perp is None else None,
        'bar_offset_perp_axis_sigma_m': perp_sigma,
        'escape_margin_m': escape_margin,
        'escape_margin_sigma_m': margin_sigma,
        'escape_ratio': escape_ratio,
        'escape_ratio_sigma': ratio_sigma,
        'bar_age_s': bar_age,
        'sample_time_s': sample_time,
        'unavailable_reason': reasons,
    }
