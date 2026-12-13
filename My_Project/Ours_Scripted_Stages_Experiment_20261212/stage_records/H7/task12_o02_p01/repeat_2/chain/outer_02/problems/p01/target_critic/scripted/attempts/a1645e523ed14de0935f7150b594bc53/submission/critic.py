import math

OPEN = 0.0435
CLOSED = 0.0015
LO = -1e-6
HI = 0.05
AP_SIG = 0.0010
TCP_SIG = 0.0050
ROT_SIG = 1.5
PT_SIG = 0.0020
MIN_ROT = 0.5
MIN_CHORD = 0.0050
SIG_AP = math.sqrt(2.0) * AP_SIG
SIG_TCP = math.sqrt(2.0) * TCP_SIG
SIG_ROT = math.sqrt(2.0) * ROT_SIG
SIG_PT = math.sqrt(2.0) * PT_SIG
try:
    from critic_math import ratio_uncertainty as _ratio_u
    from critic_math import chord_radius as _chord_r
except Exception:
    _ratio_u = None
    _chord_r = None


def _inputs(case):
    v = getattr(case, 'inputs', None)
    if v is None and isinstance(case, dict):
        v = case.get('inputs')
    if v is None:
        raise ValueError('case inputs unavailable')
    return v


def _f(v):
    if v is None or isinstance(v, bool):
        return None
    try:
        r = float(v)
    except Exception:
        return None
    return r if math.isfinite(r) else None


def _pair(v):
    items = [None, None] if v is None else list(v)
    while len(items) < 2:
        items.append(None)
    return [_f(items[0]), _f(items[1])]


def _g(v):
    if v is None or isinstance(v, bool):
        return None
    return int(v)


def _d(a, b):
    return math.sqrt(sum((float(a[i]) - float(b[i])) ** 2 for i in (0, 1, 2)))


def _state(v):
    if v >= OPEN:
        return 'open'
    if v <= CLOSED:
        return 'closed'
    return 'deflected'


def _wrap(a):
    r = math.fmod(a, 360.0)
    if r <= -180.0:
        r += 360.0
    if r > 180.0:
        r -= 360.0
    return r


def _unit(q):
    if q is None:
        return None
    items = [float(x) for x in list(q)]
    if len(items) != 4 or not all(math.isfinite(x) for x in items):
        return None
    n = math.sqrt(sum(x * x for x in items))
    if n == 0.0 or not math.isfinite(n):
        return None
    return [x / n for x in items]


def _yaw(q):
    w = q[0]
    x = q[1]
    y = q[2]
    z = q[3]
    return math.degrees(math.atan2(2.0 * (x * y + w * z), 1.0 - 2.0 * (y * y + z * z)))


def _qang(a, b):
    other = [-x for x in b] if sum(x * y for x, y in zip(a, b)) < 0.0 else list(b)
    diff = math.sqrt(sum((x - y) ** 2 for x, y in zip(a, other)))
    total = math.sqrt(sum((x + y) ** 2 for x, y in zip(a, other)))
    return math.degrees(4.0 * math.atan2(diff, total))


def classify_case(case, api):
    return {'evaluation_status': 'quality', 'reason': 'every schema-valid window is graded by the published fixed-order rule table and every quantity is either measured with its uncertainty or null with its own specific reason'}


def expected_output(case, api):
    inp = _inputs(case)
    start = _pair(inp.get('aperture_start_rad'))
    end = _pair(inp.get('aperture_end_rad'))
    gap = _g(inp.get('aperture_start_gap'))
    cmd = inp.get('motion_command')
    tcp_in = inp.get('tcp_samples')
    tcp = [] if tcp_in is None else list(tcp_in)
    part_in = inp.get('part_samples')
    part = [] if part_in is None else list(part_in)
    reason = {'aperture_change_left': None, 'aperture_change_right': None, 'commanded_displacement': None, 'achieved_displacement': None, 'displacement_ratio': None, 'joint_rotation': None, 'hinge_radius': None}
    engagement = None
    not_decided = None
    if start[0] is None or start[1] is None or end[0] is None or end[1] is None:
        engagement = 'insufficient_evidence'
        not_decided = 'aperture_unavailable'
    elif any(v < LO or v > HI for v in (start[0], start[1], end[0], end[1])):
        engagement = 'insufficient_evidence'
        not_decided = 'contradictory_evidence'
    elif gap is None or gap < 1:
        engagement = 'insufficient_evidence'
        not_decided = 'contradictory_evidence'
    elif cmd is None:
        engagement = 'insufficient_evidence'
        not_decided = 'no_motion_commanded'
    else:
        sl = _state(end[0])
        sr = _state(end[1])
        retracted = (sl == 'open' and CLOSED < start[0] < OPEN) or (sr == 'open' and CLOSED < start[1] < OPEN)
        if retracted:
            engagement = 'slipping'
        elif sl == 'open' and sr == 'open':
            engagement = 'insufficient_evidence'
            not_decided = 'no_closure_under_command'
        elif (sl == 'open' and sr == 'closed') or (sl == 'closed' and sr == 'open'):
            engagement = 'insufficient_evidence'
            not_decided = 'contradictory_evidence'
        elif sl == 'closed' and sr == 'closed':
            engagement = 'empty_closed'
        elif sl == 'deflected' and sr == 'deflected':
            engagement = 'engaged_on_part'
        else:
            engagement = 'one_pad_only'
    change = {'left': None, 'right': None}
    change_sigma = {'left': None, 'right': None}
    for i, key in ((0, 'left'), (1, 'right')):
        a = start[i]
        b = end[i]
        if a is None or b is None:
            reason['aperture_change_' + key] = 'aperture_reading_missing'
        elif a < LO or a > HI or b < LO or b > HI:
            reason['aperture_change_' + key] = 'aperture_reading_out_of_range'
        else:
            change[key] = b - a
            change_sigma[key] = SIG_AP
    samples = [{'gap': _g(s.get('gap_public_calls')), 'pos': s.get('position_world')} for s in tcp]
    commanded = None
    commanded_sigma = None
    if not isinstance(cmd, dict):
        reason['commanded_displacement'] = 'no_motion_command'
    else:
        cg = _g(cmd.get('gap_public_calls'))
        if cg is None:
            reason['commanded_displacement'] = 'command_gap_unknown'
        elif not samples:
            reason['commanded_displacement'] = 'no_tcp_sample'
        else:
            inside = [s for s in samples if s['gap'] is not None and gap is not None and s['gap'] <= gap]
            if not inside:
                reason['commanded_displacement'] = 'tcp_sample_outside_window'
            else:
                before = [s for s in inside if s['gap'] > cg]
                if not before:
                    reason['commanded_displacement'] = 'tcp_sample_not_before_command'
                else:
                    pick = min(before, key=lambda s: s['gap'])
                    commanded = _d(cmd.get('target_position_world'), pick['pos'])
                    commanded_sigma = SIG_TCP
    achieved = None
    achieved_sigma = None
    win = [s for s in samples if s['gap'] is not None and gap is not None and s['gap'] <= gap]
    wg = [s['gap'] for s in win]
    if not samples:
        reason['achieved_displacement'] = 'no_tcp_sample'
    elif len(win) < 2 or len(set(wg)) != len(wg):
        reason['achieved_displacement'] = 'single_tcp_sample' if len(samples) == 1 else 'tcp_samples_not_ordered'
    else:
        last = min(win, key=lambda s: s['gap'])
        first = max(win, key=lambda s: s['gap'])
        achieved = _d(last['pos'], first['pos'])
        achieved_sigma = SIG_TCP
    ratio = None
    ratio_sigma = None
    if commanded is None:
        reason['displacement_ratio'] = 'commanded_displacement_unavailable'
    elif achieved is None:
        reason['displacement_ratio'] = 'achieved_displacement_unavailable'
    elif commanded == 0.0:
        reason['displacement_ratio'] = 'zero_commanded_displacement'
    else:
        ratio = achieved / commanded
        if _ratio_u is not None:
            ratio_sigma = float(_ratio_u(achieved, commanded, achieved_sigma, commanded_sigma))
        else:
            ratio_sigma = math.hypot(achieved_sigma / commanded, ratio * commanded_sigma / commanded)
    parts = [{'gap': _g(p.get('gap_public_calls')), 'q': _unit(p.get('quaternion_wxyz')), 'raw': p} for p in part]
    ready_parts = [p for p in parts if p['gap'] is not None]
    pg = [p['gap'] for p in ready_parts]
    rotation = None
    rotation_sigma = None
    early = None
    late = None
    if not parts:
        reason['joint_rotation'] = 'no_part_sample'
    elif len(ready_parts) < 2 or len(set(pg)) != len(pg):
        reason['joint_rotation'] = 'single_part_sample' if len(parts) == 1 else 'part_samples_not_ordered'
    else:
        early = max(ready_parts, key=lambda p: p['gap'])
        late = min(ready_parts, key=lambda p: p['gap'])
        if early['q'] is None or late['q'] is None:
            reason['joint_rotation'] = 'part_orientation_unavailable'
        else:
            rotation = _wrap(_yaw(late['q']) - _yaw(early['q']))
            tilt = max(0.0, _qang(early['q'], late['q']) - abs(rotation))
            rotation_sigma = math.hypot(SIG_ROT, 0.25 * tilt)
    hinge = None
    hinge_sigma = None
    if not parts:
        reason['hinge_radius'] = 'no_part_sample'
    elif rotation is None:
        reason['hinge_radius'] = 'rotation_unavailable'
    else:
        p0 = early['raw'].get('tracked_point_world')
        p1 = late['raw'].get('tracked_point_world')
        f0 = early['raw'].get('tracked_feature_id')
        f1 = late['raw'].get('tracked_feature_id')
        if p0 is None or p1 is None or f0 is None or f1 is None:
            reason['hinge_radius'] = 'no_tracked_material_point'
        elif str(f0) != str(f1):
            reason['hinge_radius'] = 'tracked_feature_mismatch'
        elif abs(rotation) < MIN_ROT:
            reason['hinge_radius'] = 'rotation_below_resolution'
        else:
            chord = _d(p0, p1)
            if chord < MIN_CHORD:
                reason['hinge_radius'] = 'chord_below_resolution'
            else:
                theta = math.radians(abs(rotation))
                sig_theta = math.radians(rotation_sigma)
                if _chord_r is not None:
                    hinge, hinge_sigma = _chord_r(chord, theta, SIG_PT, sig_theta)
                else:
                    sine = math.sin(theta / 2.0)
                    cosn = math.cos(theta / 2.0)
                    hinge = chord / (2.0 * sine)
                    hinge_sigma = math.hypot(SIG_PT / (2.0 * sine), hinge * cosn / (2.0 * sine) * sig_theta)
                hinge = float(hinge)
                hinge_sigma = float(hinge_sigma)
    return {'engagement': engagement, 'not_decided_reason': not_decided, 'aperture_change_rad': {'left': change['left'], 'right': change['right']}, 'aperture_change_uncertainty_rad': {'left': change_sigma['left'], 'right': change_sigma['right']}, 'commanded_displacement_m': commanded, 'commanded_displacement_uncertainty_m': commanded_sigma, 'achieved_displacement_m': achieved, 'achieved_displacement_uncertainty_m': achieved_sigma, 'displacement_ratio': ratio, 'displacement_ratio_uncertainty': ratio_sigma, 'joint_rotation_deg': rotation, 'joint_rotation_uncertainty_deg': rotation_sigma, 'hinge_radius_m': hinge, 'hinge_radius_uncertainty_m': hinge_sigma, 'unavailable_reason': reason}


# Host-generated deterministic comparison; scientific settings in critic.json.
from types import SimpleNamespace as _HostCase
from critic_math import compare_expected as _host_compare
from validation import validate_output as _host_validate_output
_HOST_OUTPUT_SCHEMA = {'normal': {'additionalProperties': False, 'properties': {'achieved_displacement_m': {'minimum': 0, 'type': ['number', 'null']}, 'achieved_displacement_uncertainty_m': {'minimum': 0, 'type': ['number', 'null']}, 'aperture_change_rad': {'additionalProperties': False, 'properties': {'left': {'type': ['number', 'null']}, 'right': {'type': ['number', 'null']}}, 'required': ['left', 'right'], 'type': 'object'}, 'aperture_change_uncertainty_rad': {'additionalProperties': False, 'properties': {'left': {'minimum': 0, 'type': ['number', 'null']}, 'right': {'minimum': 0, 'type': ['number', 'null']}}, 'required': ['left', 'right'], 'type': 'object'}, 'commanded_displacement_m': {'minimum': 0, 'type': ['number', 'null']}, 'commanded_displacement_uncertainty_m': {'minimum': 0, 'type': ['number', 'null']}, 'displacement_ratio': {'minimum': 0, 'type': ['number', 'null']}, 'displacement_ratio_uncertainty': {'minimum': 0, 'type': ['number', 'null']}, 'engagement': {'enum': ['engaged_on_part', 'one_pad_only', 'empty_closed', 'slipping', 'insufficient_evidence']}, 'hinge_radius_m': {'minimum': 0, 'type': ['number', 'null']}, 'hinge_radius_uncertainty_m': {'minimum': 0, 'type': ['number', 'null']}, 'joint_rotation_deg': {'type': ['number', 'null']}, 'joint_rotation_uncertainty_deg': {'minimum': 0, 'type': ['number', 'null']}, 'not_decided_reason': {'enum': [None, 'no_motion_commanded', 'aperture_unavailable', 'no_closure_under_command', 'contradictory_evidence']}, 'unavailable_reason': {'additionalProperties': False, 'properties': {'achieved_displacement': {'enum': [None, 'no_tcp_sample', 'single_tcp_sample', 'tcp_samples_not_ordered']}, 'aperture_change_left': {'enum': [None, 'aperture_reading_missing', 'aperture_reading_out_of_range']}, 'aperture_change_right': {'enum': [None, 'aperture_reading_missing', 'aperture_reading_out_of_range']}, 'commanded_displacement': {'enum': [None, 'no_motion_command', 'command_gap_unknown', 'no_tcp_sample', 'tcp_sample_outside_window', 'tcp_sample_not_before_command']}, 'displacement_ratio': {'enum': [None, 'commanded_displacement_unavailable', 'achieved_displacement_unavailable', 'zero_commanded_displacement']}, 'hinge_radius': {'enum': [None, 'no_part_sample', 'rotation_unavailable', 'no_tracked_material_point', 'tracked_feature_mismatch', 'rotation_below_resolution', 'chord_below_resolution']}, 'joint_rotation': {'enum': [None, 'no_part_sample', 'single_part_sample', 'part_samples_not_ordered', 'part_orientation_unavailable']}}, 'required': ['aperture_change_left', 'aperture_change_right', 'commanded_displacement', 'achieved_displacement', 'displacement_ratio', 'joint_rotation', 'hinge_radius'], 'type': 'object'}}, 'required': ['engagement', 'not_decided_reason', 'aperture_change_rad', 'aperture_change_uncertainty_rad', 'commanded_displacement_m', 'commanded_displacement_uncertainty_m', 'achieved_displacement_m', 'achieved_displacement_uncertainty_m', 'displacement_ratio', 'displacement_ratio_uncertainty', 'joint_rotation_deg', 'joint_rotation_uncertainty_deg', 'hinge_radius_m', 'hinge_radius_uncertainty_m', 'unavailable_reason'], 'type': 'object'}, 'rejection': None}

def _host_measure(output, case, api):
    expected = expected_output(case, api)
    _host_validate_output(expected, _HOST_OUTPUT_SCHEMA)
    return _host_compare(output, expected, api.parameters['host_comparison'])

def evaluate(output, case, api):
    return _host_measure(output, case, api)

def check_effect(event, api):
    if not event.checkpoint.reached:
        return {'status':'unknown','measurements':{},'reason':'output checkpoint unavailable'}
    if len(event.subjects) != 1:
        raise ValueError('expected-output recipe requires one subject')
    subject = event.subjects[0]
    case = _HostCase(inputs=subject.inputs, context=event.public_context)
    measured = _host_measure(subject.output, case, api)
    return {'status':'pass' if measured['score'] >= api.parameters['host_comparison']['effect_min_quality'] else 'fail',
            'measurements':measured['measurements'],'reason':'all independent expected output fields'}
