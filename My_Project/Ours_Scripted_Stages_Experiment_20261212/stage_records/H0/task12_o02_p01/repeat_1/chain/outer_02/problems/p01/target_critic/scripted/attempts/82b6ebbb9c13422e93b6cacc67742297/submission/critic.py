import math

_MEASUREMENT_FIELDS = (
    'aperture_change_left_rad',
    'aperture_change_right_rad',
    'commanded_displacement_m',
    'achieved_displacement_m',
    'displacement_ratio',
    'hinge_rotation_deg',
    'hinge_radius_m',
)

_UNCERTAINTY_FIELD = {
    'commanded_displacement_m': 'commanded_displacement_uncertainty_m',
    'achieved_displacement_m': 'achieved_displacement_uncertainty_m',
    'displacement_ratio': 'displacement_ratio_uncertainty',
    'hinge_rotation_deg': 'hinge_rotation_uncertainty_deg',
    'hinge_radius_m': 'hinge_radius_uncertainty_m',
}

_REASON_KEYWORDS = {
    ('aperture_change_left_rad', 'aperture_unavailable'): ('aperture', 'finger', 'reading'),
    ('aperture_change_right_rad', 'aperture_unavailable'): ('aperture', 'finger', 'reading'),
    ('commanded_displacement_m', 'command_unavailable'): ('command', 'tcp', 'pose'),
    ('commanded_displacement_m', 'tcp_unavailable'): ('tcp', 'pose', 'reference'),
    ('commanded_displacement_m', 'reference_pose_after_command'): ('reference', 'pose', 'order', 'command'),
    ('achieved_displacement_m', 'single_tcp_sample'): ('tcp', 'sample', 'single', 'achieved'),
    ('displacement_ratio', 'achieved_unavailable'): ('achieved', 'ratio', 'displacement'),
    ('hinge_rotation_deg', 'part_not_observable'): ('part', 'observ'),
    ('hinge_rotation_deg', 'single_part_observation'): ('part', 'single', 'observ'),
    ('hinge_rotation_deg', 'part_observations_not_ordered'): ('part', 'order'),
    ('hinge_radius_m', 'rotation_unavailable'): ('rotation', 'radius', 'joint', 'hinge'),
    ('hinge_radius_m', 'rotation_too_small'): ('rotation', 'radius', 'small', 'chord', 'hinge'),
}


def _member(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _parameters(api):
    try:
        params = api.parameters
    except Exception:
        params = None
    return params if isinstance(params, dict) else {}


def _p(parameters, name, default):
    try:
        value = float(parameters.get(name, default))
    except Exception:
        return float(default)
    if not math.isfinite(value):
        return float(default)
    return value


def _num(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(out):
        return None
    return out


def _seq(value, size):
    if value is None or isinstance(value, (str, bytes, dict)):
        return None
    try:
        items = list(value)
    except TypeError:
        return None
    if len(items) != size:
        return None
    out = []
    for item in items:
        number = _num(item)
        if number is None:
            return None
        out.append(number)
    return out


def _pick(mapping, *names):
    if not isinstance(mapping, dict):
        return None
    for name in names:
        if name in mapping:
            return mapping[name]
    return None


def _int_gap(value):
    number = _num(value)
    if number is None:
        return None
    return int(round(number))


def _pose(value, position_keys, quaternion_keys):
    if not isinstance(value, dict):
        return None
    position = None
    for key in position_keys:
        if key in value:
            position = _seq(value[key], 3)
            if position is not None:
                break
    quaternion = None
    for key in quaternion_keys:
        if key in value:
            quaternion = _seq(value[key], 4)
            if quaternion is not None:
                break
    gap = None
    for key in ('gap_public_calls', 'public_call_gap', 'gap'):
        if key in value:
            gap = _int_gap(value[key])
            break
    if position is None and quaternion is None and gap is None:
        return None
    return {'position': position, 'quaternion': quaternion, 'gap': gap}


def _wrap180(angle):
    out = math.fmod(angle + 180.0, 360.0)
    if out < 0.0:
        out += 360.0
    return out - 180.0


def _yaw_wxyz(quaternion):
    if quaternion is None:
        return None
    w, x, y, z = quaternion
    norm = math.sqrt(w * w + x * x + y * y + z * z)
    if not math.isfinite(norm) or norm <= 0.0:
        return None
    w, x, y, z = w / norm, x / norm, y / norm, z / norm
    return math.degrees(math.atan2(2.0 * (w * z + x * y), 1.0 - 2.0 * (y * y + z * z)))


def _reference(inputs, parameters):
    closed = _p(parameters, 'closed_rad', 0.0015)
    opened = _p(parameters, 'open_rad', 0.0435)
    low = _p(parameters, 'validate_low_rad', -1e-6)
    high = _p(parameters, 'validate_high_rad', 0.05)
    min_rotation = _p(parameters, 'min_rotation_deg', 2.0)
    min_chord = _p(parameters, 'min_chord_m', 0.003)
    tcp_sigma = _p(parameters, 'tcp_sigma_m', 0.0005)
    yaw_sigma = _p(parameters, 'yaw_sigma_deg', 1.5)
    chord_sigma = _p(parameters, 'chord_sigma_m', 0.005)

    start = _seq(_pick(inputs, 'aperture_start_rad', 'aperture_start'), 2)
    end = _seq(_pick(inputs, 'aperture_end_rad', 'aperture_end'), 2)
    start_gap = _int_gap(_pick(inputs, 'aperture_start_gap', 'start_gap'))
    tcp = _pose(_pick(inputs, 'tcp_reference', 'tcp'),
                ('position_world', 'position', 'world_position'),
                ('quaternion_xyzw', 'orientation_xyzw'))
    command = _pose(_pick(inputs, 'motion_command', 'command'),
                    ('target_position_world', 'target_position', 'position_world'),
                    ('target_quaternion_wxyz', 'target_quaternion', 'quaternion_wxyz'))
    part_start = _pose(_pick(inputs, 'part_start', 'part_before'),
                       ('center_world', 'center', 'obb_center_world'),
                       ('quaternion_wxyz', 'orientation_wxyz'))
    part_end = _pose(_pick(inputs, 'part_end', 'part_later', 'part_after'),
                     ('center_world', 'center', 'obb_center_world'),
                     ('quaternion_wxyz', 'orientation_wxyz'))

    values = dict((name, None) for name in _MEASUREMENT_FIELDS)
    uncertainties = {}
    reasons = {}

    def put_null(name, reason):
        values[name] = None
        reasons[name] = reason

    engagement = 'insufficient_evidence'
    decided_reason = 'aperture_unavailable'
    valid = (start is not None and end is not None and
             all(low <= reading <= high for reading in start + end))
    if not valid:
        engagement = 'insufficient_evidence'
        decided_reason = 'aperture_unavailable'
        put_null('aperture_change_left_rad', 'aperture_unavailable')
        put_null('aperture_change_right_rad', 'aperture_unavailable')
    else:
        values['aperture_change_left_rad'] = end[0] - start[0]
        values['aperture_change_right_rad'] = end[1] - start[1]
        if start_gap is None or start_gap < 1:
            engagement = 'insufficient_evidence'
            decided_reason = 'contradictory_evidence'
        else:
            command_gap = None if command is None else command.get('gap')
            command_ready = (command is not None and command.get('position') is not None and
                             command_gap is not None and 0 <= command_gap <= start_gap)
            if not command_ready:
                engagement = 'insufficient_evidence'
                decided_reason = 'no_motion_commanded'
            else:
                decided_reason = None
                end_loaded = [closed < reading < opened for reading in end]
                end_closed = [reading <= closed for reading in end]
                end_open = [reading >= opened for reading in end]
                start_loaded = [closed < reading < opened for reading in start]
                if all(end_closed):
                    engagement = 'empty_closed'
                elif any(start_loaded[index] and end_open[index] for index in (0, 1)):
                    engagement = 'slipping'
                elif all(end_loaded):
                    engagement = 'engaged_on_part'
                elif end_loaded[0] != end_loaded[1]:
                    engagement = 'one_pad_only'
                else:
                    engagement = 'insufficient_evidence'
                    decided_reason = 'no_pad_closure'

    if command is None or command.get('position') is None:
        put_null('commanded_displacement_m', 'command_unavailable')
    elif tcp is None or tcp.get('position') is None:
        put_null('commanded_displacement_m', 'tcp_unavailable')
    elif command.get('gap') is None:
        put_null('commanded_displacement_m', 'command_unavailable')
    elif tcp.get('gap') is None:
        put_null('commanded_displacement_m', 'tcp_unavailable')
    elif tcp['gap'] < command['gap']:
        put_null('commanded_displacement_m', 'reference_pose_after_command')
    else:
        values['commanded_displacement_m'] = math.dist(tcp['position'], command['position'])
        uncertainties['commanded_displacement_m'] = math.sqrt(2.0) * tcp_sigma

    put_null('achieved_displacement_m', 'single_tcp_sample')
    put_null('displacement_ratio', 'achieved_unavailable')

    ordered_start = part_start if (part_start is not None and part_start.get('quaternion') is not None) else None
    ordered_end = part_end if (part_end is not None and part_end.get('quaternion') is not None) else None
    if ordered_start is None and ordered_end is None:
        put_null('hinge_rotation_deg', 'part_not_observable')
    elif ordered_start is None or ordered_end is None:
        put_null('hinge_rotation_deg', 'single_part_observation')
    else:
        gap_start = ordered_start.get('gap')
        gap_end = ordered_end.get('gap')
        if gap_start is None or gap_end is None or not gap_start > gap_end:
            put_null('hinge_rotation_deg', 'part_observations_not_ordered')
        else:
            yaw_start = _yaw_wxyz(ordered_start['quaternion'])
            yaw_end = _yaw_wxyz(ordered_end['quaternion'])
            if yaw_start is None or yaw_end is None:
                put_null('hinge_rotation_deg', 'part_not_observable')
            else:
                values['hinge_rotation_deg'] = _wrap180(yaw_end - yaw_start)
                uncertainties['hinge_rotation_deg'] = math.sqrt(2.0) * yaw_sigma

    rotation = values['hinge_rotation_deg']
    if rotation is None:
        put_null('hinge_radius_m', 'rotation_unavailable')
    else:
        chord = None
        if ordered_start.get('position') is not None and ordered_end.get('position') is not None:
            delta_x = ordered_end['position'][0] - ordered_start['position'][0]
            delta_y = ordered_end['position'][1] - ordered_start['position'][1]
            chord = math.hypot(delta_x, delta_y)
        theta = math.radians(abs(rotation))
        if chord is None or chord < min_chord or abs(rotation) < min_rotation or theta <= 1e-12:
            put_null('hinge_radius_m', 'rotation_too_small')
        else:
            sine = math.sin(theta / 2.0)
            if sine <= 1e-12:
                put_null('hinge_radius_m', 'rotation_too_small')
            else:
                radius = chord / (2.0 * sine)
                values['hinge_radius_m'] = radius
                uncertainties['hinge_radius_m'] = radius * (
                    chord_sigma / chord +
                    math.radians(uncertainties['hinge_rotation_deg']) / theta)

    expected_null = {}
    for name in _MEASUREMENT_FIELDS:
        if values[name] is None:
            expected_null[name] = reasons.get(name) or 'aperture_unavailable'
    return {'engagement': engagement, 'reason': decided_reason, 'values': values,
            'uncertainties': uncertainties, 'expected_null': expected_null}


def _value_quality(got, expected, tolerance):
    if expected is None:
        return 1.0 if got is None else 0.0
    number = _num(got)
    if number is None:
        return 0.0
    error = abs(number - expected)
    if tolerance <= 0.0:
        return 1.0 if error <= 1e-12 else 0.0
    return max(0.0, min(1.0, 1.0 - error / tolerance))


def _rotation_quality(got, expected, tolerance):
    if expected is None:
        return 1.0 if got is None else 0.0
    number = _num(got)
    if number is None:
        return 0.0
    error = abs(_wrap180(number - expected))
    if tolerance <= 0.0:
        return 1.0 if error <= 1e-12 else 0.0
    return max(0.0, min(1.0, 1.0 - error / tolerance))


def _reason_ok(field, expected_reason, reason):
    if not isinstance(reason, str) or not reason.strip():
        return False
    got = reason.strip().lower().replace('-', '_').replace(' ', '_')
    wanted = expected_reason.lower()
    if got == wanted or wanted in got or got in wanted:
        return True
    for keyword in _REASON_KEYWORDS.get((field, expected_reason), ()):
        if keyword in got:
            return True
    return False


def _unavailable_quality(output, expected_null):
    table = output.get('unavailable')
    if not isinstance(table, dict):
        return 0.0
    scores = []
    for field in _MEASUREMENT_FIELDS:
        named = field in table and isinstance(table.get(field), str) and bool(table.get(field).strip())
        if field in expected_null:
            scores.append(1.0 if (named and _reason_ok(field, expected_null[field], table[field])) else 0.0)
        else:
            scores.append(0.0 if named else 1.0)
    return min(scores) if scores else 0.0


def _uncertainty_quality(output, values, uncertainties, relative_tolerance):
    scores = []
    for field, companion in _UNCERTAINTY_FIELD.items():
        expected = values[field]
        got = output.get(companion)
        if expected is None:
            scores.append(1.0 if got is None else 0.0)
            continue
        number = _num(got)
        if number is None or number <= 0.0:
            scores.append(0.0)
            continue
        expected_uncertainty = uncertainties.get(field)
        if expected_uncertainty is None or field == 'hinge_radius_m':
            scores.append(1.0)
            continue
        span = relative_tolerance * abs(expected_uncertainty)
        scores.append(_value_quality(number, expected_uncertainty, span if span > 0.0 else 1e-12))
    return min(scores) if scores else 0.0


def measure(output, inputs, parameters):
    params = parameters if isinstance(parameters, dict) else {}
    reference = _reference(inputs if isinstance(inputs, dict) else {}, params)
    out = output if isinstance(output, dict) else {}
    values = reference['values']
    aperture_tol = _p(params, 'aperture_tol_rad', 5e-4)
    displacement_tol = _p(params, 'disp_tol_m', 5e-4)
    rotation_tol = _p(params, 'rot_tol_deg', 0.05)
    radius_rel = _p(params, 'radius_rel_tol', 0.15)
    uncertainty_rel = _p(params, 'uncertainty_rel_tol', 0.5)
    expected_radius = values['hinge_radius_m']
    radius_tol = (radius_rel * max(abs(expected_radius), 1e-3)
                  if expected_radius is not None else radius_rel)

    quality = {}
    quality['engagement_quality'] = (
        1.0 if out.get('engagement') == reference['engagement'] else 0.0)
    quality['decided_reason_quality'] = (
        1.0 if out.get('not_decided_reason') == reference['reason'] else 0.0)
    quality['aperture_change_left_quality'] = _value_quality(
        out.get('aperture_change_left_rad'), values['aperture_change_left_rad'], aperture_tol)
    quality['aperture_change_right_quality'] = _value_quality(
        out.get('aperture_change_right_rad'), values['aperture_change_right_rad'], aperture_tol)
    quality['commanded_displacement_quality'] = _value_quality(
        out.get('commanded_displacement_m'), values['commanded_displacement_m'], displacement_tol)
    quality['hinge_rotation_quality'] = _rotation_quality(
        out.get('hinge_rotation_deg'), values['hinge_rotation_deg'], rotation_tol)
    quality['hinge_radius_quality'] = _value_quality(
        out.get('hinge_radius_m'), values['hinge_radius_m'], radius_tol)
    quality['unavailable_discipline_quality'] = _unavailable_quality(out, reference['expected_null'])
    quality['uncertainty_discipline_quality'] = _uncertainty_quality(
        out, values, reference['uncertainties'], uncertainty_rel)
    score = min(quality.values())
    return score, quality


def classify_case(case, api):
    inputs = _member(case, 'inputs')
    if not isinstance(inputs, dict):
        return {'evaluation_status': 'unscorable',
                'reason': 'no decoded public input object for the window'}
    start = _seq(_pick(inputs, 'aperture_start_rad', 'aperture_start'), 2)
    end = _seq(_pick(inputs, 'aperture_end_rad', 'aperture_end'), 2)
    if start is None or end is None:
        return {'evaluation_status': 'unscorable',
                'reason': 'one of the two per-pad aperture readings is absent, so no engagement grade can be measured'}
    return {'evaluation_status': 'quality',
            'reason': 'both per-pad aperture readings with their public-call gap and the command/pose context are public, so the graded decision and the per-quantity availability are measurable'}


def evaluate(output, case, api):
    inputs = _member(case, 'inputs')
    score, quality = measure(output, inputs if isinstance(inputs, dict) else {}, _parameters(api))
    return {'score': score, 'measurements': quality}


def check_effect(event, api):
    params = _parameters(api)
    subjects = _member(event, 'subjects') or []
    if not subjects:
        return {'status': 'unknown', 'measurements': {},
                'reason': 'no subject output was supplied for the graded decision'}
    subject = subjects[0]
    output = _member(subject, 'output')
    inputs = _member(subject, 'inputs')
    if output is None:
        return {'status': 'unknown', 'measurements': {},
                'reason': 'subject output unavailable, so the graded decision cannot be checked'}
    score, quality = measure(output, inputs if isinstance(inputs, dict) else {}, params)
    gate = _p(params, 'effect_min_quality', 0.9)
    status = 'pass' if score >= gate else 'fail'
    return {'status': status, 'measurements': quality,
            'reason': 'minimum necessary-component quality %.4f against the %.4f effect gate; the consumer-visible effect is a decided grade with the per-pad response and named unavailability' % (score, gate)}
