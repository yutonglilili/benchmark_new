import math

P = {'open_limit': 0.0435, 'closed_tol': 0.0015, 'open_deadband': 0.0015, 'lo': -1e-06, 'hi': 0.05, 'ap_sigma': 0.0001, 'tcp_sigma': 0.002, 'cmd_sigma': 0.002, 'handle_sigma': 0.005, 'yaw_sigma': 1.5, 'tilt_weight': 0.25, 'hinge_min_rot': 5.0, 'hinge_min_chord': 0.001}


def _num(v):
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    f = float(v)
    return f if math.isfinite(f) else None


def _vec(v, n):
    if not isinstance(v, (list, tuple)) or len(v) != n:
        return None
    out = []
    for e in v:
        f = _num(e)
        if f is None:
            return None
        out.append(f)
    return out


def _gap(v):
    if isinstance(v, bool) or not isinstance(v, int) or v < 0:
        return None
    return int(v)


def _pad(a):
    if a <= P['closed_tol']:
        return 'CLOSED'
    if a >= P['open_limit'] - P['open_deadband']:
        return 'OPEN'
    return 'LOADED'


def _yaw(q):
    n = math.sqrt(sum(e * e for e in q))
    if n <= 0.0:
        return None
    w, x, y, z = [e / n for e in q]
    return math.atan2(2.0 * (w * z + x * y), 1.0 - 2.0 * (y * y + z * z))


def _wrap(deg):
    out = math.fmod(deg, 360.0)
    if out > 180.0:
        out -= 360.0
    if out <= -180.0:
        out += 360.0
    return out


def _angle(qa, qb):
    na = math.sqrt(sum(e * e for e in qa))
    nb = math.sqrt(sum(e * e for e in qb))
    if na <= 0.0 or nb <= 0.0:
        return None
    d = abs(sum(a * b for a, b in zip(qa, qb)) / (na * nb))
    return math.degrees(2.0 * math.acos(min(1.0, max(-1.0, d))))


def _dist(pa, pb):
    return math.sqrt(sum((a - b) ** 2 for a, b in zip(pa, pb)))


def classify_case(case, api):
    return {'evaluation_status': 'quality', 'reason': 'one public telemetry window; every grade and every named unavailability is independently recomputed from the apertures, the recorded command, the measured poses and any ordered part estimates'}


def expected_output(case, api):
    x = case.inputs
    S = _vec(x.get('aperture_start_rad'), 2)
    E = _vec(x.get('aperture_end_rad'), 2)
    gap = _gap(x.get('aperture_start_gap'))
    cmd = x.get('motion_command') if isinstance(x.get('motion_command'), dict) else None
    ref = x.get('tcp_reference') if isinstance(x.get('tcp_reference'), dict) else None
    tend = x.get('tcp_end') if isinstance(x.get('tcp_end'), dict) else None
    ps = x.get('part_start') if isinstance(x.get('part_start'), dict) else None
    pe = x.get('part_end') if isinstance(x.get('part_end'), dict) else None
    cpos = _vec(cmd.get('target_position_world'), 3) if cmd else None
    cg = _gap(cmd.get('gap_public_calls')) if cmd else None
    rpos = _vec(ref.get('position_world'), 3) if ref else None
    rg = _gap(ref.get('gap_public_calls')) if ref else None
    epos = _vec(tend.get('position_world'), 3) if tend else None
    eg = _gap(tend.get('gap_public_calls')) if tend else None
    if S is None or E is None:
        eng, nrd = 'insufficient_evidence', 'aperture_unavailable'
    elif any(v < P['lo'] or v > P['hi'] for v in list(S) + list(E)):
        eng, nrd = 'insufficient_evidence', 'contradictory_evidence'
    elif gap is None:
        eng, nrd = 'insufficient_evidence', 'window_order_unavailable'
    elif gap == 0:
        eng, nrd = 'insufficient_evidence', 'contradictory_evidence'
    elif cpos is None:
        eng, nrd = 'insufficient_evidence', 'no_motion_commanded'
    elif cg is None:
        eng, nrd = 'insufficient_evidence', 'window_order_unavailable'
    elif cg > gap:
        eng, nrd = 'insufficient_evidence', 'no_motion_commanded'
    else:
        st = [_pad(v) for v in S]
        en = [_pad(v) for v in E]
        held = any(s == 'LOADED' for s in st)
        if all(e == 'OPEN' for e in en):
            if held:
                eng, nrd = 'slipping', None
            else:
                eng, nrd = 'insufficient_evidence', 'no_closure_commanded'
        elif any(a == 'LOADED' and b != 'LOADED' for a, b in zip(st, en)):
            eng, nrd = 'slipping', None
        elif all(e == 'CLOSED' for e in en):
            eng, nrd = 'empty_closed', None
        elif all(e == 'LOADED' for e in en):
            eng, nrd = 'engaged_on_part', None
        elif sum(1 for e in en if e == 'LOADED') == 1:
            eng, nrd = 'one_pad_only', None
        else:
            eng, nrd = 'insufficient_evidence', 'contradictory_evidence'
    if S is None or E is None:
        left = right = None
        ap_r = 'aperture_unavailable'
    elif any(v < P['lo'] or v > P['hi'] for v in list(S) + list(E)):
        left = right = None
        ap_r = 'aperture_out_of_range'
    else:
        left, right = E[0] - S[0], E[1] - S[1]
        ap_r = None
    s_ap = None if left is None else math.sqrt(2.0) * P['ap_sigma']
    if cpos is None:
        cm, cm_r = None, 'no_motion_command'
    elif rpos is None:
        cm, cm_r = None, 'no_measured_tcp_pose'
    elif cg is None or rg is None or gap is None:
        cm, cm_r = None, 'pose_order_unavailable'
    elif rg < cg:
        cm, cm_r = None, 'tcp_pose_after_command'
    elif cg > gap or rg > gap:
        cm, cm_r = None, 'sample_outside_window'
    else:
        cm, cm_r = _dist(rpos, cpos), None
    s_cm = None if cm is None else math.sqrt(P['tcp_sigma'] ** 2 + P['cmd_sigma'] ** 2)
    if rpos is None:
        am, am_r = None, 'no_measured_tcp_pose'
    elif epos is None:
        am, am_r = None, 'no_end_tcp_pose'
    elif rg is None or eg is None or cg is None:
        am, am_r = None, 'pose_order_unavailable'
    elif eg >= rg:
        am, am_r = None, 'tcp_samples_not_ordered'
    elif not (eg <= cg <= rg):
        am, am_r = None, 'command_outside_tcp_interval'
    else:
        am, am_r = _dist(epos, rpos), None
    s_am = None if am is None else math.sqrt(2.0) * P['tcp_sigma']
    if cm is None:
        ra, ra_r, s_ra = None, 'commanded_displacement_unavailable', None
    elif am is None:
        ra, ra_r, s_ra = None, 'achieved_displacement_unavailable', None
    elif cm <= 0.0:
        ra, ra_r, s_ra = None, 'zero_commanded_displacement', None
    else:
        ra, ra_r = am / cm, None
        s_ra = math.sqrt((s_am / cm) ** 2 + (am * s_cm / (cm * cm)) ** 2)
    psc = _vec(ps.get('quaternion_wxyz'), 4) if ps else None
    pec = _vec(pe.get('quaternion_wxyz'), 4) if pe else None
    psg = _gap(ps.get('gap_public_calls')) if ps else None
    peg = _gap(pe.get('gap_public_calls')) if pe else None
    if ps is None and pe is None:
        rot, rot_r = None, 'part_not_observable'
    elif ps is None or pe is None:
        rot, rot_r = None, 'single_part_observation'
    elif psc is None or pec is None:
        rot, rot_r = None, 'part_orientation_unavailable'
    elif psg is None or peg is None or not psg > peg:
        rot, rot_r = None, 'part_observations_not_ordered'
    else:
        ya, yb = _yaw(psc), _yaw(pec)
        if ya is None or yb is None:
            rot, rot_r = None, 'part_orientation_unavailable'
        else:
            rot, rot_r = _wrap(math.degrees(yb - ya)), None
    s_rot = None
    if rot is not None:
        tilt = _angle(pec, psc)
        if tilt is None:
            rot, rot_r = None, 'part_orientation_unavailable'
        else:
            s_rot = math.sqrt((math.sqrt(2.0) * P['yaw_sigma']) ** 2 + (P['tilt_weight'] * max(0.0, tilt - abs(rot))) ** 2)
    psh = _vec(ps.get('handle_point_world'), 3) if ps else None
    peh = _vec(pe.get('handle_point_world'), 3) if pe else None
    hr, hr_r, s_hr = None, None, None
    if rot is None:
        hr_r = rot_r
    elif psh is None or peh is None:
        hr_r = 'no_tracked_material_point'
    elif abs(rot) < P['hinge_min_rot']:
        hr_r = 'rotation_below_resolution'
    else:
        chord = _dist(peh, psh)
        if chord < P['hinge_min_chord']:
            hr_r = 'tracked_point_inconsistent'
        else:
            th = math.radians(abs(rot))
            hr = chord / (2.0 * math.sin(th / 2.0))
            s_c = math.sqrt(2.0) * P['handle_sigma']
            s_t = math.radians(s_rot)
            d_c = 1.0 / (2.0 * math.sin(th / 2.0))
            d_t = -chord * math.cos(th / 2.0) / (4.0 * math.sin(th / 2.0) ** 2)
            s_hr = math.sqrt((d_c * s_c) ** 2 + (d_t * s_t) ** 2)
    return {'engagement': eng, 'not_decided_reason': nrd, 'aperture_change_rad': {'left': left, 'right': right}, 'aperture_change_uncertainty_rad': {'left': s_ap, 'right': s_ap}, 'commanded_displacement_m': cm, 'commanded_displacement_uncertainty_m': s_cm, 'achieved_displacement_m': am, 'achieved_displacement_uncertainty_m': s_am, 'displacement_ratio': ra, 'displacement_ratio_uncertainty': s_ra, 'joint_rotation_deg': rot, 'joint_rotation_uncertainty_deg': s_rot, 'hinge_radius_m': hr, 'hinge_radius_uncertainty_m': s_hr, 'unavailable_reason': {'aperture_change_rad': ap_r, 'commanded_displacement_m': cm_r, 'achieved_displacement_m': am_r, 'displacement_ratio': ra_r, 'joint_rotation_deg': rot_r, 'hinge_radius_m': hr_r}}


# Host-generated deterministic comparison; scientific settings in critic.json.
from types import SimpleNamespace as _HostCase
from critic_math import compare_expected as _host_compare
from validation import validate_output as _host_validate_output
_HOST_OUTPUT_SCHEMA = {'normal': {'type': 'object', 'additionalProperties': False, 'required': ['engagement', 'not_decided_reason', 'aperture_change_rad', 'aperture_change_uncertainty_rad', 'commanded_displacement_m', 'commanded_displacement_uncertainty_m', 'achieved_displacement_m', 'achieved_displacement_uncertainty_m', 'displacement_ratio', 'displacement_ratio_uncertainty', 'joint_rotation_deg', 'joint_rotation_uncertainty_deg', 'hinge_radius_m', 'hinge_radius_uncertainty_m', 'unavailable_reason'], 'properties': {'engagement': {'enum': ['engaged_on_part', 'one_pad_only', 'empty_closed', 'slipping', 'insufficient_evidence']}, 'not_decided_reason': {'enum': [None, 'no_motion_commanded', 'aperture_unavailable', 'no_closure_commanded', 'contradictory_evidence', 'window_order_unavailable']}, 'aperture_change_rad': {'type': 'object', 'additionalProperties': False, 'required': ['left', 'right'], 'properties': {'left': {'type': ['number', 'null']}, 'right': {'type': ['number', 'null']}}}, 'aperture_change_uncertainty_rad': {'type': 'object', 'additionalProperties': False, 'required': ['left', 'right'], 'properties': {'left': {'type': ['number', 'null'], 'minimum': 0}, 'right': {'type': ['number', 'null'], 'minimum': 0}}}, 'commanded_displacement_m': {'type': ['number', 'null'], 'minimum': 0}, 'commanded_displacement_uncertainty_m': {'type': ['number', 'null'], 'minimum': 0}, 'achieved_displacement_m': {'type': ['number', 'null'], 'minimum': 0}, 'achieved_displacement_uncertainty_m': {'type': ['number', 'null'], 'minimum': 0}, 'displacement_ratio': {'type': ['number', 'null'], 'minimum': 0}, 'displacement_ratio_uncertainty': {'type': ['number', 'null'], 'minimum': 0}, 'joint_rotation_deg': {'type': ['number', 'null']}, 'joint_rotation_uncertainty_deg': {'type': ['number', 'null'], 'minimum': 0}, 'hinge_radius_m': {'type': ['number', 'null'], 'minimum': 0}, 'hinge_radius_uncertainty_m': {'type': ['number', 'null'], 'minimum': 0}, 'unavailable_reason': {'type': 'object', 'additionalProperties': False, 'required': ['aperture_change_rad', 'commanded_displacement_m', 'achieved_displacement_m', 'displacement_ratio', 'joint_rotation_deg', 'hinge_radius_m'], 'properties': {'aperture_change_rad': {'enum': [None, 'aperture_unavailable', 'aperture_out_of_range']}, 'commanded_displacement_m': {'enum': [None, 'no_motion_command', 'no_measured_tcp_pose', 'pose_order_unavailable', 'tcp_pose_after_command', 'sample_outside_window']}, 'achieved_displacement_m': {'enum': [None, 'no_measured_tcp_pose', 'no_end_tcp_pose', 'pose_order_unavailable', 'tcp_samples_not_ordered', 'command_outside_tcp_interval']}, 'displacement_ratio': {'enum': [None, 'commanded_displacement_unavailable', 'achieved_displacement_unavailable', 'zero_commanded_displacement']}, 'joint_rotation_deg': {'enum': [None, 'part_not_observable', 'single_part_observation', 'part_observations_not_ordered', 'part_orientation_unavailable']}, 'hinge_radius_m': {'enum': [None, 'part_not_observable', 'single_part_observation', 'part_observations_not_ordered', 'part_orientation_unavailable', 'no_tracked_material_point', 'rotation_below_resolution', 'tracked_point_inconsistent']}}}}}, 'rejection': None}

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
