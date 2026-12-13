# Independent recomputation of one public pinch-engagement / articulated window.
# Reference quantities come from case.inputs only; nothing is read from the output.
import math

_STATES = ('open_limit_unloaded', 'deflected', 'closed_limit')

_QUANTITIES = (
    ('commanded_displacement_m', 'commanded_displacement_uncertainty_m', 'commanded',
     'displacement_atol_m', 'displacement_rtol', 'commanded_displacement_quality'),
    ('achieved_displacement_m', 'achieved_displacement_uncertainty_m', 'achieved',
     'displacement_atol_m', 'displacement_rtol', 'achieved_displacement_quality'),
    ('displacement_ratio', 'displacement_ratio_uncertainty', 'ratio',
     'ratio_atol', 'ratio_rtol', 'displacement_ratio_quality'),
    ('joint_rotation_deg', 'joint_rotation_uncertainty_deg', 'rotation',
     'rotation_atol_deg', 'rotation_rtol', 'joint_rotation_quality'),
    ('hinge_radius_m', 'hinge_radius_uncertainty_m', 'hinge',
     'hinge_radius_atol_m', 'hinge_radius_rtol', 'hinge_radius_quality'),
)

_MEASUREMENTS = ('engagement_grade_quality', 'decision_reason_quality',
                 'aperture_change_quality', 'pad_state_quality', 'hinge_side_quality',
                 'commanded_displacement_quality', 'achieved_displacement_quality',
                 'displacement_ratio_quality', 'joint_rotation_quality', 'hinge_radius_quality')


def _num(value):
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(float(value)))


def _seq(value):
    if value is None or isinstance(value, (str, bytes, dict)):
        return None
    try:
        return list(value)
    except TypeError:
        return None


def _pair(value):
    items = _seq(value)
    if items is None or len(items) != 2 or not all(_num(x) for x in items):
        return None
    return [float(x) for x in items]


def _triple(value):
    items = _seq(value)
    if items is None or len(items) != 3 or not all(_num(x) for x in items):
        return None
    return [float(x) for x in items]


def _quad(value):
    items = _seq(value)
    if items is None or len(items) != 4 or not all(_num(x) for x in items):
        return None
    return [float(x) for x in items]


def _gap(value):
    if value is None or isinstance(value, (bool, str, bytes)):
        return None
    if isinstance(value, float):
        if not math.isfinite(value) or value < 0.0 or not float(value).is_integer():
            return None
        return int(value)
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number if number >= 0 else None


def _dist(a, b):
    return math.sqrt(sum((a[i] - b[i]) ** 2 for i in range(3)))


def _normq(q):
    scale = math.sqrt(sum(x * x for x in q))
    if scale == 0.0:
        return None
    return [x / scale for x in q]


def _yaw_deg(q):
    q = _normq(q)
    if q is None:
        return None
    w, x, y, z = q
    return math.degrees(math.atan2(2.0 * (w * z + x * y), 1.0 - 2.0 * (y * y + z * z)))


def _qangle_deg(a, b):
    a, b = _normq(a), _normq(b)
    if a is None or b is None:
        return None
    dot = min(1.0, max(-1.0, abs(sum(a[i] * b[i] for i in range(4)))))
    return math.degrees(2.0 * math.acos(dot))


def _wrap180(angle):
    return (angle + 180.0) % 360.0 - 180.0


def _state(aperture, open_rad, closed_rad):
    if aperture >= open_rad:
        return 'open_limit_unloaded'
    if aperture <= closed_rad:
        return 'closed_limit'
    return 'deflected'


def _expected(inputs, P):
    open_rad = float(P['open_limit_rad'])
    closed_rad = float(P['closed_limit_rad'])
    low_ap = float(P['aperture_min_rad'])
    high_ap = float(P['aperture_max_rad'])
    sigma = float(P['tcp_position_sigma_m'])
    ori = float(P['part_orientation_sigma_deg'])
    hmin = float(P['hinge_min_rotation_deg'])
    csig = float(P['part_centre_sigma_m'])

    start = _pair(inputs.get('aperture_start_rad'))
    end = _pair(inputs.get('aperture_end_rad'))
    gap = _gap(inputs.get('aperture_start_gap'))
    cmd = inputs.get('motion_command')
    ref = inputs.get('tcp_reference')
    later = inputs.get('tcp_end')
    before = inputs.get('part_start')
    after = inputs.get('part_end')
    cmd = cmd if isinstance(cmd, dict) else {}
    ref = ref if isinstance(ref, dict) else {}
    later = later if isinstance(later, dict) else {}
    before = before if isinstance(before, dict) else {}
    after = after if isinstance(after, dict) else {}
    cmd_pos = _triple(cmd.get('target_position_world'))
    cmd_gap = _gap(cmd.get('gap_public_calls'))
    ref_pos = _triple(ref.get('position_world'))
    ref_gap = _gap(ref.get('gap_public_calls'))
    end_pos = _triple(later.get('position_world'))
    end_gap = _gap(later.get('gap_public_calls'))

    exp = {}
    exp['aperture_change'] = (None if start is None or end is None
                              else {'left': end[0] - start[0], 'right': end[1] - start[1]})
    exp['hinge'] = {'measurable': False, 'reasons': ['joint_rotation_unavailable']}
    exp['hinge_side'] = None

    if start is None or end is None:
        exp['engagement'] = 'insufficient_evidence'
        exp['not_decided_reason'] = 'aperture_unavailable'
        exp['pad_state_end'] = None
    else:
        pads = {'left': _state(end[0], open_rad, closed_rad),
                'right': _state(end[1], open_rad, closed_rad)}
        exp['pad_state_end'] = pads
        sane = (gap is not None and gap > 0
                and all(low_ap <= x <= high_ap for x in start)
                and all(low_ap <= x <= high_ap for x in end))
        if not sane:
            exp['engagement'] = 'insufficient_evidence'
            exp['not_decided_reason'] = 'contradictory_evidence'
        elif cmd_pos is None or cmd_gap is None:
            exp['engagement'] = 'insufficient_evidence'
            exp['not_decided_reason'] = 'no_motion_commanded'
        else:
            was = {'left': _state(start[0], open_rad, closed_rad),
                   'right': _state(start[1], open_rad, closed_rad)}
            released = any(was[k] == 'deflected' and pads[k] == 'open_limit_unloaded'
                           for k in ('left', 'right'))
            opened = sum(1 for k in ('left', 'right') if pads[k] == 'open_limit_unloaded')
            closedp = sum(1 for k in ('left', 'right') if pads[k] == 'closed_limit')
            defl = sum(1 for k in ('left', 'right') if pads[k] == 'deflected')
            if released:
                grade, reason = 'slipping', None
            elif opened == 2:
                grade, reason = 'insufficient_evidence', 'gripper_not_closed'
            elif opened == 1 and closedp == 1:
                grade, reason = 'insufficient_evidence', 'contradictory_evidence'
            elif opened == 1 and defl == 1:
                grade, reason = 'one_pad_only', None
            elif defl == 2:
                grade, reason = 'engaged_on_part', None
            elif closedp == 2:
                grade, reason = 'empty_closed', None
            else:
                grade, reason = 'one_pad_only', None
            exp['engagement'] = grade
            exp['not_decided_reason'] = reason

    reasons = []
    if cmd_pos is None or cmd_gap is None:
        reasons.append('no_motion_command')
    if ref_pos is None or ref_gap is None:
        reasons.append('no_tcp_reference')
    if not reasons and ref_gap < cmd_gap:
        reasons.append('reference_pose_after_command')
    if reasons:
        exp['commanded'] = {'measurable': False, 'reasons': reasons}
    else:
        exp['commanded'] = {'measurable': True, 'value': _dist(ref_pos, cmd_pos),
                            'uncertainty': math.sqrt(2.0) * sigma}

    if (end_pos is None or end_gap is None or ref_pos is None or ref_gap is None
            or not (end_gap < ref_gap)):
        exp['achieved'] = {'measurable': False, 'reasons': ['insufficient_tcp_samples']}
    else:
        exp['achieved'] = {'measurable': True, 'value': _dist(end_pos, ref_pos),
                           'uncertainty': math.sqrt(2.0) * sigma}

    reasons = []
    if not exp['commanded']['measurable']:
        reasons.append('commanded_displacement_unavailable')
    if not exp['achieved']['measurable']:
        reasons.append('achieved_displacement_unavailable')
    if not reasons:
        span = exp['commanded']['value']
        travel = exp['achieved']['value']
        if span == 0.0:
            reasons.append('commanded_displacement_zero')
        elif travel <= 0.0:
            reasons.append('achieved_displacement_unavailable')
    if reasons:
        exp['ratio'] = {'measurable': False, 'reasons': reasons}
    else:
        span = exp['commanded']['value']
        travel = exp['achieved']['value']
        sigma_a = exp['achieved']['uncertainty']
        sigma_c = exp['commanded']['uncertainty']
        ratio = travel / span
        uncertainty = ratio * math.sqrt((sigma_a / travel) ** 2 + (sigma_c / span) ** 2)
        exp['ratio'] = {'measurable': True, 'value': ratio, 'uncertainty': uncertainty}

    c0 = _triple(before.get('center_world'))
    q0 = _quad(before.get('quaternion_wxyz'))
    g0 = _gap(before.get('gap_public_calls'))
    c1 = _triple(after.get('center_world'))
    q1 = _quad(after.get('quaternion_wxyz'))
    g1 = _gap(after.get('gap_public_calls'))

    if q0 is None or q1 is None or c0 is None or c1 is None:
        exp['rotation'] = {'measurable': False, 'reasons': ['part_not_observable']}
    elif g0 is None or g1 is None or not (g0 > g1):
        exp['rotation'] = {'measurable': False, 'reasons': ['part_ordering_unavailable']}
    else:
        yaw0 = _yaw_deg(q0)
        yaw1 = _yaw_deg(q1)
        angle = _qangle_deg(q0, q1)
        if yaw0 is None or yaw1 is None or angle is None:
            exp['rotation'] = {'measurable': False, 'reasons': ['part_not_observable']}
        else:
            rotation = _wrap180(yaw1 - yaw0)
            tilt = max(0.0, angle - abs(rotation))
            rotation_unc = math.sqrt((math.sqrt(2.0) * ori) ** 2 + (0.25 * tilt) ** 2)
            exp['rotation'] = {'measurable': True, 'value': rotation,
                               'uncertainty': rotation_unc}
            if rotation > 0.0:
                exp['hinge_side'] = 'positive_about_world_z'
            elif rotation < 0.0:
                exp['hinge_side'] = 'negative_about_world_z'
            chord = _dist(c0, c1)
            half = abs(rotation) / 2.0
            if abs(rotation) < hmin:
                exp['hinge'] = {'measurable': False,
                                'reasons': ['rotation_below_hinge_resolution']}
            elif chord <= 0.0:
                exp['hinge'] = {'measurable': False,
                                'reasons': ['no_part_centre_displacement']}
            else:
                sine = math.sin(math.radians(half))
                radius = chord / (2.0 * sine)
                cotan = math.cos(math.radians(half)) / sine
                sigma_rot = math.radians(rotation_unc)
                radius_unc = math.sqrt((csig / (2.0 * sine)) ** 2
                                       + (radius * cotan / 2.0 * sigma_rot) ** 2)
                exp['hinge'] = {'measurable': True, 'value': radius,
                                'uncertainty': radius_unc}
    return exp


def _close(actual, expected, atol, rtol):
    if not _num(actual):
        return 0.0
    tol = atol + rtol * abs(expected)
    return max(0.0, 1.0 - abs(float(actual) - expected) / tol)


def _band(actual, expected, low, high):
    if not _num(actual) or float(actual) <= 0.0 or expected <= 0.0:
        return 0.0
    ratio = float(actual) / expected
    if low <= ratio <= high:
        return 1.0
    if ratio < low:
        return max(0.0, 1.0 - (low - ratio) / low)
    return max(0.0, 1.0 - (ratio - high) / high)


def _quantity(output, key, unc_key, spec, atol, rtol, low, high):
    unav = output.get('unavailability')
    reason = unav.get(key) if isinstance(unav, dict) else None
    value = output.get(key)
    unc = output.get(unc_key)
    if spec['measurable']:
        qv = _close(value, spec['value'], atol, rtol)
        qu = _band(unc, spec['uncertainty'], low, high)
        qr = 1.0 if (isinstance(unav, dict) and reason is None) else 0.0
        return min(qv, qu, qr)
    qv = 1.0 if value is None else 0.0
    qu = 1.0 if unc is None else 0.0
    qr = 1.0 if (isinstance(reason, str) and reason in spec['reasons']) else 0.0
    return min(qv, qu, qr)


def _measure(output, inputs, P):
    exp = _expected(inputs if isinstance(inputs, dict) else {}, P)
    if not isinstance(output, dict):
        return 0.0, {name: 0.0 for name in _MEASUREMENTS}
    q = {}
    q['engagement_grade_quality'] = 1.0 if output.get('engagement') == exp['engagement'] else 0.0
    q['decision_reason_quality'] = (1.0 if output.get('not_decided_reason') == exp['not_decided_reason']
                                    else 0.0)
    change = output.get('aperture_change_rad')
    if exp['aperture_change'] is None:
        ok = (isinstance(change, dict) and _num(change.get('left'))
              and _num(change.get('right')))
        q['aperture_change_quality'] = 1.0 if ok else 0.0
    elif not isinstance(change, dict):
        q['aperture_change_quality'] = 0.0
    else:
        q['aperture_change_quality'] = min(
            _close(change.get('left'), exp['aperture_change']['left'],
                   float(P['aperture_atol_rad']), float(P['aperture_rtol'])),
            _close(change.get('right'), exp['aperture_change']['right'],
                   float(P['aperture_atol_rad']), float(P['aperture_rtol'])))
    pads = output.get('pad_state_end')
    if exp['pad_state_end'] is None:
        ok = (isinstance(pads, dict) and pads.get('left') in _STATES
              and pads.get('right') in _STATES)
        q['pad_state_quality'] = 1.0 if ok else 0.0
    else:
        ok = (isinstance(pads, dict) and pads.get('left') == exp['pad_state_end']['left']
              and pads.get('right') == exp['pad_state_end']['right'])
        q['pad_state_quality'] = 1.0 if ok else 0.0
    q['hinge_side_quality'] = 1.0 if output.get('hinge_side') == exp['hinge_side'] else 0.0
    low = float(P['uncertainty_band_low'])
    high = float(P['uncertainty_band_high'])
    for key, unc_key, spec_key, atol_key, rtol_key, name in _QUANTITIES:
        q[name] = _quantity(output, key, unc_key, exp[spec_key], float(P[atol_key]),
                            float(P[rtol_key]), low, high)
    return min(q.values()), q


def classify_case(case, api):
    inputs = getattr(case, 'inputs', None)
    if not isinstance(inputs, dict):
        return {'evaluation_status': 'unscorable',
                'reason': 'case carries no decoded public window inputs'}
    if _pair(inputs.get('aperture_start_rad')) is None or _pair(inputs.get('aperture_end_rad')) is None:
        return {'evaluation_status': 'quality',
                'reason': 'public window lacks a readable aperture pair, so the frozen table still fixes the aperture_unavailable grade'}
    return {'evaluation_status': 'quality',
            'reason': 'public per-pad aperture pair, gaps and recorded command allow the frozen engagement grade, per-pad state and every displacement/rotation quantity to be recomputed independently'}


def evaluate(output, case, api):
    score, measurements = _measure(output, getattr(case, 'inputs', {}), api.parameters)
    return {'score': score, 'measurements': measurements}


def check_effect(event, api):
    subject = event.subjects[0]
    score, measurements = _measure(subject.output, subject.inputs, api.parameters)
    status = 'pass' if score >= float(api.parameters['effect_min_quality']) else 'fail'
    return {'status': status, 'measurements': measurements,
            'reason': 'graded engagement, per-pad decoding and every measured-or-named-unavailable quantity agree with the public window'}
