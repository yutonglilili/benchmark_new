import math

import numpy as np

CLASSES = ('pregrasp_trajectory_infeasible', 'approach_blocked', 'closed_empty',
           'closed_then_lost_in_lift', 'unknown')
APERTURE_LIMIT_M = 0.100
CLAMP_INSET_M = 0.004
HOLD_THRESHOLD_M = 0.030
NO_CHANGE_M = 0.003
NO_CHANGE_DEG = 2.0
CORRECTIONS = {
    'pregrasp_trajectory_infeasible': (0.0, 0.040),
    'approach_blocked': (0.020, 0.020),
    'closed_empty': (-0.015, 0.0),
    'closed_then_lost_in_lift': (-0.010, 0.0),
}


def _finite(value):
    if isinstance(value, bool):
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if math.isfinite(out) else None


def _array(value, size):
    if value is None or isinstance(value, (str, bytes, dict)):
        return None
    try:
        arr = np.asarray(value, dtype=float).reshape(-1)
    except (TypeError, ValueError):
        return None
    if arr.size != size or not np.all(np.isfinite(arr)):
        return None
    return arr


def _pose(value):
    if not isinstance(value, dict):
        return None, None
    return _array(value.get('position_m'), 3), _array(value.get('quaternion_xyzw'), 4)


def _classify(attempt):
    pre = attempt.get('pregrasp_reached')
    grasp = attempt.get('grasp_reached')
    at_grasp = attempt.get('contact_mode_at_grasp')
    after = attempt.get('contact_mode_after_lift')
    held = attempt.get('object_retained')
    if pre is False:
        return 'pregrasp_trajectory_infeasible', 'pregrasp_not_reached'
    if pre is True and grasp is False:
        return 'approach_blocked', 'grasp_not_reached_after_pregrasp'
    if grasp is True and at_grasp == 'none' and after in (None, 'none') and held is not True:
        return 'closed_empty', 'no_contact_at_close'
    if grasp is True and at_grasp in ('unilateral', 'bilateral') and (
            held is False or after in (None, 'none')):
        return 'closed_then_lost_in_lift', 'contact_lost_during_lift'
    if held is True and after in ('unilateral', 'bilateral'):
        return 'unknown', 'successful_attempt_reported'
    return 'unknown', 'phase_evidence_missing'


def _rotate(quat, deg):
    out = np.array(quat, dtype=float)
    if abs(deg) < 1e-12:
        return out
    half = math.radians(deg) / 2.0
    bx, by, bz, bw = (math.sin(half), 0.0, 0.0, math.cos(half))
    ax, ay, az, aw = (float(out[0]), float(out[1]), float(out[2]), float(out[3]))
    prod = np.array([
        aw * bx + ax * bw + ay * bz - az * by,
        aw * by - ax * bz + ay * bw + az * bx,
        aw * bz + ax * by - ay * bx + az * bw,
        aw * bw - ax * bx - ay * by - az * bz,
    ])
    norm = float(np.linalg.norm(prod))
    return prod / norm if norm > 0.0 else prod


def _cloud(value):
    if not isinstance(value, (list, tuple)):
        return None
    try:
        arr = np.asarray(value, dtype=float)
    except (TypeError, ValueError):
        return None
    if arr.ndim != 2 or arr.shape[1] != 3:
        return None
    arr = arr[np.all(np.isfinite(arr), axis=1)]
    return arr if arr.shape[0] >= 3 else None


def _travel(inputs):
    bounds = _array(inputs.get('joint4_bounds_m'), 2)
    if bounds is None:
        return None
    remaining = _finite(inputs.get('joint4_travel_remaining_m'))
    if remaining is None:
        return None
    if not (float(bounds[0]) <= remaining <= float(bounds[1])):
        return None
    return remaining


def classify_case(case, api):
    inputs = case.inputs if isinstance(case.inputs, dict) else {}
    attempt = inputs.get('attempt')
    if not isinstance(attempt, dict):
        attempt = {}
    failure_class, reason = _classify(attempt)
    return {'evaluation_status': 'quality',
            'reason': 'recorded attempt classified %s (%s)' % (failure_class, reason)}


def expected_output(case, api):
    inputs = case.inputs if isinstance(case.inputs, dict) else {}
    attempt = inputs.get('attempt')
    if not isinstance(attempt, dict):
        attempt = {}
    candidate = inputs.get('candidate')
    if not isinstance(candidate, dict):
        candidate = {}
    failure_class, classification_reason = _classify(attempt)

    width = _finite(candidate.get('grip_width_m'))
    if width is None or width <= 0.0:
        aperture = 'not_evaluated'
    elif width > APERTURE_LIMIT_M:
        aperture = 'exceeded'
    else:
        aperture = 'within'

    p_pre, q_pre = _pose(candidate.get('pregrasp_pose'))
    p_grasp, q_grasp = _pose(candidate.get('grasp_pose'))
    separation = None
    if p_pre is not None and p_grasp is not None:
        separation = float(np.linalg.norm(p_pre - p_grasp))

    rejection = None
    if aperture == 'exceeded':
        rejection = 'grip_width_exceeds_aperture'
    elif separation is None or q_pre is None or q_grasp is None:
        rejection = 'attempted_pose_unavailable'
    elif separation <= 1e-9:
        rejection = 'malformed_candidate'
    elif failure_class == 'unknown':
        rejection = 'no_correction_for_class'

    dz_requested = 0.0
    standoff = 0.0
    rotation = 0.0
    dz_applied = None
    if rejection is None:
        dz_requested, standoff = CORRECTIONS[failure_class]
        if (failure_class == 'closed_then_lost_in_lift'
                and attempt.get('contact_mode_at_grasp') == 'unilateral'):
            rotation = 45.0
        if dz_requested == 0.0:
            dz_applied = 0.0
        else:
            cloud = _cloud(inputs.get('object_points_m'))
            if cloud is None:
                rejection = 'object_extent_unavailable'
            else:
                low = float(np.percentile(cloud[:, 2], 5.0)) + CLAMP_INSET_M
                high = float(np.percentile(cloud[:, 2], 98.0)) - CLAMP_INSET_M
                if high < low:
                    rejection = 'object_extent_unavailable'
                else:
                    dz_applied = min(max(float(p_grasp[2]) + dz_requested, low), high) - float(p_grasp[2])
        if (rejection is None and abs(dz_applied) < NO_CHANGE_M and standoff < NO_CHANGE_M
                and rotation < NO_CHANGE_DEG):
            rejection = 'failed_class_repeated_unchanged'

    target_z = None
    if rejection is None:
        target_z = float(p_grasp[2]) + dz_applied

    lift = _finite(inputs.get('commanded_lift_m'))
    tcp = inputs.get('current_tcp')
    p_tcp = None
    if isinstance(tcp, dict):
        p_tcp, _q_tcp = _pose(tcp)
    remaining = _travel(inputs)
    rise = None
    if target_z is not None and p_tcp is not None and lift is not None:
        rise = target_z + lift - float(p_tcp[2])
    if rejection is None and rise is not None and remaining is not None and rise > remaining + 1e-9:
        rejection = 'joint4_travel_exceeded'
    if rise is None or remaining is None:
        joint4_status = 'not_evaluated'
    elif rise > remaining + 1e-9:
        joint4_status = 'exceeded'
    else:
        joint4_status = 'within'

    if rejection is None:
        unit = (p_pre - p_grasp) / separation
        grasp_position = [float(p_grasp[0]), float(p_grasp[1]), target_z]
        pre_position = np.array([float(p_pre[0]), float(p_pre[1]),
                                 float(p_pre[2]) + dz_applied]) + standoff * unit
        corrected_pregrasp = {'position_m': [float(x) for x in pre_position],
                              'quaternion_xyzw': [float(x) for x in _rotate(q_pre, rotation)]}
        corrected_grasp = {'position_m': grasp_position,
                           'quaternion_xyzw': [float(x) for x in _rotate(q_grasp, rotation)]}
        correction_status = 'applied'
        offset = float(dz_applied)
        standoff_out = float(standoff)
        rotation_out = float(rotation)
    else:
        corrected_pregrasp = None
        corrected_grasp = None
        correction_status = 'refused'
        offset = None
        standoff_out = None
        rotation_out = None

    if target_z is None:
        reason_joint4 = 'no_target_grasp'
    elif p_tcp is None or lift is None:
        reason_joint4 = 'current_tcp_unavailable'
    else:
        reason_joint4 = None

    calibration = inputs.get('calibration')
    if not isinstance(calibration, (list, tuple)):
        calibration = []
    entries = [entry for entry in calibration if isinstance(entry, dict)]
    modes = sorted({entry.get('failure_class') for entry in entries
                    if entry.get('failure_class') in CLASSES})
    comparable = [entry for entry in entries if entry.get('failure_class') == failure_class]
    margin = None
    sigma = None
    reason_margin = None
    reason_sigma = None
    used = 0
    if lift is None:
        reason_margin = 'calibration_lift_not_positive'
        reason_sigma = 'calibration_lift_not_positive'
    elif not comparable:
        reason_margin = 'no_comparable_calibration_attempt'
        reason_sigma = 'no_comparable_calibration_attempt'
    elif any(_finite(entry.get('lift_rise_m')) is None for entry in comparable):
        reason_margin = 'calibration_rise_missing'
        reason_sigma = 'calibration_rise_missing'
    elif any(_finite(entry.get('lift_distance_m')) is None
             or _finite(entry.get('lift_distance_m')) <= 0.0 for entry in comparable):
        reason_margin = 'calibration_lift_not_positive'
        reason_sigma = 'calibration_lift_not_positive'
    else:
        terms = []
        sigmas = []
        for entry in comparable:
            scale = lift / _finite(entry.get('lift_distance_m'))
            terms.append(_finite(entry.get('lift_rise_m')) * scale - HOLD_THRESHOLD_M)
            entry_sigma = _finite(entry.get('lift_rise_sigma_m'))
            sigmas.append(None if entry_sigma is None else abs(entry_sigma) * scale)
        used = len(terms)
        margin = float(sum(terms) / used)
        if any(item is None for item in sigmas):
            reason_sigma = 'calibration_sigma_missing'
        elif used == 1:
            reason_sigma = 'single_calibration_attempt'
        else:
            sigma = float(math.sqrt(sum(item * item for item in sigmas)) / used)

    index = inputs.get('candidate_index')
    if isinstance(index, bool) or not isinstance(index, (int, np.integer)):
        index = None
    return {
        'failure_class': failure_class,
        'classification_reason': classification_reason,
        'candidate_index': None if index is None else int(index),
        'aperture_check': aperture,
        'correction_status': correction_status,
        'rejection_reason': rejection,
        'offset_world_z_m': offset,
        'pregrasp_standoff_increase_m': standoff_out,
        'closing_axis_rotation_deg': rotation_out,
        'corrected_pregrasp': corrected_pregrasp,
        'corrected_grasp': corrected_grasp,
        'joint4': {'required_joint4_rise_m': rise,
                   'travel_remaining_m': remaining,
                   'status': joint4_status},
        'retention_margin_m': margin,
        'retention_margin_sigma_m': sigma,
        'calibration_n': used,
        'calibration_failure_modes': [str(mode) for mode in modes],
        'unavailable_reason': {'retention_margin_m': reason_margin,
                               'retention_margin_sigma_m': reason_sigma,
                               'required_joint4_rise_m': reason_joint4},
    }


# Host-generated deterministic comparison; scientific settings in critic.json.
from types import SimpleNamespace as _HostCase
from critic_math import compare_expected as _host_compare
from validation import validate_output as _host_validate_output
_HOST_OUTPUT_SCHEMA = {'normal': {'type': 'object', 'required': ['failure_class', 'classification_reason', 'candidate_index', 'aperture_check', 'correction_status', 'rejection_reason', 'offset_world_z_m', 'pregrasp_standoff_increase_m', 'closing_axis_rotation_deg', 'corrected_pregrasp', 'corrected_grasp', 'joint4', 'retention_margin_m', 'retention_margin_sigma_m', 'calibration_n', 'calibration_failure_modes', 'unavailable_reason'], 'additionalProperties': False, 'properties': {'failure_class': {'enum': ['pregrasp_trajectory_infeasible', 'approach_blocked', 'closed_empty', 'closed_then_lost_in_lift', 'unknown']}, 'classification_reason': {'enum': ['pregrasp_not_reached', 'grasp_not_reached_after_pregrasp', 'no_contact_at_close', 'contact_lost_during_lift', 'successful_attempt_reported', 'phase_evidence_missing']}, 'candidate_index': {'type': ['integer', 'null']}, 'aperture_check': {'enum': ['within', 'exceeded', 'not_evaluated']}, 'correction_status': {'enum': ['applied', 'refused']}, 'rejection_reason': {'enum': ['grip_width_exceeds_aperture', 'attempted_pose_unavailable', 'malformed_candidate', 'no_correction_for_class', 'object_extent_unavailable', 'failed_class_repeated_unchanged', 'joint4_travel_exceeded', None]}, 'offset_world_z_m': {'type': ['number', 'null']}, 'pregrasp_standoff_increase_m': {'type': ['number', 'null']}, 'closing_axis_rotation_deg': {'type': ['number', 'null']}, 'corrected_pregrasp': {'type': ['object', 'null'], 'required': ['position_m', 'quaternion_xyzw'], 'additionalProperties': False, 'properties': {'position_m': {'type': 'array', 'items': {'type': 'number'}, 'minItems': 3, 'maxItems': 3}, 'quaternion_xyzw': {'type': 'array', 'items': {'type': 'number'}, 'minItems': 4, 'maxItems': 4}}}, 'corrected_grasp': {'type': ['object', 'null'], 'required': ['position_m', 'quaternion_xyzw'], 'additionalProperties': False, 'properties': {'position_m': {'type': 'array', 'items': {'type': 'number'}, 'minItems': 3, 'maxItems': 3}, 'quaternion_xyzw': {'type': 'array', 'items': {'type': 'number'}, 'minItems': 4, 'maxItems': 4}}}, 'joint4': {'type': 'object', 'required': ['required_joint4_rise_m', 'travel_remaining_m', 'status'], 'additionalProperties': False, 'properties': {'required_joint4_rise_m': {'type': ['number', 'null']}, 'travel_remaining_m': {'type': ['number', 'null']}, 'status': {'enum': ['within', 'exceeded', 'not_evaluated']}}}, 'retention_margin_m': {'type': ['number', 'null']}, 'retention_margin_sigma_m': {'type': ['number', 'null']}, 'calibration_n': {'type': 'integer', 'minimum': 0}, 'calibration_failure_modes': {'type': 'array', 'items': {'enum': ['pregrasp_trajectory_infeasible', 'approach_blocked', 'closed_empty', 'closed_then_lost_in_lift', 'unknown']}}, 'unavailable_reason': {'type': 'object', 'required': ['retention_margin_m', 'retention_margin_sigma_m', 'required_joint4_rise_m'], 'additionalProperties': False, 'properties': {'retention_margin_m': {'enum': ['no_comparable_calibration_attempt', 'calibration_rise_missing', 'calibration_lift_not_positive', None]}, 'retention_margin_sigma_m': {'enum': ['no_comparable_calibration_attempt', 'calibration_rise_missing', 'calibration_lift_not_positive', 'calibration_sigma_missing', 'single_calibration_attempt', None]}, 'required_joint4_rise_m': {'enum': ['no_target_grasp', 'current_tcp_unavailable', None]}}}}}, 'rejection': None}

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
