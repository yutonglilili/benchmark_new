"""Independent critic for the graded pinch / articulated-motion estimator.

Every reference quantity is recomputed from the public window alone (per-pad
apertures, ordered TCP poses, the command target, part estimates). Nothing is
taken from the candidate output, and no quantity is inferred from what the
candidate happened to return. The case score is the minimum over the twelve
necessary measurements, so one fabricated number, one missing measurement or one
wrong named reason cannot be compensated by the other eleven.
"""
import math

_OPEN_DEFAULT = 0.0435
_CLOSED_DEFAULT = 0.0015
_RANGE_DEFAULT = (-1e-06, 0.05)
_READ_SIGMA_DEFAULT = 1e-04
_POSE_SIGMA_DEFAULT = 0.0015
_PART_SIGMA_DEFAULT = 1.5

_ALLOWED = {
    'aperture': ('aperture_start_unavailable', 'aperture_end_unavailable',
                 'aperture_readings_out_of_range'),
    'commanded': ('no_motion_command', 'command_outside_window',
                  'no_measured_tcp_pose', 'tcp_pose_after_command'),
    'residual': ('no_motion_command', 'no_measured_tcp_pose',
                 'tcp_pose_precedes_command'),
    'achieved': ('no_measured_tcp_pose', 'single_tcp_sample',
                 'tcp_poses_not_ordered'),
    'ratio': ('achieved_displacement_unavailable',
              'commanded_displacement_unavailable',
              'zero_commanded_displacement'),
    'rotation': ('no_part_observation', 'single_part_observation',
                 'part_estimates_not_ordered'),
    'hinge': ('hinge_axis_not_observed',),
}

_MEASUREMENT_NAMES = ('grade_agreement', 'decision_reason_agreement',
                      'aperture_change_error_rad',
                      'commanded_displacement_error_m',
                      'command_residual_error_m',
                      'achieved_displacement_error_m',
                      'displacement_ratio_error', 'joint_rotation_error_deg',
                      'unmeasurable_discipline', 'reason_discipline',
                      'uncertainty_discipline', 'hinge_radius_discipline')


# ---------------------------------------------------------------- transport safe
def _num(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        out = float(value)
    except Exception:
        return None
    return out if math.isfinite(out) else None


def _seq(value):
    if value is None:
        return None
    if isinstance(value, (list, tuple)):
        return list(value)
    conv = getattr(value, 'tolist', None)
    if callable(conv):
        try:
            out = conv()
        except Exception:
            return None
        if isinstance(out, (list, tuple)):
            return list(out)
    return None


def _vec(value, size):
    items = _seq(value)
    if items is None or len(items) != size:
        return None
    out = []
    for item in items:
        number = _num(item)
        if number is None:
            return None
        out.append(number)
    return out


def _dict(value):
    return value if isinstance(value, dict) else None


def _path(obj, dotted):
    cur = obj
    for part in dotted.split('.'):
        if not isinstance(cur, dict):
            return None
        cur = cur.get(part)
    return cur


def _clamp01(value):
    number = _num(value)
    if number is None:
        return 0.0
    if number > 0.999999:
        return 1.0
    if number < 1e-06:
        return 0.0
    if number > 1.0:
        return 1.0
    return number


# --------------------------------------------------------------------- params
def _parameters(api):
    params = getattr(api, 'parameters', None)
    if isinstance(params, dict):
        return params
    try:
        return dict(params) if params is not None else {}
    except Exception:
        return {}


def _param(api, name, default):
    number = _num(_parameters(api).get(name))
    return float(default) if number is None else number


def _param_pair(api, name, default):
    items = _seq(_parameters(api).get(name))
    if items is not None and len(items) == 2:
        first = _num(items[0])
        second = _num(items[1])
        if first is not None and second is not None:
            return first, second
    return default


# ---------------------------------------------------------------------- views
def _pose_view(obj):
    data = _dict(obj)
    if data is None:
        return None
    return {'pos': _vec(data.get('position_world'), 3),
            'quat': _vec(data.get('quaternion_xyzw'), 4),
            'gap': _num(data.get('gap_public_calls'))}


def _cmd_view(obj):
    data = _dict(obj)
    if data is None:
        return None
    return {'pos': _vec(data.get('target_position_world'), 3),
            'quat': _vec(data.get('target_quaternion_wxyz'), 4),
            'gap': _num(data.get('gap_public_calls'))}


def _part_view(obj):
    data = _dict(obj)
    if data is None:
        return None
    return {'pos': _vec(data.get('center_world'), 3),
            'quat': _vec(data.get('quaternion_wxyz'), 4),
            'gap': _num(data.get('gap_public_calls'))}


def _bad_quat(quat):
    if quat is None:
        return True
    return math.sqrt(sum(component * component for component in quat)) <= 0.0


def _dist(first, second):
    if first is None or second is None:
        return None
    return math.sqrt(sum((first[i] - second[i]) ** 2 for i in range(3)))


def _yaw_deg(quat):
    w, x, y, z = quat
    return math.degrees(math.atan2(2.0 * (w * z + x * y),
                                   1.0 - 2.0 * (y * y + z * z)))


def _wrap_deg(value):
    out = float(value)
    while out <= -180.0:
        out += 360.0
    while out > 180.0:
        out -= 360.0
    return out


def _null_q(reasons):
    return {'state': 'null', 'value': None, 'unc': None,
            'reasons': set(reasons)}


def _tie_q(reasons):
    return {'state': 'tie', 'value': None, 'unc': None,
            'reasons': set(reasons)}


def _measured_q(value, unc):
    return {'state': 'measured', 'value': value, 'unc': unc, 'reasons': set()}


# ------------------------------------------------------------------ reference
def _inputs_of(case):
    if case is None:
        return None
    value = getattr(case, 'inputs', None)
    if value is None and isinstance(case, dict):
        value = case.get('inputs')
    return value


def _reference(inputs, api):
    open_limit = _param(api, 'open_limit_rad', _OPEN_DEFAULT)
    closed_limit = _param(api, 'closed_limit_rad', _CLOSED_DEFAULT)
    low, high = _param_pair(api, 'joint_range_rad', _RANGE_DEFAULT)
    read_sigma = _param(api, 'read_sigma_rad', _READ_SIGMA_DEFAULT)
    pose_sigma = _param(api, 'pose_sigma_m', _POSE_SIGMA_DEFAULT)
    part_sigma = _param(api, 'part_sigma_deg', _PART_SIGMA_DEFAULT)

    start = _vec(inputs.get('aperture_start_rad'), 2)
    end = _vec(inputs.get('aperture_end_rad'), 2)
    start_gap = _num(inputs.get('aperture_start_gap'))
    command = _cmd_view(inputs.get('motion_command'))
    tcp_ref = _pose_view(inputs.get('tcp_reference'))
    tcp_end = _pose_view(inputs.get('tcp_end'))
    part_start = _part_view(inputs.get('part_start'))
    part_end = _part_view(inputs.get('part_end'))

    cmd_gap = command['gap'] if command is not None else None
    ref_gap = tcp_ref['gap'] if tcp_ref is not None else None
    attributable = (cmd_gap is not None and start_gap is not None
                    and 0.0 <= cmd_gap <= start_gap)

    ref = {}

    # per-pad aperture change, measured from the two readings of this window
    if start is None:
        ref['aperture'] = _null_q(['aperture_start_unavailable'])
    elif end is None:
        ref['aperture'] = _null_q(['aperture_end_unavailable'])
    elif any(v < low or v > high for v in start + end):
        ref['aperture'] = _null_q(['aperture_readings_out_of_range'])
    else:
        unc = math.sqrt(2.0) * read_sigma
        ref['aperture'] = {'state': 'measured',
                           'value': (end[0] - start[0], end[1] - start[1]),
                           'unc': (unc, unc), 'reasons': set()}

    # commanded displacement: measured pose strictly before the command target
    if command is None or command['pos'] is None or cmd_gap is None:
        ref['commanded'] = _null_q(['no_motion_command'])
    elif start_gap is None or cmd_gap < 0.0 or cmd_gap > start_gap:
        reasons = {'command_outside_window'}
        if tcp_ref is None or tcp_ref['pos'] is None:
            reasons.add('no_measured_tcp_pose')
        ref['commanded'] = _null_q(reasons)
    elif tcp_ref is None or tcp_ref['pos'] is None:
        ref['commanded'] = _null_q(['no_measured_tcp_pose'])
    elif ref_gap is None:
        ref['commanded'] = _tie_q(['tcp_pose_after_command'])
    elif ref_gap > cmd_gap:
        ref['commanded'] = _measured_q(_dist(tcp_ref['pos'], command['pos']),
                                       pose_sigma)
    elif ref_gap == cmd_gap:
        ref['commanded'] = _tie_q(['tcp_pose_after_command'])
    else:
        ref['commanded'] = _null_q(['tcp_pose_after_command'])

    # residual of a measured pose that postdates the command
    if command is None or command['pos'] is None or cmd_gap is None:
        ref['residual'] = _null_q(['no_motion_command'])
    elif tcp_ref is None or tcp_ref['pos'] is None:
        ref['residual'] = _null_q(['no_measured_tcp_pose'])
    elif ref_gap is None:
        ref['residual'] = _null_q(['no_measured_tcp_pose',
                                   'tcp_pose_precedes_command'])
    elif ref_gap < cmd_gap:
        ref['residual'] = _measured_q(_dist(tcp_ref['pos'], command['pos']),
                                      pose_sigma)
    elif ref_gap == cmd_gap:
        ref['residual'] = _tie_q(['tcp_pose_precedes_command'])
    else:
        ref['residual'] = _null_q(['tcp_pose_precedes_command'])

    # achieved travel needs two ordered measured poses of the same window
    if tcp_ref is None and tcp_end is None:
        ref['achieved'] = _null_q(['no_measured_tcp_pose'])
    elif tcp_ref is None or tcp_end is None:
        ref['achieved'] = _null_q(['single_tcp_sample'])
    else:
        end_gap = tcp_end['gap']
        if (ref_gap is None or end_gap is None or tcp_ref['pos'] is None
                or tcp_end['pos'] is None):
            ref['achieved'] = _null_q(['tcp_poses_not_ordered'])
        elif ref_gap > end_gap:
            ref['achieved'] = _measured_q(_dist(tcp_ref['pos'], tcp_end['pos']),
                                          math.sqrt(2.0) * pose_sigma)
        else:
            ref['achieved'] = _null_q(['tcp_poses_not_ordered'])

    # displacement ratio only when both terms are measured
    achieved = ref['achieved']
    commanded = ref['commanded']
    if achieved['state'] != 'measured':
        reasons = {'achieved_displacement_unavailable'}
        if commanded['state'] != 'measured':
            reasons.add('commanded_displacement_unavailable')
        ref['ratio'] = _null_q(reasons)
    elif commanded['state'] != 'measured':
        ref['ratio'] = _null_q(['commanded_displacement_unavailable'])
    else:
        denom = commanded['value']
        numer = achieved['value']
        if denom is None or abs(denom) <= 1e-09:
            ref['ratio'] = _null_q(['zero_commanded_displacement'])
        else:
            value = numer / denom
            if numer is not None and abs(numer) > 1e-12:
                rel_a = achieved['unc'] / abs(numer)
                rel_c = commanded['unc'] / abs(denom)
                unc = abs(value) * math.sqrt(rel_a * rel_a + rel_c * rel_c)
            else:
                unc = 0.0
            ref['ratio'] = _measured_q(value, unc)

    # articulated rotation needs two ordered estimates of the same door panel
    if part_start is None and part_end is None:
        ref['rotation'] = _null_q(['no_part_observation'])
    elif part_start is None or part_end is None:
        ref['rotation'] = _null_q(['single_part_observation'])
    else:
        first_gap = part_start['gap']
        second_gap = part_end['gap']
        if (first_gap is None or second_gap is None
                or _bad_quat(part_start['quat']) or _bad_quat(part_end['quat'])):
            ref['rotation'] = _null_q(['part_estimates_not_ordered'])
        elif first_gap > second_gap:
            value = _wrap_deg(_yaw_deg(part_end['quat']) - _yaw_deg(part_start['quat']))
            ref['rotation'] = _measured_q(value, math.sqrt(2.0) * part_sigma)
        else:
            ref['rotation'] = _null_q(['part_estimates_not_ordered'])

    ref['hinge'] = _null_q(['hinge_axis_not_observed'])

    # contradictory supplied evidence
    contradiction = False
    for view in (tcp_ref, tcp_end):
        if view is not None and (view['pos'] is None or _bad_quat(view['quat'])):
            contradiction = True
    if command is not None and (command['pos'] is None
                               or _bad_quat(command['quat'])):
        contradiction = True
    for view in (part_start, part_end):
        if view is not None and (view['pos'] is None or _bad_quat(view['quat'])):
            contradiction = True
    for first, second in ((part_start, part_end), (tcp_ref, tcp_end)):
        if first is not None and second is not None:
            if (first['gap'] is not None and second['gap'] is not None
                    and first['gap'] == second['gap']):
                contradiction = True

    # refusal priority, then the ordered grade table
    if (start is None or end is None
            or any(v < low or v > high for v in start + end)):
        engagement, reason = 'insufficient_evidence', 'aperture_unavailable'
    elif contradiction:
        engagement, reason = 'insufficient_evidence', 'contradictory_evidence'
    elif start_gap is None or start_gap == 0:
        engagement, reason = 'insufficient_evidence', 'window_order_unavailable'
    elif not attributable:
        engagement, reason = 'insufficient_evidence', 'no_motion_commanded'
    else:
        parked = [value >= open_limit for value in end]
        closed = [value <= closed_limit for value in end]
        loaded = [value < open_limit for value in start]
        if parked[0] and parked[1]:
            if loaded[0] or loaded[1]:
                engagement, reason = 'slipping', None
            else:
                engagement, reason = 'insufficient_evidence', 'no_pad_closure'
        elif parked[0] or parked[1]:
            index = 0 if parked[0] else 1
            if loaded[index]:
                engagement, reason = 'slipping', None
            else:
                engagement, reason = 'one_pad_only', None
        elif closed[0] and closed[1]:
            engagement, reason = 'empty_closed', None
        elif closed[0] or closed[1]:
            if start[0] > closed_limit and start[1] > closed_limit:
                engagement, reason = 'slipping', None
            else:
                engagement, reason = 'one_pad_only', None
        else:
            engagement, reason = 'engaged_on_part', None

    ref['engagement'] = engagement
    ref['reason'] = reason
    return ref


# --------------------------------------------------------------- measurements
def _error_quality(error, scale):
    if error is None or scale is None or not (scale > 0.0):
        return 0.0
    return _clamp01(1.0 - error / scale)


def _null_ok(ref_q, values):
    if ref_q['state'] == 'measured':
        return all(value is not None for value in values)
    if ref_q['state'] == 'tie':
        return True
    return all(value is None for value in values)


def _reason_ok(ref_q, values, reasons):
    ok = True
    if ref_q['state'] == 'measured':
        for value, reason in zip(values, reasons):
            if value is not None and reason is not None:
                ok = False
        return ok
    if ref_q['state'] == 'tie':
        for value, reason in zip(values, reasons):
            if value is not None and reason is not None:
                ok = False
            if value is None and not isinstance(reason, str):
                ok = False
        return ok
    for value, reason in zip(values, reasons):
        if value is not None:
            if reason is not None:
                ok = False
        else:
            if not isinstance(reason, str) or reason not in ref_q['reasons']:
                ok = False
    return ok


def _unc_ok(values, uncs, low, high):
    ok = True
    for value, unc in zip(values, uncs):
        if value is not None:
            if unc is None or unc < low or unc > high:
                ok = False
        else:
            if unc is not None:
                ok = False
    return ok


def evaluate(output, case, api):
    inputs = _inputs_of(case)
    if not isinstance(inputs, dict):
        inputs = {}
    ref = _reference(inputs, api)

    e_bad_aperture = _param(api, 'e_bad_aperture_rad', 0.004)
    e_bad_displacement = _param(api, 'e_bad_displacement_m', 0.02)
    e_bad_ratio = _param(api, 'e_bad_ratio', 0.3)
    e_bad_rotation = _param(api, 'e_bad_rotation_deg', 10.0)

    out = output if isinstance(output, dict) else {}

    engagement = _path(out, 'engagement')
    not_decided = _path(out, 'not_decided_reason')

    ap_l = _num(_path(out, 'aperture_change_rad.left'))
    ap_r = _num(_path(out, 'aperture_change_rad.right'))
    ap_ul = _num(_path(out, 'aperture_change_uncertainty_rad.left'))
    ap_ur = _num(_path(out, 'aperture_change_uncertainty_rad.right'))
    ap_reason = _path(out, 'aperture_change_reason')

    cm_value = _num(_path(out, 'commanded_displacement_m'))
    cm_unc = _num(_path(out, 'commanded_displacement_uncertainty_m'))
    cm_reason = _path(out, 'commanded_displacement_reason')

    rs_value = _num(_path(out, 'command_residual_m'))
    rs_unc = _num(_path(out, 'command_residual_uncertainty_m'))
    rs_reason = _path(out, 'command_residual_reason')

    ac_value = _num(_path(out, 'achieved_displacement_m'))
    ac_unc = _num(_path(out, 'achieved_displacement_uncertainty_m'))
    ac_reason = _path(out, 'achieved_displacement_reason')

    rt_value = _num(_path(out, 'displacement_ratio'))
    rt_unc = _num(_path(out, 'displacement_ratio_uncertainty'))
    rt_reason = _path(out, 'displacement_ratio_reason')

    jr_value = _num(_path(out, 'joint_rotation_deg'))
    jr_unc = _num(_path(out, 'joint_rotation_uncertainty_deg'))
    jr_reason = _path(out, 'joint_rotation_reason')

    hg_value = _num(_path(out, 'hinge_radius_m'))
    hg_reason = _path(out, 'hinge_radius_reason')

    # grade and refusal reason
    expected_grade = ref['engagement']
    expected_reason = ref['reason']
    if engagement == expected_grade:
        grade_quality = 1.0
    elif (engagement == 'insufficient_evidence'
          and expected_grade == 'insufficient_evidence'):
        grade_quality = 0.75
    else:
        grade_quality = 0.0

    if expected_reason is None:
        reason_quality = 1.0 if (engagement != 'insufficient_evidence'
                                 and not_decided is None) else 0.0
    elif engagement != 'insufficient_evidence' or not_decided is None:
        reason_quality = 0.0
    elif not_decided == expected_reason:
        reason_quality = 1.0
    else:
        reason_quality = 0.5

    # numeric agreement where an independent number exists
    if ref['aperture']['state'] == 'measured':
        want = ref['aperture']['value']
        if ap_l is None or ap_r is None:
            aperture_quality = 0.0
        else:
            aperture_quality = _error_quality(
                max(abs(ap_l - want[0]), abs(ap_r - want[1])), e_bad_aperture)
    else:
        aperture_quality = 1.0

    def _scalar_quality(ref_q, value, scale):
        if ref_q['state'] != 'measured':
            return 1.0
        if value is None:
            return 0.0
        return _error_quality(abs(value - ref_q['value']), scale)

    commanded_quality = _scalar_quality(ref['commanded'], cm_value, e_bad_displacement)
    residual_quality = _scalar_quality(ref['residual'], rs_value, e_bad_displacement)
    achieved_quality = _scalar_quality(ref['achieved'], ac_value, e_bad_displacement)
    ratio_quality = _scalar_quality(ref['ratio'], rt_value, e_bad_ratio)
    rotation_quality = _scalar_quality(ref['rotation'], jr_value, e_bad_rotation)

    checks = (
        (ref['aperture'], (ap_l, ap_r), (ap_ul, ap_ur), (ap_reason, ap_reason), 0.0, 0.01),
        (ref['commanded'], (cm_value,), (cm_unc,), (cm_reason,), 0.0, 0.05),
        (ref['residual'], (rs_value,), (rs_unc,), (rs_reason,), 0.0, 0.05),
        (ref['achieved'], (ac_value,), (ac_unc,), (ac_reason,), 0.0, 0.05),
        (ref['ratio'], (rt_value,), (rt_unc,), (rt_reason,), 0.0, 5.0),
        (ref['rotation'], (jr_value,), (jr_unc,), (jr_reason,), 0.0, 20.0),
        (ref['hinge'], (hg_value,), (None,), (hg_reason,), 0.0, 0.0),
    )

    null_ok = True
    stated_ok = True
    unc_ok = True
    for ref_q, values, uncs, reasons, low, high in checks:
        if not _null_ok(ref_q, values):
            null_ok = False
        if not _reason_ok(ref_q, values, reasons):
            stated_ok = False
        if not _unc_ok(values, uncs, low, high):
            unc_ok = False

    for name in _ALLOWED:
        pass

    unmeasurable_quality = 1.0 if null_ok else 0.0
    stated_reason_quality = 1.0 if stated_ok else 0.0
    uncertainty_quality = 1.0 if unc_ok else 0.0
    hinge_quality = 1.0 if (hg_value is None
                            and hg_reason == 'hinge_axis_not_observed') else 0.0

    measurements = {
        'grade_agreement': _clamp01(grade_quality),
        'decision_reason_agreement': _clamp01(reason_quality),
        'aperture_change_error_rad': _clamp01(aperture_quality),
        'commanded_displacement_error_m': _clamp01(commanded_quality),
        'command_residual_error_m': _clamp01(residual_quality),
        'achieved_displacement_error_m': _clamp01(achieved_quality),
        'displacement_ratio_error': _clamp01(ratio_quality),
        'joint_rotation_error_deg': _clamp01(rotation_quality),
        'unmeasurable_discipline': unmeasurable_quality,
        'reason_discipline': stated_reason_quality,
        'uncertainty_discipline': uncertainty_quality,
        'hinge_radius_discipline': hinge_quality,
    }
    score = min(measurements[name] for name in _MEASUREMENT_NAMES)
    return {'score': _clamp01(score), 'measurements': measurements}


class _Case(object):
    def __init__(self, inputs):
        self.inputs = inputs


def classify_case(case, api):
    inputs = _inputs_of(case)
    if not isinstance(inputs, dict):
        return {'evaluation_status': 'unscorable',
                'reason': 'no decoded public pinch window'}
    start = _vec(inputs.get('aperture_start_rad'), 2)
    end = _vec(inputs.get('aperture_end_rad'), 2)
    if start is None and end is None and inputs.get('motion_command') is None:
        return {'evaluation_status': 'unscorable',
                'reason': 'window carries neither aperture nor command evidence'}
    return {'evaluation_status': 'quality',
            'reason': 'independent public window: per-pad apertures, ordered TCP '
                      'poses, command target and part estimates'}


def check_effect(event, api):
    subjects = getattr(event, 'subjects', None)
    if not subjects:
        return {'status': 'unknown', 'measurements': {},
                'reason': 'no subject output was supplied'}
    subject = subjects[0]
    inputs = getattr(subject, 'inputs', None)
    if not isinstance(inputs, dict):
        inputs = _inputs_of(subject)
    if not isinstance(inputs, dict):
        return {'status': 'unknown', 'measurements': {},
                'reason': 'subject window inputs are unavailable'}
    result = evaluate(getattr(subject, 'output', None), _Case(inputs), api)
    threshold = _param(api, 'effect_min_quality', 0.9)
    status = 'pass' if result['score'] >= threshold else 'fail'
    return {'status': status, 'measurements': result['measurements'],
            'reason': 'graded window quality %.3f against minimum %.3f'
                      % (result['score'], threshold)}
