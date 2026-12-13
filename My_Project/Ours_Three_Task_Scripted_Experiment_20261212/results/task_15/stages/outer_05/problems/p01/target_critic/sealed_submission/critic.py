import math
import numpy as np


def _p(v):
    if v is None:
        return None
    try:
        a = np.asarray(v, dtype=float).reshape(-1)
    except Exception:
        return None
    return a[:3] if a.size >= 3 and bool(np.all(np.isfinite(a[:3]))) else None


def _q(v):
    if v is None:
        return None
    try:
        a = np.asarray(v, dtype=float).reshape(-1)
    except Exception:
        return None
    if a.size < 4 or not bool(np.all(np.isfinite(a[:4]))):
        return None
    n = float(np.linalg.norm(a[:4]))
    return a[:4] / n if n > 1e-9 else None


def _ang(q1, q2):
    w1, x1, y1, z1 = q1
    w2, x2, y2, z2 = q2
    rw = w1 * w2 + x1 * x2 + y1 * y2 + z1 * z2
    rx = w1 * x2 - x1 * w2 - y1 * z2 + z1 * y2
    ry = w1 * y2 + x1 * z2 - y1 * w2 - z1 * x2
    rz = w1 * z2 - x1 * y2 + y1 * x2 - z1 * w2
    return 2.0 * math.atan2(math.sqrt(rx * rx + ry * ry + rz * rz), abs(rw))


def classify_case(case, api):
    return {'evaluation_status': 'quality', 'reason': 'public pair, 20-D joint state, TCP and cloud allow an independent recomputation of every published quantity'}


def expected_output(case, api):
    i = case.inputs
    joints = None
    if i.get('joints_20d') is not None:
        a = np.asarray(i['joints_20d'], dtype=float).reshape(-1)
        if a.size >= 20:
            joints = a[:20]
    idx = int(i['joint4_index'])
    bnd = [float(v) for v in i['joint4_bounds_m']]
    tj = float(i['joint4_margin_tolerance_m'])
    lift = float(i['postgrasp_lift_m'])
    slab = float(i['grasp_plane_slab_m'])
    tt = float(i['transverse_tolerance_m'])
    to = float(i['orientation_tolerance_rad'])
    tcp = _p(i.get('current_tcp_position_m'))
    pts = None
    if i.get('object_points') is not None:
        c = np.asarray(i['object_points'], dtype=float)
        if c.ndim == 2 and c.shape[1] >= 3:
            c = c[:, :3]
            c = c[np.all(np.isfinite(c), axis=1)]
            if c.shape[0] >= 1:
                pts = c
    span = None if i.get('finger_span_max_m') is None else float(i['finger_span_max_m'])
    steps = i.get('step_budget_steps')
    j4 = None
    jr = None
    fin = joints is not None and bool(np.isfinite(joints[idx]))
    if joints is None:
        jr = 'joint_state_unavailable'
    elif not fin:
        jr = 'joint4_not_finite'
    else:
        j4 = float(joints[idx])
    travel = None if j4 is None else float(bnd[1] - j4)
    atop = None if travel is None else bool(travel <= tj)
    out = {'n_candidates': int(len(i['candidates'])), 'joint4_position_m': j4,
           'joint4_travel_remaining_m': travel, 'joint4_at_upper_bound': atop,
           'step_budget_steps': steps,
           'unavailable_reason': {'joint4_position_m': jr, 'joint4_travel_remaining_m': jr, 'joint4_at_upper_bound': jr, 'step_budget_steps': None if steps is not None else 'caller_step_budget_unavailable'},
           'candidates': []}
    for cd in i['candidates']:
        pr = _p(cd.get('pregrasp_position_m'))
        gr = _p(cd.get('grasp_position_m'))
        qp = _q(cd.get('pregrasp_quaternion_xyzw'))
        qg = _q(cd.get('grasp_quaternion_xyzw'))
        rs = {}
        if pr is None:
            trans = None
            rs['approach_transverse_m'] = 'pregrasp_position_unavailable'
        elif gr is None:
            trans = None
            rs['approach_transverse_m'] = 'grasp_position_unavailable'
        else:
            trans = float(math.hypot(gr[0] - pr[0], gr[1] - pr[1]))
            rs['approach_transverse_m'] = None
        if qp is None:
            rot = None
            rs['approach_orientation_change_rad'] = 'pregrasp_quaternion_unavailable'
        elif qg is None:
            rot = None
            rs['approach_orientation_change_rad'] = 'grasp_quaternion_unavailable'
        else:
            rot = float(_ang(qp, qg))
            rs['approach_orientation_change_rad'] = None
        if trans is None or rot is None:
            arm = None
            rs['arm_motion_required'] = 'approach_geometry_unavailable'
        else:
            arm = bool(trans > tt or rot > to)
            rs['arm_motion_required'] = None
        if gr is None:
            rise = None
            rs['required_joint4_rise_m'] = 'grasp_position_unavailable'
        elif tcp is None:
            rise = None
            rs['required_joint4_rise_m'] = 'current_tcp_unavailable'
        else:
            rise = float(gr[2] + lift - tcp[2])
            rs['required_joint4_rise_m'] = None
        if gr is None:
            sh = None
            rs['joint4_shortfall_m'] = 'grasp_position_unavailable'
        elif tcp is None:
            sh = None
            rs['joint4_shortfall_m'] = 'current_tcp_unavailable'
        elif not fin:
            sh = None
            rs['joint4_shortfall_m'] = jr
        else:
            sh = float(max(0.0, rise - travel))
            rs['joint4_shortfall_m'] = None
        rs['joint_limit_clamp'] = 'no_public_joint_target'
        w = None
        sg = None
        short = None
        st = 'unknown'
        n = 0
        rw = rs_w = rs_s = rs_st = None
        if pts is None:
            rw = rs_w = rs_s = rs_st = 'object_cloud_missing'
        elif gr is None:
            rw = rs_w = rs_s = rs_st = 'grasp_position_unavailable'
        elif qg is None:
            rw = rs_w = rs_s = rs_st = 'closing_axis_unavailable'
        else:
            qw, qx, qy, qz = qg
            ax = np.array([1 - 2 * (qy * qy + qz * qz), 2 * (qx * qy + qw * qz), 2 * (qx * qz - qw * qy)])
            bx = np.array([2 * (qx * qy - qw * qz), 1 - 2 * (qx * qx + qz * qz), 2 * (qy * qz + qw * qx)])
            sub = pts[np.abs((pts - gr) @ ax) <= slab]
            n = int(sub.shape[0])
            if n < 2:
                rw = rs_w = rs_s = rs_st = 'object_cloud_too_sparse_at_grasp_plane'
            else:
                proj = sub @ bx
                w = float(proj.max() - proj.min())
                mu = float(proj.mean())
                s = float(math.sqrt(float(np.sum((proj - mu) ** 2)) / (n - 1)))
                sg = float(2.0 * s / math.sqrt(n))
                if span is None:
                    rs_st = 'finger_span_setting_unavailable'
                else:
                    short = float(w - span)
                    st = 'exceeded' if short > 0.0 else 'ok'
        if sh is not None and sh - tj > 0.0:
            status = 'unrealizable'
            lim = 'joint4_travel_exceeded'
        elif st == 'exceeded':
            status = 'unrealizable'
            lim = 'closing_span_exceeded'
        elif sh is None:
            status = 'unknown'
            if gr is None:
                lim = 'grasp_position_unavailable'
            elif tcp is None:
                lim = 'current_tcp_unavailable'
            else:
                lim = 'joint4_state_unavailable'
        else:
            status = 'realizable'
            lim = 'none'
        rs['closing_width_m'] = rw
        rs['closing_width_sigma_m'] = rs_w
        rs['closing_span_shortfall_m'] = rs_s
        rs['closing_status'] = rs_st
        rs['needs_plan_beyond_step_budget'] = 'no_public_step_travel_model'
        out['candidates'].append({'candidate_index': int(cd.get('candidate_index', 0)),
                                  'approach_status': status, 'binding_limitation': lim,
                                  'approach_transverse_m': trans, 'approach_orientation_change_rad': rot,
                                  'arm_motion_required': arm, 'required_joint4_rise_m': rise,
                                  'joint4_shortfall_m': sh, 'joint_limit_clamp': None,
                                  'closing_width_m': w, 'closing_width_sigma_m': sg,
                                  'closing_span_shortfall_m': short, 'closing_status': st,
                                  'closing_points_used': n, 'needs_plan_beyond_step_budget': None,
                                  'unavailable_reason': rs})
    return out


# Host-generated deterministic comparison; scientific settings in critic.json.
from types import SimpleNamespace as _HostCase
from critic_math import compare_expected as _host_compare
from validation import validate_output as _host_validate_output
_HOST_OUTPUT_SCHEMA = {'normal': {'type': 'object', 'additionalProperties': False, 'required': ['n_candidates', 'joint4_position_m', 'joint4_travel_remaining_m', 'joint4_at_upper_bound', 'step_budget_steps', 'unavailable_reason', 'candidates'], 'properties': {'n_candidates': {'type': 'integer', 'minimum': 0}, 'joint4_position_m': {'type': ['number', 'null']}, 'joint4_travel_remaining_m': {'type': ['number', 'null']}, 'joint4_at_upper_bound': {'type': ['boolean', 'null']}, 'step_budget_steps': {'type': ['integer', 'null']}, 'unavailable_reason': {'type': 'object', 'additionalProperties': {'enum': ['joint_state_unavailable', 'joint4_not_finite', 'caller_step_budget_unavailable', None]}}, 'candidates': {'type': 'array', 'items': {'type': 'object', 'additionalProperties': False, 'required': ['candidate_index', 'approach_status', 'binding_limitation', 'approach_transverse_m', 'approach_orientation_change_rad', 'arm_motion_required', 'required_joint4_rise_m', 'joint4_shortfall_m', 'joint_limit_clamp', 'closing_width_m', 'closing_width_sigma_m', 'closing_span_shortfall_m', 'closing_status', 'closing_points_used', 'needs_plan_beyond_step_budget', 'unavailable_reason'], 'properties': {'candidate_index': {'type': 'integer', 'minimum': 0}, 'approach_status': {'enum': ['realizable', 'unrealizable', 'unknown']}, 'binding_limitation': {'enum': ['none', 'joint4_travel_exceeded', 'closing_span_exceeded', 'joint4_state_unavailable', 'current_tcp_unavailable', 'grasp_position_unavailable']}, 'approach_transverse_m': {'type': ['number', 'null']}, 'approach_orientation_change_rad': {'type': ['number', 'null']}, 'arm_motion_required': {'type': ['boolean', 'null']}, 'required_joint4_rise_m': {'type': ['number', 'null']}, 'joint4_shortfall_m': {'type': ['number', 'null']}, 'joint_limit_clamp': {'type': ['boolean', 'null']}, 'closing_width_m': {'type': ['number', 'null']}, 'closing_width_sigma_m': {'type': ['number', 'null']}, 'closing_span_shortfall_m': {'type': ['number', 'null']}, 'closing_status': {'enum': ['ok', 'exceeded', 'unknown']}, 'closing_points_used': {'type': 'integer', 'minimum': 0}, 'needs_plan_beyond_step_budget': {'type': ['boolean', 'null']}, 'unavailable_reason': {'type': 'object', 'additionalProperties': {'enum': ['object_cloud_missing', 'grasp_position_unavailable', 'closing_axis_unavailable', 'object_cloud_too_sparse_at_grasp_plane', 'too_few_points_for_sigma', 'finger_span_setting_unavailable', 'pregrasp_position_unavailable', 'pregrasp_quaternion_unavailable', 'grasp_quaternion_unavailable', 'approach_geometry_unavailable', 'current_tcp_unavailable', 'joint_state_unavailable', 'joint4_not_finite', 'no_public_joint_target', 'no_public_step_travel_model', None]}}}}}}}, 'rejection': None}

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
