import math

_PLAN_REASON = 'no_public_plan_effort_model'


def _finite(x):
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(v):
        return None
    return v


def _triple(value):
    if value is None:
        return None
    try:
        items = list(value)
    except TypeError:
        return None
    if len(items) != 3:
        return None
    out = []
    for item in items:
        f = _finite(item)
        if f is None:
            return None
        out.append(f)
    return out


def _position(pose):
    if not isinstance(pose, dict):
        return None
    for key in ('position_m', 'position'):
        if key in pose:
            return _triple(pose.get(key))
    return None


def _param(inputs, key, default):
    value = _finite(inputs.get(key)) if isinstance(inputs, dict) else None
    return default if value is None else value


def _joint4_index(inputs):
    raw = inputs.get('joint4_index', 3) if isinstance(inputs, dict) else 3
    try:
        return int(raw)
    except (TypeError, ValueError):
        return 3


def _bounds_high(inputs):
    bounds = inputs.get('joint4_bounds_m') if isinstance(inputs, dict) else None
    if bounds is not None:
        try:
            items = list(bounds)
        except TypeError:
            items = []
        if len(items) >= 2:
            high = _finite(items[1])
            if high is not None:
                return high
    return 0.46


def _joint_state(inputs):
    index = _joint4_index(inputs)
    joints = inputs.get('joints_20d') if isinstance(inputs, dict) else None
    if joints is None:
        return None, 'joint_state_unavailable'
    try:
        items = list(joints)
    except TypeError:
        return None, 'joint_state_unavailable'
    if not 0 <= index < len(items):
        return None, 'joint_state_unavailable'
    value = _finite(items[index])
    if value is None:
        return None, 'joint4_not_finite'
    return value, None


def _candidate_index(row, position):
    raw = row.get('candidate_index') if isinstance(row, dict) else None
    if raw is None:
        return position
    try:
        return int(raw)
    except (TypeError, ValueError):
        return position


def _case_inputs(case):
    inputs = getattr(case, 'inputs', None)
    if inputs is None and isinstance(case, dict):
        inputs = case.get('inputs')
    return inputs if isinstance(inputs, dict) else {}


def classify_case(case, api):
    return {'evaluation_status': 'quality',
            'reason': 'public joint state, current TCP and sampled candidate poses give an independent pre-motion joint4 feasibility estimate'}


def expected_output(case, api):
    inputs = _case_inputs(case)
    lift = _param(inputs, 'postgrasp_lift_m', 0.10)
    tolerance = _param(inputs, 'joint4_margin_tolerance_m', 1e-06)
    high = _bounds_high(inputs)
    joint4, joint4_reason = _joint_state(inputs)
    if joint4 is None:
        travel = None
        travel_reason = joint4_reason
    else:
        travel = high - joint4
        travel_reason = None
    tcp = _position(inputs.get('current_tcp'))
    tcp_z = None if tcp is None else tcp[2]
    raw = inputs.get('candidates')
    try:
        rows = list(raw) if raw is not None else []
    except TypeError:
        rows = []
    records = []
    feasible = []
    for position, row in enumerate(rows):
        index = _candidate_index(row, position)
        grasp = _position(row.get('grasp') if isinstance(row, dict) else None)
        pregrasp = _position(row.get('pregrasp') if isinstance(row, dict) else None)
        if grasp is None:
            rise = None
            rise_reason = 'grasp_pose_unavailable'
        elif tcp_z is None:
            rise = None
            rise_reason = 'current_tcp_unavailable'
        else:
            rise = grasp[2] + lift - tcp_z
            rise_reason = None
        if pregrasp is None:
            standoff = None
            standoff_reason = 'pregrasp_pose_unavailable'
        elif grasp is None:
            standoff = None
            standoff_reason = 'grasp_pose_unavailable'
        else:
            standoff = math.sqrt(sum((g - p) ** 2 for g, p in zip(grasp, pregrasp)))
            standoff_reason = None
        if travel is None:
            verdict = 'unknown'
            binding = 'joint_state_unavailable'
        elif rise is None:
            verdict = 'unknown'
            binding = 'grasp_pose_unavailable' if grasp is None else 'current_tcp_unavailable'
        elif rise > travel + tolerance:
            verdict = 'infeasible'
            binding = 'joint4_travel_exceeded'
        else:
            verdict = 'feasible'
            binding = 'none'
        if verdict == 'feasible':
            feasible.append(index)
        records.append({'candidate_index': index,
                        'feasibility': verdict,
                        'binding_constraint': binding,
                        'required_joint4_rise_m': rise,
                        'travel_remaining_m': travel,
                        'pregrasp_standoff_m': standoff,
                        'estimated_pregrasp_plan_s': None,
                        'unavailable_reason': {'required_joint4_rise_m': rise_reason,
                                               'travel_remaining_m': travel_reason,
                                               'pregrasp_standoff_m': standoff_reason,
                                               'estimated_pregrasp_plan_s': _PLAN_REASON}})
    return {'candidates': records,
            'n_candidates': len(records),
            'feasible_candidate_indices': sorted(feasible),
            'evaluated_joint4_position_m': joint4,
            'unavailable_reason': {'evaluated_joint4_position_m': joint4_reason}}


# Host-generated deterministic comparison; scientific settings in critic.json.
from types import SimpleNamespace as _HostCase
from critic_math import compare_expected as _host_compare
from validation import validate_output as _host_validate_output
_HOST_OUTPUT_SCHEMA = {'normal': {'additionalProperties': False, 'properties': {'candidates': {'items': {'additionalProperties': False, 'properties': {'binding_constraint': {'enum': ['none', 'joint4_travel_exceeded', 'joint_state_unavailable', 'current_tcp_unavailable', 'candidate_pose_unavailable'], 'type': 'string'}, 'candidate_index': {'minimum': 0, 'type': 'integer'}, 'estimated_pregrasp_plan_s': {'type': ['number', 'null']}, 'feasibility': {'enum': ['feasible', 'infeasible', 'unknown'], 'type': 'string'}, 'pregrasp_standoff_m': {'type': ['number', 'null']}, 'required_joint4_rise_m': {'type': ['number', 'null']}, 'travel_remaining_m': {'type': ['number', 'null']}, 'unavailable_reason': {'additionalProperties': False, 'properties': {'estimated_pregrasp_plan_s': {'enum': ['no_public_plan_effort_model'], 'type': 'string'}, 'pregrasp_standoff_m': {'enum': [None, 'pregrasp_pose_unavailable', 'grasp_pose_unavailable'], 'type': ['string', 'null']}, 'required_joint4_rise_m': {'enum': [None, 'current_tcp_unavailable', 'grasp_pose_unavailable'], 'type': ['string', 'null']}, 'travel_remaining_m': {'enum': [None, 'joint_state_unavailable', 'joint4_not_finite'], 'type': ['string', 'null']}}, 'required': ['required_joint4_rise_m', 'travel_remaining_m', 'pregrasp_standoff_m', 'estimated_pregrasp_plan_s'], 'type': 'object'}}, 'required': ['candidate_index', 'feasibility', 'binding_constraint', 'required_joint4_rise_m', 'travel_remaining_m', 'pregrasp_standoff_m', 'estimated_pregrasp_plan_s', 'unavailable_reason'], 'type': 'object'}, 'type': 'array'}, 'evaluated_joint4_position_m': {'type': ['number', 'null']}, 'feasible_candidate_indices': {'items': {'minimum': 0, 'type': 'integer'}, 'type': 'array'}, 'n_candidates': {'minimum': 0, 'type': 'integer'}, 'unavailable_reason': {'additionalProperties': False, 'properties': {'evaluated_joint4_position_m': {'enum': [None, 'joint_state_unavailable', 'joint4_not_finite'], 'type': ['string', 'null']}}, 'required': ['evaluated_joint4_position_m'], 'type': 'object'}}, 'required': ['candidates', 'n_candidates', 'feasible_candidate_indices', 'evaluated_joint4_position_m', 'unavailable_reason'], 'type': 'object'}, 'rejection': None}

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
