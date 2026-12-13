import math

_TOL_CLOSED = 0.001
_TOL_OPEN = 0.0005
_EPS_APERTURE = 0.0005
_EPS_TCP = 0.005
_RADIUS_MIN = 0.001
_RADIUS_MAX = 0.06
_RATIO_LIMIT = 2.0
_PARALLEL_LIMIT = 0.985

_ALONG_ORDER = ('bar_geometry_missing', 'bar_correspondence_unavailable', 'tcp_pose_missing')
_PERP_ORDER = _ALONG_ORDER + ('bar_axis_parallel_to_gap',)
_SIG_ALONG_ORDER = _ALONG_ORDER + ('bar_geometry_uncertainty_missing', 'tcp_position_uncertainty_missing')
_SIG_PERP_ORDER = _PERP_ORDER + ('bar_geometry_uncertainty_missing', 'tcp_position_uncertainty_missing')
_SIG_RATIO_ORDER = _SIG_PERP_ORDER + ('bar_radius_uncertainty_missing',)

_REASON_KEYS = (
    'pad_a_aperture_rad', 'pad_b_aperture_rad', 'pad_a_gap_m', 'pad_b_gap_m',
    'aperture_margin_rad', 'aperture_margin_m', 'pad_a_aperture_change_rad',
    'pad_b_aperture_change_rad', 'tcp_motion_m', 'obstructed_pad_count',
    'bar_offset_along_axis_m', 'bar_offset_along_axis_sigma_m',
    'bar_offset_perp_axis_m', 'bar_offset_perp_axis_sigma_m',
    'escape_margin_m', 'escape_margin_sigma_m', 'escape_ratio', 'escape_ratio_sigma',
    'commanded_pad_a_rad', 'commanded_pad_b_rad', 'bar_age_s', 'sample_time_s',
)


def _scalar(value):
    if value is None or isinstance(value, (bool, str, bytes)):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _seq(value, size):
    if value is None or isinstance(value, (str, bytes)):
        return None
    try:
        raw = list(value)
    except TypeError:
        return None
    if len(raw) != size:
        return None
    out = []
    for item in raw:
        number = _scalar(item)
        if number is None:
            return None
        out.append(number)
    return out


def _band(angle, closed, opened, ctol, otol):
    if angle is None:
        return 'unknown'
    if angle <= closed + ctol:
        return 'closed_limit'
    if angle >= opened - otol:
        return 'open_limit'
    return 'obstructed'


def _y_axis(quaternion):
    x, y, z, w = quaternion
    norm = math.sqrt(x * x + y * y + z * z + w * w)
    x, y, z, w = x / norm, y / norm, z / norm, w / norm
    return (2.0 * (x * y - z * w), 1.0 - 2.0 * (x * x + z * z), 2.0 * (y * z + x * w))


def _tag(observation):
    if isinstance(observation, dict):
        label = observation.get('track_id')
        if isinstance(label, str) and label:
            return label
    return None


def _pick(flags, order):
    for name in order:
        if flags.get(name):
            return name
    return None


def run(inputs):
    data = inputs if isinstance(inputs, dict) else {}
    limits = data.get('pad_limits_rad')
    limits = limits if isinstance(limits, dict) else {}
    closed = _scalar(limits.get('closed_rad'))
    opened = _scalar(limits.get('open_rad'))
    resolution = _scalar(limits.get('aperture_resolution_rad'))
    closed = 0.0 if closed is None else closed
    opened = 0.0 if opened is None else opened
    resolution = 0.0 if resolution is None else resolution
    ctol = max(_TOL_CLOSED, resolution)
    otol = max(_TOL_OPEN, resolution)

    sample = data.get('sampled')
    sample = sample if isinstance(sample, dict) else {}
    before = data.get('previous')
    before = before if isinstance(before, dict) else None

    angle_a = _scalar(sample.get('pad_a_angle_rad'))
    angle_b = _scalar(sample.get('pad_b_angle_rad'))
    band_a = _band(angle_a, closed, opened, ctol, otol)
    band_b = _band(angle_b, closed, opened, ctol, otol)
    ap_a = None if angle_a is None else angle_a - closed
    ap_b = None if angle_b is None else angle_b - closed
    if angle_a is None or angle_b is None:
        count = None
    else:
        count = int(band_a == 'obstructed') + int(band_b == 'obstructed')

    prev_angle_a = _scalar(before.get('pad_a_angle_rad')) if before else None
    prev_angle_b = _scalar(before.get('pad_b_angle_rad')) if before else None
    prev_band_a = _band(prev_angle_a, closed, opened, ctol, otol)
    prev_band_b = _band(prev_angle_b, closed, opened, ctol, otol)
    held_any = prev_band_a == 'obstructed' or prev_band_b == 'obstructed'
    held_both = prev_band_a == 'obstructed' and prev_band_b == 'obstructed'

    gains = data.get('pad_gap_calibration_m_per_rad')
    gains = gains if isinstance(gains, dict) else {}
    gain_a = _scalar(gains.get('pad_a'))
    gain_b = _scalar(gains.get('pad_b'))

    gap_a = None
    if ap_a is not None and gain_a is not None:
        gap_a = ap_a * gain_a
    gap_b = None
    if ap_b is not None and gain_b is not None:
        gap_b = ap_b * gain_b
    margin_rad = None
    if ap_a is not None and ap_b is not None:
        margin_rad = min(ap_a, ap_b)
    margin_m = None
    if ap_a is not None and ap_b is not None and gain_a is not None and gain_b is not None:
        margin_m = min(ap_a * gain_a, ap_b * gain_b)

    change_a = None
    if ap_a is not None and prev_angle_a is not None:
        change_a = ap_a - (prev_angle_a - closed)
    change_b = None
    if ap_b is not None and prev_angle_b is not None:
        change_b = ap_b - (prev_angle_b - closed)

    pos = _seq(sample.get('tcp_position_m'), 3)
    quat = _seq(sample.get('tcp_quaternion_xyzw'), 4)
    pose_ok = pos is not None and quat is not None and any(abs(c) > 0.0 for c in quat)
    p_pos = _seq(before.get('tcp_position_m'), 3) if before else None
    p_quat = _seq(before.get('tcp_quaternion_xyzw'), 4) if before else None
    prev_pose_ok = p_pos is not None and p_quat is not None and any(abs(c) > 0.0 for c in p_quat)
    motion = None
    if pose_ok and prev_pose_ok:
        motion = math.sqrt(sum((pos[i] - p_pos[i]) ** 2 for i in range(3)))

    bar = sample.get('bar_observation')
    bar = bar if isinstance(bar, dict) else None
    center = _seq(bar.get('center_m'), 3) if bar else None
    raw_axis = _seq(bar.get('axis_unit'), 3) if bar else None
    radius = _scalar(bar.get('radius_m')) if bar else None
    center_sigma = _scalar(bar.get('center_sigma_m')) if bar else None
    radius_sigma = _scalar(bar.get('radius_sigma_m')) if bar else None
    length = math.sqrt(sum(c * c for c in raw_axis)) if raw_axis is not None else 0.0
    bar_ok = (center is not None and raw_axis is not None and length > 0.0
              and radius is not None and _RADIUS_MIN <= radius <= _RADIUS_MAX)
    unit = [c / length for c in raw_axis] if bar_ok else None

    track = _tag(bar)
    prev_track = _tag(before.get('bar_observation')) if before else None
    if track is not None and prev_track is not None:
        consistent = track == prev_track
    else:
        consistent = None
    attributable = bar_ok and not (prev_track is not None and prev_track != track)

    tcp_sigma = _scalar(sample.get('tcp_position_sigma_m'))
    offset_sigma = None
    if center_sigma is not None and tcp_sigma is not None:
        offset_sigma = math.hypot(center_sigma, tcp_sigma)

    along = None
    perp = None
    axis_y = None
    if bar_ok and pose_ok:
        opening = _y_axis(quat)
        delta = [center[i] - pos[i] for i in range(3)]
        along = sum(delta[i] * unit[i] for i in range(3))
        axis_y = sum(unit[i] * opening[i] for i in range(3))
        perp = sum(delta[i] * opening[i] for i in range(3)) - along * axis_y

    flags = {
        'bar_geometry_missing': not bar_ok,
        'bar_correspondence_unavailable': prev_track is not None and prev_track != track,
        'tcp_pose_missing': not pose_ok,
        'bar_axis_parallel_to_gap': axis_y is not None and abs(axis_y) > _PARALLEL_LIMIT,
        'bar_geometry_uncertainty_missing': center_sigma is None,
        'tcp_position_uncertainty_missing': tcp_sigma is None,
        'bar_radius_uncertainty_missing': radius_sigma is None,
    }

    reason_along = _pick(flags, _ALONG_ORDER)
    reason_along_sigma = _pick(flags, _SIG_ALONG_ORDER)
    reason_perp = _pick(flags, _PERP_ORDER)
    reason_perp_sigma = _pick(flags, _SIG_PERP_ORDER)
    reason_escape = reason_perp
    reason_sigma = _pick(flags, _SIG_RATIO_ORDER)

    along_value = along if reason_along is None else None
    along_sigma = offset_sigma if reason_along_sigma is None else None
    perp_value = perp if reason_perp is None else None
    perp_sigma = offset_sigma if reason_perp_sigma is None else None

    escape_margin = None
    escape_ratio = None
    if reason_escape is None:
        escape_margin = 2.0 * radius - abs(perp)
        escape_ratio = abs(perp) / radius

    margin_sigma = None
    ratio_sigma = None
    if reason_sigma is None:
        margin_sigma = math.hypot(offset_sigma, 2.0 * radius_sigma)
        ratio_sigma = math.sqrt((offset_sigma / radius) ** 2
                                + (abs(perp) * radius_sigma / (radius * radius)) ** 2)

    sample_time = _scalar(sample.get('timestamp_s'))
    bar_time = _scalar(sample.get('bar_observation_time_s'))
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
    cmd_a = _scalar(commanded.get('pad_a'))
    cmd_b = _scalar(commanded.get('pad_b'))

    contact_a = sample.get('pad_a_contact')
    contact_a = contact_a if isinstance(contact_a, bool) else None
    contact_b = sample.get('pad_b_contact')
    contact_b = contact_b if isinstance(contact_b, bool) else None
    if angle_a is None or angle_b is None:
        basis = None
    elif (contact_a is not None and contact_b is not None
          and contact_a == (band_a == 'obstructed')
          and contact_b == (band_b == 'obstructed')):
        basis = 'measured_contact'
    else:
        basis = 'inferred_geometry'

    geometry_escape = (attributable and axis_y is not None
                       and abs(axis_y) <= _PARALLEL_LIMIT
                       and escape_ratio is not None and escape_ratio >= _RATIO_LIMIT)
    rate_escape = (held_both and motion is not None and motion >= _EPS_TCP
                   and ((change_a is not None and change_a <= -_EPS_APERTURE)
                        or (change_b is not None and change_b <= -_EPS_APERTURE)))

    if angle_a is None or angle_b is None:
        state = 'unknown'
        state_reason = 'finger_telemetry_missing'
    elif count == 0 and held_any:
        state = 'escaped'
        state_reason = 'no_pad_obstructed_after_prior_obstruction'
    elif count == 0:
        state = 'unloaded'
        state_reason = 'no_pad_obstructed_without_prior_obstruction'
    elif count == 1 and held_both:
        state = 'sliding'
        state_reason = 'one_pad_stroke_end_after_both_obstructed'
    elif geometry_escape:
        state = 'sliding'
        state_reason = 'bar_axis_beyond_pad_face'
    elif count == 1:
        state = 'unknown'
        state_reason = 'one_pad_obstructed_without_prior_engagement'
    elif rate_escape:
        state = 'sliding'
        state_reason = 'aperture_narrowed_with_tcp_advance'
    else:
        state = 'engaged'
        state_reason = 'both_pads_obstructed'

    reasons = dict((key, None) for key in _REASON_KEYS)
    reasons['pad_a_aperture_rad'] = None if ap_a is not None else 'finger_telemetry_missing'
    reasons['pad_b_aperture_rad'] = None if ap_b is not None else 'finger_telemetry_missing'
    if ap_a is None:
        reasons['pad_a_gap_m'] = 'finger_telemetry_missing'
    elif gain_a is None:
        reasons['pad_a_gap_m'] = 'pad_gap_calibration_missing'
    if ap_b is None:
        reasons['pad_b_gap_m'] = 'finger_telemetry_missing'
    elif gain_b is None:
        reasons['pad_b_gap_m'] = 'pad_gap_calibration_missing'
    reasons['aperture_margin_rad'] = None if margin_rad is not None else 'finger_telemetry_missing'
    if ap_a is None or ap_b is None:
        reasons['aperture_margin_m'] = 'finger_telemetry_missing'
    elif gain_a is None or gain_b is None:
        reasons['aperture_margin_m'] = 'pad_gap_calibration_missing'
    if ap_a is None:
        reasons['pad_a_aperture_change_rad'] = 'finger_telemetry_missing'
    elif prev_angle_a is None:
        reasons['pad_a_aperture_change_rad'] = 'previous_finger_telemetry_missing'
    if ap_b is None:
        reasons['pad_b_aperture_change_rad'] = 'finger_telemetry_missing'
    elif prev_angle_b is None:
        reasons['pad_b_aperture_change_rad'] = 'previous_finger_telemetry_missing'
    if not pose_ok:
        reasons['tcp_motion_m'] = 'tcp_pose_missing'
    elif not prev_pose_ok:
        reasons['tcp_motion_m'] = 'previous_tcp_pose_missing'
    reasons['obstructed_pad_count'] = None if count is not None else 'finger_telemetry_missing'
    reasons['bar_offset_along_axis_m'] = reason_along
    reasons['bar_offset_along_axis_sigma_m'] = reason_along_sigma
    reasons['bar_offset_perp_axis_m'] = reason_perp
    reasons['bar_offset_perp_axis_sigma_m'] = reason_perp_sigma
    reasons['escape_margin_m'] = reason_escape
    reasons['escape_margin_sigma_m'] = reason_sigma
    reasons['escape_ratio'] = reason_escape
    reasons['escape_ratio_sigma'] = reason_sigma
    reasons['commanded_pad_a_rad'] = None if cmd_a is not None else 'commanded_aperture_missing'
    reasons['commanded_pad_b_rad'] = None if cmd_b is not None else 'commanded_aperture_missing'
    reasons['bar_age_s'] = reason_age
    reasons['sample_time_s'] = None if sample_time is not None else 'timestamp_missing'

    return {
        'state': state,
        'state_reason': state_reason,
        'basis': basis,
        'track_id': track,
        'track_consistent': consistent,
        'pad_a_aperture_rad': ap_a,
        'pad_b_aperture_rad': ap_b,
        'pad_a_state': band_a,
        'pad_b_state': band_b,
        'obstructed_pad_count': count,
        'contact_pad_a': contact_a,
        'contact_pad_b': contact_b,
        'commanded_pad_a_rad': cmd_a,
        'commanded_pad_b_rad': cmd_b,
        'pad_a_aperture_change_rad': change_a,
        'pad_b_aperture_change_rad': change_b,
        'tcp_motion_m': motion,
        'aperture_margin_rad': margin_rad,
        'pad_a_gap_m': gap_a,
        'pad_b_gap_m': gap_b,
        'aperture_margin_m': margin_m,
        'bar_offset_along_axis_m': along_value,
        'bar_offset_along_axis_sigma_m': along_sigma,
        'bar_offset_perp_axis_m': perp_value,
        'bar_offset_perp_axis_sigma_m': perp_sigma,
        'escape_margin_m': escape_margin,
        'escape_margin_sigma_m': margin_sigma,
        'escape_ratio': escape_ratio,
        'escape_ratio_sigma': ratio_sigma,
        'bar_age_s': bar_age,
        'sample_time_s': sample_time,
        'unavailable_reason': reasons,
    }
