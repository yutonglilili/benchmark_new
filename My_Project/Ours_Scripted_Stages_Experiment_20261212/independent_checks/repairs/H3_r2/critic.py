import math

OPEN_RAD = 0.0435
CLOSED_RAD = 0.0015
MATERIAL_MARGIN_RAD = 0.0010
SANE_LO_RAD = -1e-6
SANE_HI_RAD = 0.0500
SIGMA_TCP_M = 0.005
SIGMA_CHORD_M = 0.005 * math.sqrt(2.0)
SIGMA_YAW_DEG = 1.5
MIN_ROTATION_DEG = 2.0


def classify_case(case, api):
    return {
        "evaluation_status": "quality",
        "reason": (
            "In-domain public telemetry window: the per-pad aperture response under the "
            "recorded command decides the grade, and every quantity this window cannot "
            "measure must carry its own named unavailability instead of a number."
        ),
    }


def _finite(value):
    try:
        x = float(value)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) else None


def _gap(entity):
    if entity is None:
        return None
    raw = entity.get("gap_public_calls")
    if raw is None:
        return None
    try:
        return int(raw)
    except (TypeError, ValueError):
        return None


def _triple(vec):
    return (float(vec[0]), float(vec[1]), float(vec[2]))


def _position(entity):
    return _triple(entity["position_world"])


def _target_position(entity):
    return _triple(entity["target_position_world"])


def _centre(entity):
    return _triple(entity["center_world"])


def _distance(a, b):
    return math.sqrt((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2)


def _yaw_deg(q):
    w, x, y, z = float(q[0]), float(q[1]), float(q[2]), float(q[3])
    return math.degrees(math.atan2(2.0 * (w * z + x * y), 1.0 - 2.0 * (y * y + z * z)))


def _total_rotation_deg(qa, qb):
    a = [float(v) for v in qa]
    b = [float(v) for v in qb]
    na = math.sqrt(sum(v * v for v in a))
    nb = math.sqrt(sum(v * v for v in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    dot = abs(sum(a[i] * b[i] for i in range(4))) / (na * nb)
    dot = min(1.0, max(0.0, dot))
    return math.degrees(2.0 * math.acos(dot))


def _wrap_deg(angle):
    a = math.fmod(float(angle), 360.0)
    if a <= -180.0:
        a += 360.0
    elif a > 180.0:
        a -= 360.0
    return a


def expected_output(case, api):
    inp = case.inputs
    start_raw = inp["aperture_start_rad"]
    end_raw = inp["aperture_end_rad"]
    start_vals = [_finite(start_raw[0]), _finite(start_raw[1])]
    end_vals = [_finite(end_raw[0]), _finite(end_raw[1])]
    readings_ok = all(v is not None for v in start_vals + end_vals)
    s = [0.0 if v is None else v for v in start_vals]
    e = [0.0 if v is None else v for v in end_vals]

    gap_raw = inp.get("aperture_start_gap")
    gap = None if gap_raw is None else int(gap_raw)

    ref = inp.get("tcp_reference")
    cmd = inp.get("motion_command")
    end_pose = inp.get("tcp_end")
    part_start = inp.get("part_start")
    part_end = inp.get("part_end")

    ref_gap = _gap(ref)
    cmd_gap = _gap(cmd)
    end_gap = _gap(end_pose)
    part_start_gap = _gap(part_start)
    part_end_gap = _gap(part_end)

    engagement = None
    reason = None
    if not readings_ok:
        engagement, reason = "insufficient_evidence", "aperture_unavailable"
    elif (any(v < SANE_LO_RAD or v > SANE_HI_RAD for v in s + e)
          or gap is None or gap == 0):
        engagement, reason = "insufficient_evidence", "contradictory_evidence"
    elif cmd is None or cmd_gap is None or cmd_gap > gap:
        engagement, reason = "insufficient_evidence", "no_motion_commanded"
    else:
        holding = [CLOSED_RAD < s[p] < OPEN_RAD - MATERIAL_MARGIN_RAD for p in (0, 1)]
        parked = [e[p] >= OPEN_RAD for p in (0, 1)]
        closed = [e[p] <= CLOSED_RAD for p in (0, 1)]
        unloaded = any(holding[p] and (parked[p] or closed[p]) for p in (0, 1))
        if unloaded:
            engagement = "slipping"
        elif parked[0] and parked[1]:
            engagement, reason = "insufficient_evidence", "no_closure_under_command"
        elif closed[0] and closed[1]:
            engagement = "empty_closed"
        elif closed[0] or closed[1]:
            engagement = "one_pad_only"
        elif parked[0] or parked[1]:
            engagement = "one_pad_only"
        else:
            engagement = "engaged_on_part"

    cmd_value = None
    cmd_sigma = None
    cmd_reason = None
    if cmd is None:
        cmd_reason = "no_motion_command"
    elif ref is None:
        cmd_reason = "no_tcp_reference"
    elif ref_gap is None or cmd_gap is None or gap is None:
        cmd_reason = "no_window_order"
    elif ref_gap > gap or cmd_gap > gap:
        cmd_reason = "outside_window"
    elif ref_gap < cmd_gap:
        cmd_reason = "tcp_reference_after_command"
    else:
        cmd_value = _distance(_position(ref), _target_position(cmd))
        cmd_sigma = SIGMA_TCP_M

    ach_value = None
    ach_sigma = None
    ach_reason = None
    if ref is None:
        ach_reason = "no_tcp_reference"
    elif end_pose is None:
        ach_reason = "no_tcp_end_sample"
    elif ref_gap is None or end_gap is None or gap is None:
        ach_reason = "no_window_order"
    elif ref_gap > gap or end_gap > gap:
        ach_reason = "outside_window"
    elif not end_gap < ref_gap:
        ach_reason = "tcp_end_not_after_tcp_reference"
    else:
        ach_value = _distance(_position(ref), _position(end_pose))
        ach_sigma = SIGMA_TCP_M * math.sqrt(2.0)

    ratio_value = None
    ratio_sigma = None
    ratio_reason = None
    if cmd_value is None:
        ratio_reason = "commanded_unavailable"
    elif ach_value is None:
        ratio_reason = "achieved_unavailable"
    elif not cmd_value > 0.0:
        ratio_reason = "zero_commanded_displacement"
    else:
        ratio_value = ach_value / cmd_value
        ratio_sigma = math.hypot(ach_sigma / cmd_value, ratio_value * cmd_sigma / cmd_value)

    rot_value = None
    rot_sigma = None
    rot_reason = None
    if part_start is None:
        rot_reason = "part_start_unavailable"
    elif part_end is None:
        rot_reason = "part_end_unavailable"
    elif part_start_gap is None or part_end_gap is None or not part_start_gap > part_end_gap:
        rot_reason = "part_observations_not_ordered"
    else:
        qs = part_start["quaternion_wxyz"]
        qe = part_end["quaternion_wxyz"]
        rot_value = _wrap_deg(_yaw_deg(qe) - _yaw_deg(qs))
        tilt = max(0.0, _total_rotation_deg(qs, qe) - abs(rot_value))
        rot_sigma = math.sqrt((math.sqrt(2.0) * SIGMA_YAW_DEG) ** 2 + (0.25 * tilt) ** 2)

    hinge_value = None
    hinge_sigma = None
    hinge_reason = None
    if rot_value is None:
        if part_start is None or part_end is None:
            hinge_reason = "part_observations_unavailable"
        else:
            hinge_reason = "part_observations_not_ordered"
    elif abs(rot_value) < MIN_ROTATION_DEG:
        hinge_reason = "rotation_too_small"
    else:
        c0 = _centre(part_start)
        c1 = _centre(part_end)
        chord = math.hypot(c1[0] - c0[0], c1[1] - c0[1])
        half = math.radians(abs(rot_value)) / 2.0
        sin_half = math.sin(half)
        cos_half = math.cos(half)
        hinge_value = chord / (2.0 * sin_half)
        hinge_sigma = math.sqrt(
            (SIGMA_CHORD_M / (2.0 * sin_half)) ** 2
            + (chord * cos_half / (4.0 * sin_half ** 2) * math.radians(rot_sigma)) ** 2
        )

    return {
        "engagement": engagement,
        "not_decided_reason": reason,
        "aperture_change_rad": {"left": e[0] - s[0], "right": e[1] - s[1]},
        "commanded_displacement_m": cmd_value,
        "commanded_displacement_uncertainty_m": cmd_sigma,
        "achieved_displacement_m": ach_value,
        "achieved_displacement_uncertainty_m": ach_sigma,
        "displacement_ratio": ratio_value,
        "displacement_ratio_uncertainty": ratio_sigma,
        "joint_rotation_deg": rot_value,
        "joint_rotation_uncertainty_deg": rot_sigma,
        "hinge_radius_m": hinge_value,
        "hinge_radius_uncertainty_m": hinge_sigma,
        "unavailable": {
            "commanded_displacement": cmd_reason,
            "achieved_displacement": ach_reason,
            "displacement_ratio": ratio_reason,
            "joint_rotation": rot_reason,
            "hinge_radius": hinge_reason,
        },
    }


# Host-generated deterministic comparison; scientific settings in critic.json.
from types import SimpleNamespace as _HostCase
from critic_math import compare_expected as _host_compare
from validation import validate_output as _host_validate_output
_HOST_OUTPUT_SCHEMA = {'normal': {'additionalProperties': False, 'properties': {'achieved_displacement_m': {'minimum': 0, 'type': ['number', 'null']}, 'achieved_displacement_uncertainty_m': {'minimum': 0, 'type': ['number', 'null']}, 'aperture_change_rad': {'additionalProperties': False, 'properties': {'left': {'type': 'number'}, 'right': {'type': 'number'}}, 'required': ['left', 'right'], 'type': 'object'}, 'commanded_displacement_m': {'minimum': 0, 'type': ['number', 'null']}, 'commanded_displacement_uncertainty_m': {'minimum': 0, 'type': ['number', 'null']}, 'displacement_ratio': {'minimum': 0, 'type': ['number', 'null']}, 'displacement_ratio_uncertainty': {'minimum': 0, 'type': ['number', 'null']}, 'engagement': {'enum': ['engaged_on_part', 'one_pad_only', 'empty_closed', 'slipping', 'insufficient_evidence']}, 'hinge_radius_m': {'minimum': 0, 'type': ['number', 'null']}, 'hinge_radius_uncertainty_m': {'minimum': 0, 'type': ['number', 'null']}, 'joint_rotation_deg': {'type': ['number', 'null']}, 'joint_rotation_uncertainty_deg': {'minimum': 0, 'type': ['number', 'null']}, 'not_decided_reason': {'enum': [None, 'no_motion_commanded', 'aperture_unavailable', 'part_not_observable', 'contradictory_evidence', 'no_closure_under_command']}, 'unavailable': {'additionalProperties': False, 'properties': {'achieved_displacement': {'enum': [None, 'no_tcp_reference', 'no_tcp_end_sample', 'no_window_order', 'outside_window', 'tcp_end_not_after_tcp_reference']}, 'commanded_displacement': {'enum': [None, 'no_motion_command', 'no_tcp_reference', 'no_window_order', 'outside_window', 'tcp_reference_after_command']}, 'displacement_ratio': {'enum': [None, 'commanded_unavailable', 'achieved_unavailable', 'zero_commanded_displacement']}, 'hinge_radius': {'enum': [None, 'part_observations_unavailable', 'part_observations_not_ordered', 'rotation_too_small']}, 'joint_rotation': {'enum': [None, 'part_start_unavailable', 'part_end_unavailable', 'part_observations_not_ordered']}}, 'required': ['commanded_displacement', 'achieved_displacement', 'displacement_ratio', 'joint_rotation', 'hinge_radius'], 'type': 'object'}}, 'required': ['engagement', 'not_decided_reason', 'aperture_change_rad', 'commanded_displacement_m', 'commanded_displacement_uncertainty_m', 'achieved_displacement_m', 'achieved_displacement_uncertainty_m', 'displacement_ratio', 'displacement_ratio_uncertainty', 'joint_rotation_deg', 'joint_rotation_uncertainty_deg', 'hinge_radius_m', 'hinge_radius_uncertainty_m', 'unavailable'], 'type': 'object'}, 'rejection': None}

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
