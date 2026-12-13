'''Independent per-step retention and escape evaluation for the door-pull drag.

Recomputes the frozen public retention contract from the same public per-step
inputs, never from candidate output. Missing public evidence stays null with its
published reason; a fabricated number where the contract requires null scores 0.
'''
import math

NUMERIC_FIELDS = (
    'lateral_offset_m', 'lateral_offset_index', 'lateral_offset_index_sigma',
    'radial_offset_m', 'axial_offset_m', 'bar_axis_gap_angle_rad',
    'escape_margin_m', 'bar_slip_m', 'bar_sample_age_s',
    'pad_a_aperture_change_rad', 'pad_b_aperture_change_rad',
    'commanded_aperture_rad')

DEFAULTS = {
    'index_slide': 0.5,
    'index_escape': 1.0,
    'edge_index': 0.25,
    'axis_angle_min_rad': 0.3490658503988659,
    'change_eps_rad': 0.0005,
    'closed_tol_min_rad': 0.001,
    'radius_min_m': 0.001,
    'radius_max_m': 0.06,
    'track_radius_ratio_max': 1.5,
    'index_scale': 0.25,
    'length_scale_m': 0.005,
    'angle_scale_rad': 0.15,
    'aperture_change_scale_rad': 0.005,
    'age_scale_s': 1.0,
    'effect_min_quality': 0.9}

SCALES = {
    'lateral_offset_m': 'length_scale_m',
    'lateral_offset_index': 'index_scale',
    'lateral_offset_index_sigma': 'index_scale',
    'radial_offset_m': 'length_scale_m',
    'axial_offset_m': 'length_scale_m',
    'bar_axis_gap_angle_rad': 'angle_scale_rad',
    'escape_margin_m': 'length_scale_m',
    'bar_slip_m': 'length_scale_m',
    'bar_sample_age_s': 'age_scale_s',
    'pad_a_aperture_change_rad': 'aperture_change_scale_rad',
    'pad_b_aperture_change_rad': 'aperture_change_scale_rad',
    'commanded_aperture_rad': 'aperture_change_scale_rad'}


def _param(parameters, name):
    value = parameters.get(name) if isinstance(parameters, dict) else None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return float(DEFAULTS[name])
    value = float(value)
    return value if math.isfinite(value) else float(DEFAULTS[name])


def _params(parameters):
    return dict((name, _param(parameters, name)) for name in DEFAULTS)


def _num(value):
    if not isinstance(value, (list, tuple, str)) and hasattr(value, 'tolist'):
        value = value.tolist()
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def _vec(value, length):
    if not isinstance(value, (list, tuple, str)) and hasattr(value, 'tolist'):
        value = value.tolist()
    if not isinstance(value, (list, tuple)) or len(value) != length:
        return None
    items = [_num(item) for item in value]
    if any(item is None for item in items):
        return None
    return items


def _dot(left, right):
    return sum(a * b for a, b in zip(left, right))


def _cross(left, right):
    return [left[1] * right[2] - left[2] * right[1],
            left[2] * right[0] - left[0] * right[2],
            left[0] * right[1] - left[1] * right[0]]


def _norm(value):
    return math.sqrt(_dot(value, value))


def _sub(left, right):
    return [a - b for a, b in zip(left, right)]


def _unit(value):
    if value is None:
        return None
    scale = max(abs(item) for item in value)
    if scale == 0.0 or not math.isfinite(scale):
        return None
    scaled = [item / scale for item in value]
    length = _norm(scaled)
    if not math.isfinite(length) or length == 0.0:
        return None
    return [item / length for item in scaled]


def _quaternion(value):
    if value is None:
        return None
    scale = max(abs(item) for item in value)
    if scale == 0.0 or not math.isfinite(scale):
        return None
    scaled = [item / scale for item in value]
    length = math.sqrt(_dot(scaled, scaled))
    if not math.isfinite(length) or length == 0.0:
        return None
    return [item / length for item in scaled]


def _rotate(quaternion, vector):
    axis = quaternion[:3]
    twist = quaternion[3]
    twice = [2.0 * item for item in _cross(axis, vector)]
    shifted = _cross(axis, twice)
    return [vector[index] + twist * twice[index] + shifted[index] for index in range(3)]


def _bar(observation, params):
    if not isinstance(observation, dict):
        return None
    center = _vec(observation.get('center_m'), 3)
    axis = _unit(_vec(observation.get('axis_unit'), 3))
    radius = _num(observation.get('radius_m'))
    if center is None or axis is None or radius is None:
        return None
    if radius < params['radius_min_m'] or radius > params['radius_max_m']:
        return None
    track = observation.get('track_id')
    track = track if isinstance(track, str) and track else None
    return {'center': center, 'axis': axis, 'radius': radius, 'track': track,
            'observed_at': _num(observation.get('observed_at_s'))}


def _analyse(inputs, parameters):
    params = _params(parameters)
    data = inputs if isinstance(inputs, dict) else {}
    limits = data.get('pad_limits_rad')
    limits = limits if isinstance(limits, dict) else {}
    closed = _num(limits.get('closed_rad'))
    closed = 0.0 if closed is None else closed
    resolution = _num(limits.get('aperture_resolution_rad'))
    tolerance = max(params['closed_tol_min_rad'], 0.0 if resolution is None else resolution)
    sampled = data.get('sampled')
    sampled = sampled if isinstance(sampled, dict) else {}
    angle_a = _num(sampled.get('pad_a_angle_rad'))
    angle_b = _num(sampled.get('pad_b_angle_rad'))
    contact_a = sampled.get('pad_a_contact')
    contact_a = contact_a if isinstance(contact_a, bool) else None
    contact_b = sampled.get('pad_b_contact')
    contact_b = contact_b if isinstance(contact_b, bool) else None
    position = _vec(sampled.get('tcp_position_m'), 3)
    quaternion = _quaternion(_vec(sampled.get('tcp_quaternion_xyzw'), 4))
    bar = _bar(sampled.get('bar_observation'), params)
    previous = data.get('previous')
    previous = previous if isinstance(previous, dict) else None
    calibration = data.get('pad_gap_calibration_m_per_rad')
    calibration = calibration if isinstance(calibration, dict) else {}
    gain_a = _num(calibration.get('pad_a'))
    gain_b = _num(calibration.get('pad_b'))
    previous_angle_a = _num(previous.get('pad_a_angle_rad')) if previous is not None else None
    previous_angle_b = _num(previous.get('pad_b_angle_rad')) if previous is not None else None
    values = dict((name, None) for name in NUMERIC_FIELDS)
    reasons = dict((name, None) for name in NUMERIC_FIELDS)

    if angle_a is None or angle_b is None:
        geometry = 'finger_telemetry_missing'
    elif position is None or quaternion is None:
        geometry = 'tcp_pose_missing'
    elif bar is None:
        geometry = 'bar_geometry_missing'
    else:
        geometry = None

    aperture_a = None
    aperture_b = None
    index = None
    angle = None
    lateral = None
    escape = None
    change_a = None
    change_b = None

    if geometry is None:
        gaphat = _rotate(quaternion, [0.0, 1.0, 0.0])
        offset = _sub(bar['center'], position)
        lateral = abs(_dot(offset, gaphat))
        index = lateral / bar['radius']
        along = _dot(offset, bar['axis'])
        radial = _norm(_sub(offset, [along * item for item in bar['axis']]))
        angle = math.atan2(_norm(_cross(bar['axis'], gaphat)), abs(_dot(bar['axis'], gaphat)))
        values['lateral_offset_m'] = lateral
        values['lateral_offset_index'] = index
        values['radial_offset_m'] = radial
        values['axial_offset_m'] = abs(along)
        values['bar_axis_gap_angle_rad'] = angle
        aperture_a = angle_a - closed
        aperture_b = angle_b - closed
    else:
        for name in ('lateral_offset_m', 'lateral_offset_index', 'radial_offset_m',
                     'axial_offset_m', 'bar_axis_gap_angle_rad'):
            reasons[name] = geometry
    reasons['lateral_offset_index_sigma'] = (geometry if geometry is not None
                                             else 'bar_observation_uncertainty_unavailable')

    if geometry is not None:
        reasons['escape_margin_m'] = geometry
    elif gain_a is None or gain_b is None:
        reasons['escape_margin_m'] = 'pad_gap_calibration_missing'
    else:
        escape = 0.5 * min(aperture_a * gain_a, aperture_b * gain_b) - lateral - bar['radius']
        values['escape_margin_m'] = escape

    if geometry is not None:
        reasons['bar_slip_m'] = geometry
    elif previous is None or 'tcp_position_m' not in previous or 'bar_observation' not in previous:
        reasons['bar_slip_m'] = 'previous_sample_missing'
    else:
        prior_bar = _bar(previous.get('bar_observation'), params)
        prior_position = _vec(previous.get('tcp_position_m'), 3)
        if prior_bar is None:
            reasons['bar_slip_m'] = 'previous_bar_observation_missing'
        elif prior_position is None:
            reasons['bar_slip_m'] = 'previous_tcp_pose_missing'
        elif bar['track'] is None or prior_bar['track'] is None or bar['track'] != prior_bar['track']:
            reasons['bar_slip_m'] = 'bar_correspondence_unavailable'
        elif max(bar['radius'], prior_bar['radius']) > params['track_radius_ratio_max'] * min(bar['radius'], prior_bar['radius']):
            reasons['bar_slip_m'] = 'bar_correspondence_unavailable'
        else:
            values['bar_slip_m'] = _norm(_sub(_sub(bar['center'], position),
                                              _sub(prior_bar['center'], prior_position)))

    if bar is None:
        reasons['bar_sample_age_s'] = 'bar_geometry_missing'
    else:
        stamp = _num(sampled.get('timestamp_s'))
        if stamp is None:
            reasons['bar_sample_age_s'] = 'timestamp_missing'
        elif bar['observed_at'] is None:
            reasons['bar_sample_age_s'] = 'bar_observation_time_missing'
        else:
            values['bar_sample_age_s'] = stamp - bar['observed_at']

    for pad, pad_angle in (('a', angle_a), ('b', angle_b)):
        name = 'pad_' + pad + '_aperture_change_rad'
        if pad_angle is None:
            reasons[name] = 'finger_telemetry_missing'
        elif previous is None or ('pad_' + pad + '_angle_rad') not in previous:
            reasons[name] = 'previous_sample_missing'
        else:
            prior = _num(previous.get('pad_' + pad + '_angle_rad'))
            if prior is None:
                reasons[name] = 'previous_finger_telemetry_missing'
            else:
                change = (pad_angle - closed) - (prior - closed)
                values[name] = change
                if pad == 'a':
                    change_a = change
                else:
                    change_b = change

    commanded = _num(data.get('commanded_aperture_rad'))
    if commanded is None:
        reasons['commanded_aperture_rad'] = 'commanded_aperture_missing'
    else:
        values['commanded_aperture_rad'] = commanded

    if angle_a is None or angle_b is None:
        state, cause, basis = 'unknown', 'finger_telemetry_missing', 'none'
    elif geometry == 'tcp_pose_missing':
        state, cause, basis = 'unknown', 'tcp_pose_missing', 'none'
    elif bar is None:
        state, cause, basis = 'unknown', 'bar_geometry_missing', 'none'
    elif angle < params['axis_angle_min_rad']:
        state, cause, basis = 'unknown', 'bar_axis_along_gap_axis', 'none'
    elif escape is not None and escape < 0.0:
        state, cause, basis = 'escaped', 'calibrated_margin_negative', 'geometry_inferred'
    elif index >= params['index_escape']:
        state, cause, basis = 'escaped', 'closing_axis_misses_bar', 'geometry_inferred'
    elif aperture_a <= tolerance and aperture_b <= tolerance:
        if (previous_angle_a is not None and previous_angle_b is not None
                and previous_angle_a - closed > tolerance
                and previous_angle_b - closed > tolerance):
            state, cause, basis = 'escaped', 'pads_bottomed_after_open', 'aperture_inferred'
        else:
            state, cause, basis = 'unknown', 'closed_without_prior_straddle_evidence', 'none'
    elif index >= params['index_slide']:
        state, cause, basis = 'sliding', 'warn_off_centre_between_pads', 'geometry_inferred'
    elif contact_a is True and contact_b is True:
        state, cause, basis = 'engaged', 'bilateral_contact_measured', 'measured_contact'
    elif ((contact_a is True and contact_b is False)
          or (contact_a is False and contact_b is True)):
        state, cause, basis = 'sliding', 'one_pad_contact_measured', 'measured_contact'
    elif (index >= params['edge_index']
          and ((change_a is not None and change_a <= -params['change_eps_rad'])
               or (change_b is not None and change_b <= -params['change_eps_rad']))):
        state, cause, basis = 'sliding', 'warn_closing_on_bar_edge', 'geometry_inferred'
    else:
        state, cause, basis = 'engaged', 'closing_axis_inside_bar_material', 'geometry_inferred'

    return {'values': values, 'reasons': reasons, 'state': state,
            'cause': cause, 'basis': basis}


def _error(expected, actual, scale):
    if expected is None:
        return 0.0 if actual is None else abs(actual)
    if actual is None:
        return scale
    return abs(actual - expected)


def _inputs_of(case):
    if isinstance(case, dict):
        return case.get('inputs')
    return getattr(case, 'inputs', None)


def _score(output, inputs, parameters):
    params = _params(parameters)
    expected = _analyse(inputs, parameters)
    result = output if isinstance(output, dict) else {}
    told = result.get('unavailable_reason')
    told = told if isinstance(told, dict) else {}
    fabricated = 0
    missing = 0
    wrong_reason = 0
    qualities = []
    for name in NUMERIC_FIELDS:
        want = expected['values'][name]
        raw = result.get(name)
        got = _num(raw)
        said = told.get(name)
        said = said if isinstance(said, str) else None
        if want is None:
            if raw is None:
                qualities.append(1.0)
                if said != expected['reasons'][name]:
                    wrong_reason += 1
            else:
                fabricated += 1
                qualities.append(0.0)
        elif got is None:
            missing += 1
            qualities.append(0.0)
            if said is not None:
                wrong_reason += 1
        else:
            error = abs(got - want)
            scale = params[SCALES[name]]
            qualities.append(1.0 if error == 0.0 else max(0.0, 1.0 - error / scale))
            if said is not None:
                wrong_reason += 1
    quality = sum(qualities) / len(qualities)
    state_ok = result.get('retention_state') == expected['state']
    cause_ok = result.get('classification_reason') == expected['cause']
    basis_ok = result.get('basis') == expected['basis']
    score = 0.0 if (fabricated > 0 or not state_ok) else quality
    if score > 0.0:
        penalties = (1 if missing else 0) + (1 if wrong_reason else 0)
        penalties += (0 if cause_ok else 1) + (0 if basis_ok else 1)
        score = score * (0.5 ** penalties)
    score = min(1.0, max(0.0, score))
    measurements = {
        'state_agreement': 1.0 if state_ok else 0.0,
        'classification_reason_agreement': 1.0 if cause_ok else 0.0,
        'basis_agreement': 1.0 if basis_ok else 0.0,
        'numeric_field_quality': round(quality, 12),
        'fabricated_value_count': float(fabricated),
        'missing_value_count': float(missing),
        'reason_disagreement_count': float(wrong_reason),
        'lateral_offset_index_abs_error': _error(expected['values']['lateral_offset_index'],
                                                 _num(result.get('lateral_offset_index')),
                                                 params['index_scale']),
        'escape_margin_abs_error': _error(expected['values']['escape_margin_m'],
                                          _num(result.get('escape_margin_m')),
                                          params['length_scale_m'])}
    return score, measurements


def classify_case(case, api):
    return {'evaluation_status': 'quality',
            'reason': 'public per-step pad angles, TCP pose and same-view bar geometry; '
                      'missing telemetry is graded as null with its published reason'}


def evaluate(output, case, api):
    parameters = getattr(api, 'parameters', None)
    score, measurements = _score(output, _inputs_of(case), parameters)
    return {'score': score, 'measurements': measurements}


def check_effect(event, api):
    subjects = getattr(event, 'subjects', None)
    if not subjects:
        return {'status': 'unknown', 'measurements': {},
                'reason': 'no subject output available for the retention estimate'}
    subject = subjects[0]
    inputs = subject.get('inputs') if isinstance(subject, dict) else getattr(subject, 'inputs', None)
    output = subject.get('output') if isinstance(subject, dict) else getattr(subject, 'output', None)
    parameters = getattr(api, 'parameters', None)
    threshold = _param(parameters, 'effect_min_quality')
    score, measurements = _score(output, inputs, parameters)
    if score >= threshold:
        return {'status': 'pass', 'measurements': measurements,
                'reason': 'retention state, reason, basis and every numeric-or-null quantity '
                          'agree with the independent recomputation'}
    return {'status': 'fail', 'measurements': measurements,
            'reason': 'retention output disagrees with the independent recomputation: wrong '
                      'state, fabricated value or missing evidence'}
