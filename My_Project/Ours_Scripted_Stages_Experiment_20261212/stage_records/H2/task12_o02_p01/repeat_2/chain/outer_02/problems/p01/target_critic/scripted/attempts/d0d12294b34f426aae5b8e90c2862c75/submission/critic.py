import math

OPEN = 0.0435
CLOSED = 0.0015
LO, HI = -1.0e-6, 0.05
HINGE_REASON = 'hinge_axis_not_observed'
METRIC_NAMES = ('grade_agreement', 'decision_reason_agreement', 'aperture_change_error_rad',
                'commanded_displacement_error_m', 'command_residual_error_m',
                'achieved_displacement_error_m', 'displacement_ratio_error',
                'joint_rotation_error_deg', 'unmeasurable_discipline', 'reason_discipline',
                'uncertainty_discipline', 'hinge_radius_discipline')
DEFAULT_PARAMETERS = {'e_bad_aperture_rad': 0.004, 'e_bad_displacement_m': 0.02,
                      'e_bad_ratio': 0.3, 'e_bad_rotation_deg': 10.0,
                      'effect_min_quality': 0.9}


def _param(parameters, name):
    try:
        return float(parameters[name])
    except (TypeError, KeyError, IndexError):
        pass
    value = getattr(parameters, name, None)
    try:
        return float(value)
    except (TypeError, ValueError):
        return float(DEFAULT_PARAMETERS[name])


def _params(api):
    parameters = getattr(api, 'parameters', None)
    if parameters is None and isinstance(api, dict):
        parameters = api.get('parameters')
    return parameters if parameters is not None else DEFAULT_PARAMETERS


def _f(value):
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if math.isfinite(out) else None


def _pair(value):
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        return None
    a, b = _f(value[0]), _f(value[1])
    if a is None or b is None:
        return None
    return (a, b)


def _gap(block):
    if not isinstance(block, dict):
        return None
    gap = block.get('gap_public_calls')
    if isinstance(gap, bool) or not isinstance(gap, int) or gap < 0:
        return None
    return gap


def _vec(block, key, size):
    if not isinstance(block, dict):
        return None
    raw = block.get(key)
    if not isinstance(raw, (list, tuple)) or len(raw) != size:
        return None
    out = [_f(item) for item in raw]
    if any(item is None for item in out):
        return None
    return out


def _quat(block, key):
    out = _vec(block, key, 4)
    if out is None:
        return None
    norm = math.sqrt(sum(item * item for item in out))
    if norm <= 0.0:
        return None
    return [item / norm for item in out]


def _dist(a, b):
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b)))


def _yaw(quat):
    w, x, y, z = quat
    return math.degrees(math.atan2(2.0 * (w * z + x * y), 1.0 - 2.0 * (y * y + z * z)))


def _wrap(angle):
    out = math.fmod(angle + 180.0, 360.0)
    if out < 0.0:
        out += 360.0
    return out - 180.0


def _block(value):
    return value if isinstance(value, dict) else None


def _unparseable(inputs):
    checks = ((_block(inputs.get('motion_command')), ('target_position_world', 'target_quaternion_wxyz')),
              (_block(inputs.get('tcp_reference')), ('position_world', 'quaternion_xyzw')),
              (_block(inputs.get('tcp_end')), ('position_world', 'quaternion_xyzw')),
              (_block(inputs.get('part_start')), ('quaternion_wxyz',)),
              (_block(inputs.get('part_end')), ('quaternion_wxyz',)))
    for block, keys in checks:
        if block is None:
            continue
        for key in keys:
            if key.startswith('quaternion'):
                if _quat(block, key) is None:
                    return True
            elif _vec(block, key, 3) is None:
                return True
    return False


def _grade(start, end):
    left, right = end
    l0, r0 = start
    parked_l = left >= OPEN
    parked_r = right >= OPEN
    if parked_l and parked_r:
        if l0 < OPEN or r0 < OPEN:
            return 'slipping', None
        return 'insufficient_evidence', 'no_pad_closure'
    if parked_l or parked_r:
        loaded = (l0 < OPEN) if parked_l else (r0 < OPEN)
        return ('slipping', None) if loaded else ('one_pad_only', None)
    closed_l = left <= CLOSED
    closed_r = right <= CLOSED
    if closed_l and closed_r:
        return 'empty_closed', None
    if closed_l or closed_r:
        if l0 > CLOSED and r0 > CLOSED:
            return 'slipping', None
        return 'one_pad_only', None
    return 'engaged_on_part', None


def _primary(pairs):
    values = [want for want, why in pairs if want is not None]
    return values[0] if values else None


def _expect(inputs):
    data = inputs if isinstance(inputs, dict) else {}
    start = _pair(data.get('aperture_start_rad'))
    end = _pair(data.get('aperture_end_rad'))
    raw_gap = data.get('aperture_start_gap')
    start_gap = raw_gap if isinstance(raw_gap, int) and not isinstance(raw_gap, bool) and raw_gap >= 0 else None

    command = _block(data.get('motion_command'))
    cmd_pos = _vec(command, 'target_position_world', 3)
    cmd_quat = _quat(command, 'target_quaternion_wxyz')
    cmd_gap = _gap(command)

    ref = _block(data.get('tcp_reference'))
    ref_pos = _vec(ref, 'position_world', 3)
    ref_quat = _quat(ref, 'quaternion_xyzw')
    ref_gap = _gap(ref)

    tail = _block(data.get('tcp_end'))
    tail_pos = _vec(tail, 'position_world', 3)
    tail_gap = _gap(tail)

    part_a = _block(data.get('part_start'))
    part_b = _block(data.get('part_end'))
    quat_a = _quat(part_a, 'quaternion_wxyz')
    quat_b = _quat(part_b, 'quaternion_wxyz')
    gap_a = _gap(part_a)
    gap_b = _gap(part_b)

    exp = {'optional_null': {'commanded_pairs': False, 'residual_pairs': False,
                             'achieved_pairs': False, 'ratio_pairs': False,
                             'rotation_pairs': False},
           'grade_alternatives': [], 'reason_alternatives': []}

    if start is None or end is None or any(v < LO or v > HI for v in start + end):
        exp['engagement'], exp['reason'] = 'insufficient_evidence', 'aperture_unavailable'
    elif _unparseable(data):
        exp['engagement'], exp['reason'] = 'insufficient_evidence', 'contradictory_evidence'
    elif start_gap is None or start_gap == 0:
        exp['engagement'], exp['reason'] = 'insufficient_evidence', 'window_order_unavailable'
    elif not (cmd_gap is not None and cmd_pos is not None and cmd_quat is not None
              and 0 <= cmd_gap <= start_gap):
        exp['engagement'], exp['reason'] = 'insufficient_evidence', 'no_motion_commanded'
    else:
        exp['engagement'], exp['reason'] = _grade(start, end)

    tcp_tie = ref is not None and tail is not None and ref_gap is not None and ref_gap == tail_gap
    part_tie = part_a is not None and part_b is not None and gap_a is not None and gap_a == gap_b
    if (tcp_tie or part_tie) and exp['engagement'] != 'insufficient_evidence':
        exp['grade_alternatives'] = [('insufficient_evidence', 'contradictory_evidence')]
        exp['reason_alternatives'] = ['contradictory_evidence']

    if start is None:
        exp['aperture_change'], exp['aperture_change_reason'] = None, 'aperture_start_unavailable'
    elif end is None:
        exp['aperture_change'], exp['aperture_change_reason'] = None, 'aperture_end_unavailable'
    elif any(v < LO or v > HI for v in start + end):
        exp['aperture_change'], exp['aperture_change_reason'] = None, 'aperture_readings_out_of_range'
    else:
        exp['aperture_change'] = (end[0] - start[0], end[1] - start[1])
        exp['aperture_change_reason'] = None

    if cmd_pos is None or cmd_quat is None:
        exp['commanded_pairs'] = [(None, 'no_motion_command')]
    elif start_gap is None or cmd_gap is None or not (0 <= cmd_gap <= start_gap):
        exp['commanded_pairs'] = [(None, 'command_outside_window')]
    elif ref_pos is None or ref_quat is None:
        exp['commanded_pairs'] = [(None, 'no_measured_tcp_pose')]
    elif ref_gap is None or ref_gap < cmd_gap:
        exp['commanded_pairs'] = [(None, 'tcp_pose_after_command')]
    elif ref_gap == cmd_gap:
        exp['commanded_pairs'] = [(None, 'tcp_pose_after_command'), (_dist(ref_pos, cmd_pos), None)]
        exp['optional_null']['commanded_pairs'] = True
    else:
        exp['commanded_pairs'] = [(_dist(ref_pos, cmd_pos), None)]

    if cmd_pos is None or cmd_quat is None:
        exp['residual_pairs'] = [(None, 'no_motion_command')]
    else:
        later = []
        if ref_pos is not None and ref_gap is not None and cmd_gap is not None and ref_gap < cmd_gap:
            later.append((ref_gap, ref_pos))
        if tail_pos is not None and tail_gap is not None and cmd_gap is not None and tail_gap < cmd_gap:
            later.append((tail_gap, tail_pos))
        if later:
            later.sort(key=lambda item: item[0])
            exp['residual_pairs'] = [(_dist(later[0][1], cmd_pos), None)]
        elif ref_pos is None and tail_pos is None:
            exp['residual_pairs'] = [(None, 'no_measured_tcp_pose')]
        else:
            exp['residual_pairs'] = [(None, 'tcp_pose_precedes_command')]

    if ref_pos is None and tail_pos is None:
        exp['achieved_pairs'] = [(None, 'no_measured_tcp_pose')]
    elif ref_pos is None or tail_pos is None:
        exp['achieved_pairs'] = [(None, 'single_tcp_sample')]
    elif ref_gap is None or tail_gap is None or ref_gap <= tail_gap:
        exp['achieved_pairs'] = [(None, 'tcp_poses_not_ordered')]
    else:
        exp['achieved_pairs'] = [(_dist(ref_pos, tail_pos), None)]

    achieved = _primary(exp['achieved_pairs'])
    pairs = []
    if achieved is None:
        pairs = [(None, 'achieved_displacement_unavailable')]
    else:
        for commanded, why in exp['commanded_pairs']:
            if commanded is None:
                pairs.append((None, 'commanded_displacement_unavailable'))
            elif commanded <= 1.0e-9:
                pairs.append((None, 'zero_commanded_displacement'))
            else:
                pairs.append((achieved / commanded, None))
    exp['ratio_pairs'] = pairs

    if part_a is None and part_b is None:
        exp['rotation_pairs'] = [(None, 'no_part_observation')]
    elif quat_a is None or quat_b is None:
        exp['rotation_pairs'] = [(None, 'single_part_observation')]
    elif gap_a is None or gap_b is None or gap_a <= gap_b:
        exp['rotation_pairs'] = [(None, 'part_estimates_not_ordered')]
    else:
        exp['rotation_pairs'] = [(_wrap(_yaw(quat_b) - _yaw(quat_a)), None)]

    return exp


def _pair_error(value, pairs, bad):
    got = _f(value)
    best = bad
    for want, why in pairs:
        if want is None:
            if got is None:
                return 0.0
        elif got is not None:
            best = min(best, abs(got - want))
    return best


def _bad_map(parameters):
    return {'aperture_change_error_rad': _param(parameters, 'e_bad_aperture_rad'),
            'commanded_displacement_error_m': _param(parameters, 'e_bad_displacement_m'),
            'command_residual_error_m': _param(parameters, 'e_bad_displacement_m'),
            'achieved_displacement_error_m': _param(parameters, 'e_bad_displacement_m'),
            'displacement_ratio_error': _param(parameters, 'e_bad_ratio'),
            'joint_rotation_error_deg': _param(parameters, 'e_bad_rotation_deg')}


def _score(measurements, parameters):
    bad = _bad_map(parameters)
    parts = []
    for name, value in measurements.items():
        number = _f(value)
        if number is None:
            parts.append(0.0)
        elif name in bad:
            parts.append(max(0.0, 1.0 - number / bad[name]))
        else:
            parts.append(min(1.0, max(0.0, number)))
    if not parts:
        return 0.0
    score = float(min(parts))
    if score > 0.999999:
        return 1.0
    if score < 1.0e-6:
        return 0.0
    return score


def measure(output, inputs, parameters):
    exp = _expect(inputs)
    out = output if isinstance(output, dict) else {}
    bad_ap = _param(parameters, 'e_bad_aperture_rad')
    bad_m = _param(parameters, 'e_bad_displacement_m')
    m = {}

    grade = out.get('engagement')
    ok = grade == exp['engagement']
    if not ok:
        ok = (grade, out.get('not_decided_reason')) in exp['grade_alternatives']
    m['grade_agreement'] = 1.0 if ok else 0.0

    reason = out.get('not_decided_reason')
    m['decision_reason_agreement'] = 1.0 if (reason == exp['reason'] or reason in exp['reason_alternatives']) else 0.0

    change = out.get('aperture_change_rad') if isinstance(out.get('aperture_change_rad'), dict) else {}
    if exp['aperture_change'] is None:
        m['aperture_change_error_rad'] = 0.0
    else:
        errs = []
        for side, want in zip(('left', 'right'), exp['aperture_change']):
            got = _f(change.get(side))
            errs.append(bad_ap if got is None else min(bad_ap, abs(got - want)))
        m['aperture_change_error_rad'] = max(errs)

    m['commanded_displacement_error_m'] = _pair_error(out.get('commanded_displacement_m'), exp['commanded_pairs'], bad_m)
    m['command_residual_error_m'] = _pair_error(out.get('command_residual_m'), exp['residual_pairs'], bad_m)
    m['achieved_displacement_error_m'] = _pair_error(out.get('achieved_displacement_m'), exp['achieved_pairs'], bad_m)
    m['displacement_ratio_error'] = _pair_error(out.get('displacement_ratio'), exp['ratio_pairs'], _param(parameters, 'e_bad_ratio'))
    m['joint_rotation_error_deg'] = _pair_error(out.get('joint_rotation_deg'), exp['rotation_pairs'], _param(parameters, 'e_bad_rotation_deg'))

    quantities = (('commanded_displacement_m', 'commanded_displacement_reason', 'commanded_pairs'),
                  ('command_residual_m', 'command_residual_reason', 'residual_pairs'),
                  ('achieved_displacement_m', 'achieved_displacement_reason', 'achieved_pairs'),
                  ('displacement_ratio', 'displacement_ratio_reason', 'ratio_pairs'),
                  ('joint_rotation_deg', 'joint_rotation_reason', 'rotation_pairs'))

    ok = True
    for value_key, reason_key, pairs_key in quantities:
        allowed = set(why for want, why in exp[pairs_key])
        if out.get(reason_key) not in allowed:
            ok = False
    if out.get('aperture_change_reason') != exp['aperture_change_reason']:
        ok = False
    if out.get('hinge_radius_reason') != HINGE_REASON:
        ok = False
    m['reason_discipline'] = 1.0 if ok else 0.0

    ok = True
    for value_key, reason_key, pairs_key in quantities:
        got = _f(out.get(value_key))
        if _primary(exp[pairs_key]) is None:
            if got is not None:
                ok = False
        elif got is None and not exp['optional_null'][pairs_key]:
            ok = False
    if exp['aperture_change'] is None:
        if _f(change.get('left')) is not None or _f(change.get('right')) is not None:
            ok = False
    elif _f(change.get('left')) is None or _f(change.get('right')) is None:
        ok = False
    m['unmeasurable_discipline'] = 1.0 if ok else 0.0

    ok = True
    uncertainties = (('commanded_displacement_m', 'commanded_displacement_uncertainty_m', None),
                     ('command_residual_m', 'command_residual_uncertainty_m', None),
                     ('achieved_displacement_m', 'achieved_displacement_uncertainty_m', None),
                     ('displacement_ratio', 'displacement_ratio_uncertainty', None),
                     ('joint_rotation_deg', 'joint_rotation_uncertainty_deg', 20.0))
    for value_key, unc_key, cap in uncertainties:
        got, unc = _f(out.get(value_key)), _f(out.get(unc_key))
        if got is None:
            if unc is not None:
                ok = False
        elif unc is None or unc <= 0.0:
            ok = False
        elif cap is not None and unc > cap + 1.0e-9:
            ok = False
    unc_change = out.get('aperture_change_uncertainty_rad') if isinstance(out.get('aperture_change_uncertainty_rad'), dict) else {}
    for side in ('left', 'right'):
        got, unc = _f(change.get(side)), _f(unc_change.get(side))
        if got is None:
            if unc is not None:
                ok = False
        elif unc is None or unc <= 0.0:
            ok = False
    m['uncertainty_discipline'] = 1.0 if ok else 0.0

    m['hinge_radius_discipline'] = 1.0 if (out.get('hinge_radius_m') is None and out.get('hinge_radius_reason') == HINGE_REASON) else 0.0
    return m


def _inputs_of(case):
    if isinstance(case, dict):
        return case.get('inputs')
    return getattr(case, 'inputs', None)


def classify_case(case, api):
    inputs = _inputs_of(case)
    if not isinstance(inputs, dict):
        return {'evaluation_status': 'unscorable', 'reason': 'public window inputs unavailable'}
    if _unparseable(inputs):
        return {'evaluation_status': 'unscorable', 'reason': 'a supplied pose or quaternion cannot be parsed independently'}
    return {'evaluation_status': 'quality', 'reason': 'independent window reference from the public apertures, command gap, measured poses and part estimates'}


def evaluate(output, case, api):
    inputs = _inputs_of(case)
    parameters = _params(api)
    try:
        measurements = measure(output, inputs if isinstance(inputs, dict) else {}, parameters)
    except Exception:
        measurements = dict((name, 0.0) for name in METRIC_NAMES)
    return {'score': _score(measurements, parameters), 'measurements': measurements}


def check_effect(event, api):
    parameters = _params(api)
    subjects = getattr(event, 'subjects', None) or []
    if not subjects:
        return {'status': 'unknown', 'measurements': {}, 'reason': 'no subject output available'}
    subject = subjects[0]
    inputs = getattr(subject, 'inputs', None)
    if not isinstance(inputs, dict):
        return {'status': 'unknown', 'measurements': {}, 'reason': 'no declared input window'}
    try:
        measurements = measure(getattr(subject, 'output', None), inputs, parameters)
    except Exception:
        return {'status': 'fail', 'measurements': {}, 'reason': 'graded window output could not be measured'}
    score = _score(measurements, parameters)
    status = 'pass' if score >= _param(parameters, 'effect_min_quality') else 'fail'
    return {'status': status, 'measurements': measurements, 'reason': 'graded window output satisfies every necessary quantity, uncertainty and reason check'}
