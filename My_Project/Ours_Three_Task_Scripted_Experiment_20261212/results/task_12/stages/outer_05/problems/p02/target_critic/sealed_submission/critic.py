import math


def classify_case(case, api):
    return {'evaluation_status': 'quality', 'reason': 'public commanded and measured TCP poses'}


def _num(value):
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if math.isfinite(out) else None


def _vec(value, size):
    if value is None:
        return None
    try:
        items = list(value)
    except TypeError:
        return None
    if len(items) != size:
        return None
    out = [_num(v) for v in items]
    return None if any(v is None for v in out) else out


def _unit(q):
    if q is None:
        return None
    n = math.sqrt(sum(v * v for v in q))
    if not math.isfinite(n) or n <= 1e-12:
        return None
    return [v / n for v in q]


def _qmul(a, b):
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return [aw * bx + ax * bw + ay * bz - az * by,
            aw * by - ax * bz + ay * bw + az * bx,
            aw * bz + ax * by - ay * bx + az * bw,
            aw * bw - ax * bx - ay * by - az * bz]


def _qconj(q):
    return [-q[0], -q[1], -q[2], q[3]]


def _positive(q):
    return [-v for v in q] if q[3] < 0 else list(q)


def _qangle(q):
    w = max(-1.0, min(1.0, q[3]))
    v = math.sqrt(max(0.0, q[0] ** 2 + q[1] ** 2 + q[2] ** 2))
    return 2.0 * math.atan2(v, w)


def _norm(v):
    return math.sqrt(sum(x * x for x in v))


def _mean(vectors):
    return [sum(v[k] for v in vectors) / len(vectors) for k in range(3)]


def expected_output(case, api):
    inputs = case.inputs
    legs = list(inputs.get('legs') or [])
    tol_p = _num(inputs.get('position_tolerance_m'))
    tol_r = _num(inputs.get('orientation_tolerance_rad'))
    tol_p = 0.015 if tol_p is None else tol_p
    tol_r = 0.08726646259971647 if tol_r is None else tol_r
    pos_legs = []
    ori_legs = []
    measured = 0
    has_r = False
    for idx, leg in enumerate(legs):
        leg = leg if isinstance(leg, dict) else {}
        c = _vec(leg.get('commanded_position_m'), 3)
        q = _unit(_vec(leg.get('commanded_quaternion_xyzw'), 4))
        p = _vec(leg.get('measured_after_position_m'), 3)
        r = _unit(_vec(leg.get('measured_after_quaternion_xyzw'), 4))
        if p is not None:
            measured += 1
        if r is not None:
            has_r = True
        if c is not None and p is not None:
            pos_legs.append((idx, [p[k] - c[k] for k in range(3)]))
        if q is not None and r is not None:
            d = _positive(_unit(_qmul(r, _qconj(q))))
            ori_legs.append((idx, _qangle(d), d))
    last = legs[-1] if legs and isinstance(legs[-1], dict) else {}
    pos_reason = None
    if not legs:
        pos_reason = 'no_legs'
    elif measured == 0:
        pos_reason = 'no_measured_leg'
    elif not pos_legs:
        pos_reason = 'nonfinite_commanded_goal'
    last_e = pos_legs[-1][1] if pos_legs else None
    last_pos = _norm(last_e) if last_e is not None else None
    mean_e = _mean([e for _, e in pos_legs]) if pos_legs else None
    pred_pos = None
    pred_pos_reason = pos_reason
    if mean_e is not None:
        if len(pos_legs) >= 2:
            pred_pos = math.sqrt(sum(_norm([e[k] - mean_e[k] for k in range(3)]) ** 2 for _, e in pos_legs) / len(pos_legs))
        else:
            pred_pos_reason = 'insufficient_legs'
    base = None
    if mean_e is not None:
        base = [-mean_e[0], -mean_e[1], 0.0] if math.hypot(mean_e[0], mean_e[1]) >= 0.015 else [0.0, 0.0, 0.0]
    corr_pos = None
    corr_pos_reason = pos_reason
    if mean_e is not None:
        c_ref = _vec(last.get('commanded_position_m'), 3)
        if c_ref is None:
            corr_pos_reason = 'nonfinite_commanded_goal'
        else:
            corr_pos = [c_ref[k] - mean_e[k] for k in range(3)]
    ori_reason = None
    if not legs:
        ori_reason = 'no_legs'
    elif not has_r:
        ori_reason = 'quaternion_missing'
    elif not ori_legs:
        ori_reason = 'nonfinite_commanded_goal'
    last_theta = ori_legs[-1][1] if ori_legs else None
    mean_d = None
    mean_reason = ori_reason
    if ori_legs:
        total = [0.0, 0.0, 0.0, 0.0]
        for _, _, d in ori_legs:
            for k in range(4):
                total[k] += d[k]
        size = math.sqrt(sum(v * v for v in total))
        if size <= 1e-9:
            mean_reason = 'mean_rotation_undefined'
        else:
            mean_d = [v / size for v in total]
    mean_angle = _qangle(mean_d) if mean_d is not None else None
    axis = None
    axis_reason = mean_reason
    if mean_d is not None:
        nv = _norm(mean_d[:3])
        if mean_angle <= 1e-12 or nv <= 1e-12:
            axis_reason = 'axis_undefined_zero_rotation'
        else:
            axis = [mean_d[0] / nv, mean_d[1] / nv, mean_d[2] / nv]
    pred_ori = None
    pred_ori_reason = mean_reason
    if mean_d is not None:
        if len(ori_legs) >= 2:
            pred_ori = math.sqrt(sum((t - mean_angle) ** 2 for _, t, _ in ori_legs) / len(ori_legs))
        else:
            pred_ori_reason = 'insufficient_orientation'
    corr_q = None
    corr_q_reason = mean_reason
    if mean_d is not None:
        q_ref = _unit(_vec(last.get('commanded_quaternion_xyzw'), 4))
        if q_ref is None:
            corr_q_reason = 'nonfinite_commanded_goal'
        else:
            corr_q = _positive(_unit(_qmul(_qconj(mean_d), q_ref)))
    classification, reason = 'unknown', 'no_legs'
    if legs:
        ik_value = last.get('ik_target_available')
        if ik_value is not None and not bool(ik_value):
            classification, reason = 'pose_infeasible', 'ik_solver_no_target'
        elif last_pos is None:
            classification = 'unknown'
            reason = 'no_measured_leg' if measured == 0 else 'nonfinite_commanded_goal'
        elif last_pos <= tol_p:
            if not ori_legs:
                classification, reason = 'unknown', 'orientation_unmeasured'
            elif last_theta <= tol_r:
                classification, reason = 'reached', 'within_tolerance'
            else:
                classification, reason = 'tracking_shortfall', 'orientation_dominant'
        elif len(pos_legs) == 1:
            classification, reason = 'unknown', 'insufficient_legs'
        else:
            e_prev, e_last = pos_legs[-2][1], pos_legs[-1][1]
            n_prev, n_last = _norm(e_prev), _norm(e_last)
            cos = 1.0
            if n_prev > 1e-9 and n_last > 1e-9:
                cos = max(-1.0, min(1.0, sum(e_prev[k] * e_last[k] for k in range(3)) / (n_prev * n_last)))
            pads = last.get('gripper_command') == 'closed'
            if pads:
                for idx, _ in pos_legs[-2:]:
                    leg = legs[idx] if isinstance(legs[idx], dict) else {}
                    angles = _vec(leg.get('finger_joint_angles_rad'), 2)
                    if angles is None or not all(0.0005 < a < 0.0435 for a in angles):
                        pads = False
                        break
            if pads and n_last > tol_p and n_prev > tol_p and cos >= 0.5:
                classification, reason = 'contact_blocked', 'pad_contact_inside_stroke'
            elif n_last > tol_p and n_prev > tol_p and cos >= 0.5:
                classification, reason = 'tracking_shortfall', 'repeated_directional_shortfall'
            else:
                classification, reason = 'tracking_shortfall', 'inconsistent_shortfall'
    if classification == 'reached':
        action = 'close_gripper'
    elif classification == 'pose_infeasible':
        action = 'replan_ik'
    elif classification == 'contact_blocked':
        action = 'stop_and_verify'
    elif classification == 'tracking_shortfall':
        action = 'move_base' if (base is not None and math.hypot(base[0], base[1]) >= 0.015) else 'retry_corrected_goal'
    else:
        action = 'collect_more_legs'
    return {'classification': classification,
            'classification_reason': reason,
            'legs_commanded': len(legs),
            'legs_measured': measured,
            'last_position_residual_xyz_m': last_e,
            'last_position_residual_m': last_pos,
            'last_orientation_residual_rad': last_theta,
            'mean_position_residual_xyz_m': mean_e,
            'mean_orientation_error_rad': mean_angle,
            'mean_orientation_axis_unit': axis,
            'corrected_goal_position_m': corr_pos,
            'corrected_goal_quaternion_xyzw': corr_q,
            'predicted_position_residual_m': pred_pos,
            'predicted_orientation_residual_rad': pred_ori,
            'suggested_base_translation_m': base,
            'recommended_action': action,
            'unavailable_reason': {'last_position_residual_xyz_m': pos_reason,
                                   'last_position_residual_m': pos_reason,
                                   'last_orientation_residual_rad': ori_reason,
                                   'mean_position_residual_xyz_m': pos_reason,
                                   'mean_orientation_error_rad': mean_reason,
                                   'mean_orientation_axis_unit': axis_reason,
                                   'corrected_goal_position_m': corr_pos_reason,
                                   'corrected_goal_quaternion_xyzw': corr_q_reason,
                                   'predicted_position_residual_m': pred_pos_reason,
                                   'predicted_orientation_residual_rad': pred_ori_reason,
                                   'suggested_base_translation_m': pos_reason}}


# Host-generated deterministic comparison; scientific settings in critic.json.
from types import SimpleNamespace as _HostCase
from critic_math import compare_expected as _host_compare
from validation import validate_output as _host_validate_output
_HOST_OUTPUT_SCHEMA = {'normal': {'type': 'object', 'required': ['classification', 'classification_reason', 'legs_commanded', 'legs_measured', 'last_position_residual_xyz_m', 'last_position_residual_m', 'last_orientation_residual_rad', 'mean_position_residual_xyz_m', 'mean_orientation_error_rad', 'mean_orientation_axis_unit', 'corrected_goal_position_m', 'corrected_goal_quaternion_xyzw', 'predicted_position_residual_m', 'predicted_orientation_residual_rad', 'suggested_base_translation_m', 'recommended_action', 'unavailable_reason'], 'additionalProperties': False, 'properties': {'classification': {'enum': ['reached', 'tracking_shortfall', 'contact_blocked', 'pose_infeasible', 'unknown']}, 'classification_reason': {'enum': ['no_legs', 'no_measured_leg', 'nonfinite_commanded_goal', 'ik_solver_no_target', 'within_tolerance', 'orientation_unmeasured', 'orientation_dominant', 'pad_contact_inside_stroke', 'repeated_directional_shortfall', 'inconsistent_shortfall', 'insufficient_legs']}, 'legs_commanded': {'type': 'integer', 'minimum': 0}, 'legs_measured': {'type': 'integer', 'minimum': 0}, 'last_position_residual_xyz_m': {'type': ['array', 'null'], 'items': {'type': 'number'}, 'minItems': 3, 'maxItems': 3, 'description': 'signed world residual, m'}, 'last_position_residual_m': {'type': ['number', 'null']}, 'last_orientation_residual_rad': {'type': ['number', 'null'], 'description': 'rad'}, 'mean_position_residual_xyz_m': {'type': ['array', 'null'], 'items': {'type': 'number'}, 'minItems': 3, 'maxItems': 3, 'description': 'm, systematic shortfall'}, 'mean_orientation_error_rad': {'type': ['number', 'null'], 'description': 'rad'}, 'mean_orientation_axis_unit': {'type': ['array', 'null'], 'items': {'type': 'number'}, 'minItems': 3, 'maxItems': 3}, 'corrected_goal_position_m': {'type': ['array', 'null'], 'items': {'type': 'number'}, 'minItems': 3, 'maxItems': 3, 'description': 'm'}, 'corrected_goal_quaternion_xyzw': {'type': ['array', 'null'], 'items': {'type': 'number'}, 'minItems': 4, 'maxItems': 4}, 'predicted_position_residual_m': {'type': ['number', 'null'], 'description': '1-sigma scatter, m'}, 'predicted_orientation_residual_rad': {'type': ['number', 'null'], 'description': '1-sigma scatter, rad'}, 'suggested_base_translation_m': {'type': ['array', 'null'], 'items': {'type': 'number'}, 'minItems': 3, 'maxItems': 3, 'description': 'world [x,y,0], m'}, 'recommended_action': {'enum': ['close_gripper', 'retry_corrected_goal', 'move_base', 'replan_ik', 'stop_and_verify', 'collect_more_legs']}, 'unavailable_reason': {'type': 'object', 'required': ['last_position_residual_xyz_m', 'last_position_residual_m', 'last_orientation_residual_rad', 'mean_position_residual_xyz_m', 'mean_orientation_error_rad', 'mean_orientation_axis_unit', 'corrected_goal_position_m', 'corrected_goal_quaternion_xyzw', 'predicted_position_residual_m', 'predicted_orientation_residual_rad', 'suggested_base_translation_m'], 'additionalProperties': False, 'properties': {'last_position_residual_xyz_m': {'enum': [None, 'no_legs', 'no_measured_leg', 'nonfinite_commanded_goal']}, 'last_position_residual_m': {'enum': [None, 'no_legs', 'no_measured_leg', 'nonfinite_commanded_goal']}, 'last_orientation_residual_rad': {'enum': [None, 'no_legs', 'quaternion_missing', 'nonfinite_commanded_goal']}, 'mean_position_residual_xyz_m': {'enum': [None, 'no_legs', 'no_measured_leg', 'nonfinite_commanded_goal']}, 'mean_orientation_error_rad': {'enum': [None, 'no_legs', 'quaternion_missing', 'nonfinite_commanded_goal', 'mean_rotation_undefined']}, 'mean_orientation_axis_unit': {'enum': [None, 'no_legs', 'quaternion_missing', 'nonfinite_commanded_goal', 'mean_rotation_undefined', 'axis_undefined_zero_rotation']}, 'corrected_goal_position_m': {'enum': [None, 'no_legs', 'no_measured_leg', 'nonfinite_commanded_goal']}, 'corrected_goal_quaternion_xyzw': {'enum': [None, 'no_legs', 'quaternion_missing', 'nonfinite_commanded_goal', 'mean_rotation_undefined']}, 'predicted_position_residual_m': {'enum': [None, 'no_legs', 'no_measured_leg', 'nonfinite_commanded_goal', 'insufficient_legs']}, 'predicted_orientation_residual_rad': {'enum': [None, 'no_legs', 'quaternion_missing', 'nonfinite_commanded_goal', 'mean_rotation_undefined', 'insufficient_orientation']}, 'suggested_base_translation_m': {'enum': [None, 'no_legs', 'no_measured_leg', 'nonfinite_commanded_goal']}}}}}, 'rejection': None}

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
