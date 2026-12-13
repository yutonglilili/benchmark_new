import math

OPEN_LIMIT = 0.0435
PARK_BAND = 0.0420
CLOSED_LIMIT = 0.0015
SANITY_LO = -1.0e-6
SANITY_HI = 0.05
COMMAND_REASONS = ('no_command', 'command_outside_window', 'pose_outside_window')


def _num(value):
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    if out != out:
        return None
    if out == float('inf') or out == float('-inf'):
        return None
    return out


def _pair(value):
    if value is None:
        return None
    try:
        items = list(value)
    except TypeError:
        return None
    if len(items) != 2:
        return None
    left = _num(items[0])
    right = _num(items[1])
    if left is None or right is None:
        return None
    return (left, right)


def _dict(value):
    return value if isinstance(value, dict) else {}


def _gap(block):
    if not isinstance(block, dict):
        return None
    gap = block.get('gap_public_calls')
    if isinstance(gap, bool):
        return None
    return _num(gap)


def _pos(block, key):
    if not isinstance(block, dict):
        return None
    raw = block.get(key)
    try:
        items = [_num(x) for x in list(raw)]
    except TypeError:
        return None
    if len(items) != 3 or any(x is None for x in items):
        return None
    return items


def _quat_wxyz(block):
    if not isinstance(block, dict):
        return None
    raw = block.get('quaternion_wxyz')
    try:
        items = [_num(x) for x in list(raw)]
    except TypeError:
        return None
    if len(items) != 4 or any(x is None for x in items):
        return None
    norm = math.sqrt(sum(x * x for x in items))
    if norm <= 0.0:
        return None
    return [x / norm for x in items]


def _yaw_deg(quat):
    w, x, y, z = quat
    siny = 2.0 * (w * z + x * y)
    cosy = 1.0 - 2.0 * (y * y + z * z)
    return math.degrees(math.atan2(siny, cosy))


def _inputs(case):
    data = getattr(case, 'inputs', None)
    if isinstance(data, dict):
        return data
    if isinstance(case, dict) and isinstance(case.get('inputs'), dict):
        return case['inputs']
    return {}


def expected_grade(inp):
    start = _pair(inp.get('aperture_start_rad'))
    end = _pair(inp.get('aperture_end_rad'))
    if start is None or end is None:
        return ('insufficient_evidence', 'aperture_unavailable')
    for value in list(start) + list(end):
        if value < SANITY_LO or value > SANITY_HI:
            return ('insufficient_evidence', 'contradictory_evidence')
    gap = _num(inp.get('aperture_start_gap'))
    if gap is None:
        return ('insufficient_evidence', 'aperture_unavailable')
    if gap <= 0.0:
        return ('insufficient_evidence', 'contradictory_evidence')
    command = inp.get('motion_command')
    command_gap = _gap(command)
    if not isinstance(command, dict) or command_gap is None:
        return ('insufficient_evidence', 'no_motion_commanded')
    if command_gap < 0.0 or command_gap > gap:
        return ('insufficient_evidence', 'no_motion_commanded')
    parked = [end[0] >= PARK_BAND, end[1] >= PARK_BAND]
    closed = [end[0] <= CLOSED_LIMIT, end[1] <= CLOSED_LIMIT]
    loaded = [start[0] > CLOSED_LIMIT and start[0] < PARK_BAND,
              start[1] > CLOSED_LIMIT and start[1] < PARK_BAND]
    if parked[0] and parked[1]:
        if loaded[0] or loaded[1]:
            return ('slipping', None)
        return ('insufficient_evidence', 'no_aperture_response')
    if closed[0] and closed[1]:
        return ('empty_closed', None)
    if closed[0] != closed[1]:
        if start[0] > CLOSED_LIMIT and start[1] > CLOSED_LIMIT:
            return ('slipping', None)
        return ('one_pad_only', None)
    if parked[0] != parked[1]:
        index = 0 if parked[0] else 1
        if loaded[index]:
            return ('slipping', None)
        return ('one_pad_only', None)
    return ('engaged_on_part', None)


def expected_commanded(inp):
    tcp = inp.get('tcp_reference')
    command = inp.get('motion_command')
    if not isinstance(tcp, dict) or not isinstance(command, dict):
        return None
    gap = _num(inp.get('aperture_start_gap'))
    tcp_gap = _gap(tcp)
    command_gap = _gap(command)
    if gap is None or tcp_gap is None or command_gap is None:
        return None
    if tcp_gap > gap or command_gap > gap:
        return None
    pose = _pos(tcp, 'position_world')
    target = _pos(command, 'target_position_world')
    if pose is None or target is None:
        return None
    return math.sqrt(sum((a - b) ** 2 for a, b in zip(pose, target)))


def commanded_reason(inp):
    command = inp.get('motion_command')
    if not isinstance(command, dict):
        return 'no_command'
    gap = _num(inp.get('aperture_start_gap'))
    command_gap = _gap(command)
    if gap is None or command_gap is None or command_gap > gap:
        return 'command_outside_window'
    return 'pose_outside_window'


def expected_rotation(inp):
    first = inp.get('part_start')
    second = inp.get('part_end')
    if not isinstance(first, dict) or not isinstance(second, dict):
        return None
    g1 = _gap(first)
    g2 = _gap(second)
    q1 = _quat_wxyz(first)
    q2 = _quat_wxyz(second)
    if g1 is None or g2 is None or q1 is None or q2 is None or g1 == g2:
        return None
    earlier = q1 if g1 > g2 else q2
    later = q2 if g1 > g2 else q1
    delta = _yaw_deg(later) - _yaw_deg(earlier)
    while delta > 180.0:
        delta -= 360.0
    while delta <= -180.0:
        delta += 360.0
    return delta


def discipline_failures(inp, out):
    fails = []
    unavailable = _dict(out.get('unavailable'))
    if _num(out.get('achieved_displacement_m')) is not None:
        fails.append('achieved_number')
    if unavailable.get('achieved_displacement_m') != 'single_tcp_sample':
        fails.append('achieved_reason')
    if _num(out.get('displacement_ratio')) is not None:
        fails.append('ratio_number')
    ratio_reason = unavailable.get('displacement_ratio')
    if expected_commanded(inp) is None:
        allowed = COMMAND_REASONS + ('single_tcp_sample',)
        if ratio_reason not in allowed:
            fails.append('ratio_reason')
    elif ratio_reason != 'single_tcp_sample':
        fails.append('ratio_reason')
    if _num(out.get('hinge_radius_m')) is not None:
        fails.append('hinge_number')
    if unavailable.get('hinge_radius_m') != 'not_identifiable_from_one_arc':
        fails.append('hinge_reason')
    rotation = expected_rotation(inp)
    if rotation is None:
        if _num(out.get('joint_rotation_deg')) is not None:
            fails.append('rotation_number')
        if _num(out.get('joint_rotation_uncertainty_deg')) is not None:
            fails.append('rotation_uncertainty_number')
        if unavailable.get('joint_rotation_deg') != 'no_ordered_part_pair':
            fails.append('rotation_reason')
    else:
        value = _num(out.get('joint_rotation_deg'))
        if value is None:
            fails.append('rotation_missing')
        else:
            err = abs(value - rotation)
            err = min(err, abs(err - 360.0))
            if err > 1.0:
                fails.append('rotation_value')
        unc = _num(out.get('joint_rotation_uncertainty_deg'))
        if unc is None or unc < 0.0 or unc > 15.0:
            fails.append('rotation_uncertainty')
    return fails


def measure(inp, out, parameters):
    aperture_tol = float(parameters.get('aperture_tol_rad', 0.0005))
    commanded_tol = float(parameters.get('commanded_tol_m', 0.001))
    grade, reason = expected_grade(inp)
    grade_quality = 1.0 if out.get('engagement') == grade else 0.0
    if grade == 'insufficient_evidence':
        reason_quality = 1.0 if out.get('not_decided_reason') == reason else 0.0
    else:
        reason_quality = 1.0 if out.get('not_decided_reason') is None else 0.0
    start = _pair(inp.get('aperture_start_rad'))
    end = _pair(inp.get('aperture_end_rad'))
    aperture_err = None
    aperture_quality = 0.0
    if start is not None and end is not None:
        change = _dict(out.get('aperture_change_rad'))
        left = _num(change.get('left'))
        right = _num(change.get('right'))
        if left is not None and right is not None:
            aperture_err = max(abs(left - (end[0] - start[0])),
                               abs(right - (end[1] - start[1])))
            aperture_quality = max(0.0, 1.0 - aperture_err / aperture_tol)
    commanded = expected_commanded(inp)
    commanded_err = None
    unavailable = _dict(out.get('unavailable'))
    reported = _num(out.get('commanded_displacement_m'))
    if commanded is not None:
        if reported is None:
            commanded_quality = 0.0
        else:
            commanded_err = abs(reported - commanded)
            commanded_quality = max(0.0, 1.0 - commanded_err / commanded_tol)
    else:
        wanted = commanded_reason(inp)
        if reported is None and unavailable.get('commanded_displacement_m') == wanted:
            commanded_quality = 1.0
        else:
            commanded_quality = 0.0
    fails = discipline_failures(inp, out)
    discipline_quality = 1.0 if not fails else 0.0
    score = min(grade_quality, reason_quality, aperture_quality,
                commanded_quality, discipline_quality)
    score = max(0.0, float(score))
    measurements = {'grade_agreement': grade_quality,
                    'reason_agreement': reason_quality,
                    'aperture_change_error_rad': aperture_err,
                    'commanded_displacement_error_m': commanded_err,
                    'unavailability_failures': float(len(fails))}
    return score, measurements


def classify_case(case, api):
    inp = _inputs(case)
    if _pair(inp.get('aperture_start_rad')) is None or _pair(inp.get('aperture_end_rad')) is None:
        return {'evaluation_status': 'unscorable',
                'reason': 'the window has no usable start/end aperture pair'}
    return {'evaluation_status': 'quality',
            'reason': 'public per-pad aperture window with a recorded command ordering'}


def evaluate(output, case, api):
    inp = _inputs(case)
    if not isinstance(output, dict):
        return {'score': 0.0,
                'measurements': {'grade_agreement': 0.0, 'reason_agreement': 0.0,
                                 'aperture_change_error_rad': None,
                                 'commanded_displacement_error_m': None,
                                 'unavailability_failures': 1.0}}
    score, measurements = measure(inp, output, api.parameters)
    return {'score': score, 'measurements': measurements}


def check_effect(event, api):
    subject = event.subjects[0]
    score, measurements = measure(_inputs_of(subject), subject.output, api.parameters)
    threshold = float(api.parameters.get('effect_min_quality', 0.95))
    status = 'pass' if score >= threshold else 'fail'
    return {'status': status, 'measurements': measurements,
            'reason': 'decided grade, measured residual and honest per-quantity unavailability of the same public window'}


def _inputs_of(subject):
    data = getattr(subject, 'inputs', None)
    if isinstance(data, dict):
        return data
    return {}
