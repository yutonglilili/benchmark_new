"""Independent expected output for the per-step pull-retention estimate.

Derived only from the public input: the measured per-pad finger angles, the
declared stroke limits and telemetry resolution, the measured TCP pose, the
single-view bar geometry and the optional previous sample. No candidate
output, history or task outcome is used.
"""

import math

CLOSED_TOL_RAD = 0.001
OPEN_TOL_RAD = 0.0005
SLIDING_APERTURE_EPS_RAD = 0.0005
SLIDING_TCP_MOTION_M = 0.005
BAR_RADIUS_MIN_M = 0.001
BAR_RADIUS_MAX_M = 0.06
ESCAPE_RATIO_LIMIT = 2.0
BAR_AXIS_GAP_PARALLEL_LIMIT = 0.985

PARALLEL_REASON = "bar_axis_parallel_to_gap"

REASON_KEYS = (
    "pad_a_aperture_rad",
    "pad_b_aperture_rad",
    "pad_a_gap_m",
    "pad_b_gap_m",
    "aperture_margin_rad",
    "aperture_margin_m",
    "pad_a_aperture_change_rad",
    "pad_b_aperture_change_rad",
    "tcp_motion_m",
    "obstructed_pad_count",
    "bar_offset_along_axis_m",
    "bar_offset_along_axis_sigma_m",
    "bar_offset_perp_axis_m",
    "bar_offset_perp_axis_sigma_m",
    "escape_margin_m",
    "escape_margin_sigma_m",
    "escape_ratio",
    "escape_ratio_sigma",
    "commanded_pad_a_rad",
    "commanded_pad_b_rad",
    "bar_age_s",
    "sample_time_s",
)


def classify_case(case, api):
    return {
        "evaluation_status": "quality",
        "reason": (
            "in-domain per-step retention/escape estimate: the independent "
            "expectation is recomputed from the measured pad angles, the "
            "measured TCP pose and the single-view bar geometry, and every "
            "unmeasured quantity stays null with its own reason"
        ),
    }


def _num(value):
    if value is None or isinstance(value, bool) or isinstance(value, str):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    return number


def _vec(value, size):
    if value is None or isinstance(value, (str, bool, dict)):
        return None
    try:
        items = list(value)
    except TypeError:
        return None
    if len(items) != size:
        return None
    out = []
    for item in items:
        number = _num(item)
        if number is None:
            return None
        out.append(number)
    return tuple(out)


def _mapping(value):
    return value if isinstance(value, dict) else {}


def _sample(value):
    return value if isinstance(value, dict) else None


def _inputs(case):
    if isinstance(case, dict):
        value = case.get("inputs")
    else:
        value = getattr(case, "inputs", None)
    return value if isinstance(value, dict) else {}


def _flag(value):
    return value if isinstance(value, bool) else None


def _track(value):
    label = _mapping(value).get("track_id")
    if isinstance(label, str) and label != "":
        return label
    return None


def _limits(value):
    limits = _mapping(value)
    closed = _num(limits.get("closed_rad"))
    opened = _num(limits.get("open_rad"))
    resolution = _num(limits.get("aperture_resolution_rad"))
    return (0.0 if closed is None else closed,
            0.044 if opened is None else opened,
            resolution)


def _pad_state(angle, closed, opened, closed_tol, open_tol):
    if angle is None:
        return "unknown"
    if angle <= closed + closed_tol:
        return "closed_limit"
    if angle >= opened - open_tol:
        return "open_limit"
    return "obstructed"


def _bar(value):
    """Single-view bar geometry, or None when it is not a usable bar."""
    bar = _mapping(value)
    center = _vec(bar.get("center_m"), 3)
    axis = _vec(bar.get("axis_unit"), 3)
    radius = _num(bar.get("radius_m"))
    if center is None or axis is None or radius is None:
        return None
    norm = math.sqrt(sum(component * component for component in axis))
    if norm == 0.0:
        return None
    if radius < BAR_RADIUS_MIN_M or radius > BAR_RADIUS_MAX_M:
        return None
    return {
        "center": center,
        "axis": tuple(component / norm for component in axis),
        "radius": radius,
        "center_sigma": _num(bar.get("center_sigma_m")),
        "radius_sigma": _num(bar.get("radius_sigma_m")),
    }


def _gap_axis(quaternion):
    """TCP rotation column 1 (the opening axis) from a normalized XYZW quaternion."""
    q = _vec(quaternion, 4)
    if q is None:
        return None
    norm = math.sqrt(sum(component * component for component in q))
    if norm == 0.0:
        return None
    x, y, z, w = (component / norm for component in q)
    return (2.0 * (x * y - z * w),
            1.0 - 2.0 * (x * x + z * z),
            2.0 * (y * z + x * w))


def _pose(sample):
    if not isinstance(sample, dict):
        return None
    position = _vec(sample.get("tcp_position_m"), 3)
    if position is None:
        return None
    axis = _gap_axis(sample.get("tcp_quaternion_xyzw"))
    if axis is None:
        return None
    return {"position": position, "y": axis}


def _ratio_sigma(numerator, denominator, numerator_sigma, denominator_sigma):
    return math.hypot(
        numerator_sigma / denominator,
        (numerator / denominator) * (denominator_sigma / denominator),
    )


def expected_output(case, api):
    inputs = _inputs(case)
    closed, opened, resolution = _limits(inputs.get("pad_limits_rad"))
    closed_tol = max(CLOSED_TOL_RAD, 0.0 if resolution is None else resolution)
    open_tol = max(OPEN_TOL_RAD, 0.0 if resolution is None else resolution)

    sampled = _sample(inputs.get("sampled")) or {}
    previous = _sample(inputs.get("previous"))

    angle_a = _num(sampled.get("pad_a_angle_rad"))
    angle_b = _num(sampled.get("pad_b_angle_rad"))
    prev_angle_a = _num(previous.get("pad_a_angle_rad")) if previous else None
    prev_angle_b = _num(previous.get("pad_b_angle_rad")) if previous else None

    state_a = _pad_state(angle_a, closed, opened, closed_tol, open_tol)
    state_b = _pad_state(angle_b, closed, opened, closed_tol, open_tol)
    prev_state_a = _pad_state(prev_angle_a, closed, opened, closed_tol, open_tol)
    prev_state_b = _pad_state(prev_angle_b, closed, opened, closed_tol, open_tol)

    aperture_a = None if angle_a is None else angle_a - closed
    aperture_b = None if angle_b is None else angle_b - closed
    prev_aperture_a = None if prev_angle_a is None else prev_angle_a - closed
    prev_aperture_b = None if prev_angle_b is None else prev_angle_b - closed

    calibration = _mapping(inputs.get("pad_gap_calibration_m_per_rad"))
    k_a = _num(calibration.get("pad_a"))
    k_b = _num(calibration.get("pad_b"))

    reason = {}
    reason["pad_a_aperture_rad"] = None if aperture_a is not None else "finger_telemetry_missing"
    reason["pad_b_aperture_rad"] = None if aperture_b is not None else "finger_telemetry_missing"

    if aperture_a is None or aperture_b is None:
        obstructed = None
        reason["obstructed_pad_count"] = "finger_telemetry_missing"
    else:
        obstructed = int(state_a == "obstructed") + int(state_b == "obstructed")
        reason["obstructed_pad_count"] = None

    if aperture_a is None:
        gap_a, reason["pad_a_gap_m"] = None, "finger_telemetry_missing"
    elif k_a is None:
        gap_a, reason["pad_a_gap_m"] = None, "pad_gap_calibration_missing"
    else:
        gap_a, reason["pad_a_gap_m"] = aperture_a * k_a, None

    if aperture_b is None:
        gap_b, reason["pad_b_gap_m"] = None, "finger_telemetry_missing"
    elif k_b is None:
        gap_b, reason["pad_b_gap_m"] = None, "pad_gap_calibration_missing"
    else:
        gap_b, reason["pad_b_gap_m"] = aperture_b * k_b, None

    if aperture_a is None or aperture_b is None:
        margin_rad, reason["aperture_margin_rad"] = None, "finger_telemetry_missing"
    else:
        margin_rad, reason["aperture_margin_rad"] = min(aperture_a, aperture_b), None

    if aperture_a is None or aperture_b is None:
        margin_m, reason["aperture_margin_m"] = None, "finger_telemetry_missing"
    elif k_a is None or k_b is None:
        margin_m, reason["aperture_margin_m"] = None, "pad_gap_calibration_missing"
    else:
        margin_m, reason["aperture_margin_m"] = min(aperture_a * k_a, aperture_b * k_b), None

    if aperture_a is None:
        change_a, reason["pad_a_aperture_change_rad"] = None, "finger_telemetry_missing"
    elif prev_aperture_a is None:
        change_a, reason["pad_a_aperture_change_rad"] = None, "previous_finger_telemetry_missing"
    else:
        change_a, reason["pad_a_aperture_change_rad"] = aperture_a - prev_aperture_a, None

    if aperture_b is None:
        change_b, reason["pad_b_aperture_change_rad"] = None, "finger_telemetry_missing"
    elif prev_aperture_b is None:
        change_b, reason["pad_b_aperture_change_rad"] = None, "previous_finger_telemetry_missing"
    else:
        change_b, reason["pad_b_aperture_change_rad"] = aperture_b - prev_aperture_b, None

    pose = _pose(sampled)
    prev_pose = _pose(previous)
    if pose is None:
        motion, reason["tcp_motion_m"] = None, "tcp_pose_missing"
    elif prev_pose is None:
        motion, reason["tcp_motion_m"] = None, "previous_tcp_pose_missing"
    else:
        motion = math.sqrt(sum(
            (pose["position"][index] - prev_pose["position"][index]) ** 2
            for index in range(3)
        ))
        reason["tcp_motion_m"] = None

    track_id = _track(sampled.get("bar_observation"))
    prev_track_id = _track(previous.get("bar_observation")) if previous else None
    if track_id is not None and prev_track_id is not None:
        track_consistent = track_id == prev_track_id
    else:
        track_consistent = None

    bar = _bar(sampled.get("bar_observation"))
    attributable = bar is not None and not (
        prev_track_id is not None and prev_track_id != track_id
    )

    if bar is None:
        base = "bar_geometry_missing"
    elif not attributable:
        base = "bar_correspondence_unavailable"
    elif pose is None:
        base = "tcp_pose_missing"
    else:
        base = None

    along = None
    along_sigma = None
    perp = None
    perp_sigma = None
    axis_gap_dot = None
    offset_sigma = None
    tcp_sigma = _num(sampled.get("tcp_position_sigma_m"))

    if base is not None:
        reason["bar_offset_along_axis_m"] = base
        reason["bar_offset_along_axis_sigma_m"] = base
        reason["bar_offset_perp_axis_m"] = base
        reason["bar_offset_perp_axis_sigma_m"] = base
    else:
        delta = tuple(
            bar["center"][index] - pose["position"][index] for index in range(3)
        )
        axis = bar["axis"]
        y_axis = pose["y"]
        along = sum(delta[index] * axis[index] for index in range(3))
        axis_gap_dot = sum(axis[index] * y_axis[index] for index in range(3))
        if bar["center_sigma"] is None or tcp_sigma is None:
            offset_sigma = None
        else:
            offset_sigma = math.hypot(bar["center_sigma"], tcp_sigma)

        reason["bar_offset_along_axis_m"] = None
        if bar["center_sigma"] is None:
            reason["bar_offset_along_axis_sigma_m"] = "bar_geometry_uncertainty_missing"
        elif tcp_sigma is None:
            reason["bar_offset_along_axis_sigma_m"] = "tcp_position_uncertainty_missing"
        else:
            along_sigma = offset_sigma
            reason["bar_offset_along_axis_sigma_m"] = None

        if abs(axis_gap_dot) > BAR_AXIS_GAP_PARALLEL_LIMIT:
            reason["bar_offset_perp_axis_m"] = PARALLEL_REASON
            reason["bar_offset_perp_axis_sigma_m"] = PARALLEL_REASON
        else:
            perp = sum(delta[index] * y_axis[index] for index in range(3)) - along * axis_gap_dot
            reason["bar_offset_perp_axis_m"] = None
            if bar["center_sigma"] is None:
                reason["bar_offset_perp_axis_sigma_m"] = "bar_geometry_uncertainty_missing"
            elif tcp_sigma is None:
                reason["bar_offset_perp_axis_sigma_m"] = "tcp_position_uncertainty_missing"
            else:
                perp_sigma = offset_sigma
                reason["bar_offset_perp_axis_sigma_m"] = None

    escape_margin = None
    escape_ratio = None
    escape_margin_sigma = None
    escape_ratio_sigma = None

    if perp is None:
        escape_reason = reason["bar_offset_perp_axis_m"]
        reason["escape_margin_m"] = escape_reason
        reason["escape_ratio"] = escape_reason
        radial_reason = escape_reason
    else:
        escape_margin = 2.0 * bar["radius"] - abs(perp)
        escape_ratio = abs(perp) / bar["radius"]
        reason["escape_margin_m"] = None
        reason["escape_ratio"] = None
        if bar["center_sigma"] is None:
            radial_reason = "bar_geometry_uncertainty_missing"
        elif tcp_sigma is None:
            radial_reason = "tcp_position_uncertainty_missing"
        elif bar["radius_sigma"] is None:
            radial_reason = "bar_radius_uncertainty_missing"
        else:
            radial_reason = None

    if radial_reason is None:
        escape_margin_sigma = math.hypot(offset_sigma, 2.0 * bar["radius_sigma"])
        escape_ratio_sigma = _ratio_sigma(
            abs(perp), bar["radius"], offset_sigma, bar["radius_sigma"]
        )
    reason["escape_margin_sigma_m"] = radial_reason
    reason["escape_ratio_sigma"] = radial_reason

    commanded = _mapping(inputs.get("commanded_pad_aperture_rad"))
    commanded_a = _num(commanded.get("pad_a"))
    commanded_b = _num(commanded.get("pad_b"))
    reason["commanded_pad_a_rad"] = (
        None if commanded_a is not None else "commanded_aperture_missing"
    )
    reason["commanded_pad_b_rad"] = (
        None if commanded_b is not None else "commanded_aperture_missing"
    )

    sample_time = _num(sampled.get("timestamp_s"))
    bar_time = _num(sampled.get("bar_observation_time_s"))
    reason["sample_time_s"] = None if sample_time is not None else "timestamp_missing"
    if sample_time is None:
        bar_age, reason["bar_age_s"] = None, "timestamp_missing"
    elif bar_time is None:
        bar_age, reason["bar_age_s"] = None, "bar_time_missing"
    else:
        bar_age, reason["bar_age_s"] = sample_time - bar_time, None

    contact_a = _flag(sampled.get("pad_a_contact"))
    contact_b = _flag(sampled.get("pad_b_contact"))
    if angle_a is None or angle_b is None:
        basis = None
    elif (contact_a is not None and contact_b is not None
          and contact_a == (state_a == "obstructed")
          and contact_b == (state_b == "obstructed")):
        basis = "measured_contact"
    else:
        basis = "inferred_geometry"

    previous_both = prev_state_a == "obstructed" and prev_state_b == "obstructed"
    geometry_slide = (
        attributable
        and perp is not None
        and axis_gap_dot is not None
        and abs(axis_gap_dot) <= BAR_AXIS_GAP_PARALLEL_LIMIT
        and escape_ratio is not None
        and escape_ratio >= ESCAPE_RATIO_LIMIT
    )

    if angle_a is None or angle_b is None:
        state, state_reason = "unknown", "finger_telemetry_missing"
    elif obstructed == 0:
        if previous is not None and (
            prev_state_a == "obstructed" or prev_state_b == "obstructed"
        ):
            state = "escaped"
            state_reason = "no_pad_obstructed_after_prior_obstruction"
        else:
            state = "unloaded"
            state_reason = "no_pad_obstructed_without_prior_obstruction"
    elif obstructed == 1:
        if previous is not None and previous_both:
            state = "sliding"
            state_reason = "one_pad_stroke_end_after_both_obstructed"
        elif geometry_slide:
            state, state_reason = "sliding", "bar_axis_beyond_pad_face"
        else:
            state = "unknown"
            state_reason = "one_pad_obstructed_without_prior_engagement"
    else:
        if geometry_slide:
            state, state_reason = "sliding", "bar_axis_beyond_pad_face"
        elif (previous is not None
              and previous_both
              and motion is not None
              and motion >= SLIDING_TCP_MOTION_M
              and ((change_a is not None and change_a <= -SLIDING_APERTURE_EPS_RAD)
                   or (change_b is not None and change_b <= -SLIDING_APERTURE_EPS_RAD))):
            state = "sliding"
            state_reason = "aperture_narrowed_with_tcp_advance"
        else:
            state, state_reason = "engaged", "both_pads_obstructed"

    return {
        "state": state,
        "state_reason": state_reason,
        "basis": basis,
        "track_id": track_id,
        "track_consistent": track_consistent,
        "pad_a_aperture_rad": aperture_a,
        "pad_b_aperture_rad": aperture_b,
        "pad_a_state": state_a,
        "pad_b_state": state_b,
        "obstructed_pad_count": obstructed,
        "contact_pad_a": contact_a,
        "contact_pad_b": contact_b,
        "commanded_pad_a_rad": commanded_a,
        "commanded_pad_b_rad": commanded_b,
        "pad_a_aperture_change_rad": change_a,
        "pad_b_aperture_change_rad": change_b,
        "tcp_motion_m": motion,
        "aperture_margin_rad": margin_rad,
        "pad_a_gap_m": gap_a,
        "pad_b_gap_m": gap_b,
        "aperture_margin_m": margin_m,
        "bar_offset_along_axis_m": along,
        "bar_offset_along_axis_sigma_m": along_sigma,
        "bar_offset_perp_axis_m": perp,
        "bar_offset_perp_axis_sigma_m": perp_sigma,
        "escape_margin_m": escape_margin,
        "escape_margin_sigma_m": escape_margin_sigma,
        "escape_ratio": escape_ratio,
        "escape_ratio_sigma": escape_ratio_sigma,
        "bar_age_s": bar_age,
        "sample_time_s": sample_time,
        "unavailable_reason": {key: reason[key] for key in REASON_KEYS},
    }


# Host-generated deterministic comparison; scientific settings in critic.json.
from types import SimpleNamespace as _HostCase
from critic_math import compare_expected as _host_compare
from validation import validate_output as _host_validate_output
_HOST_OUTPUT_SCHEMA = {'normal': {'type': 'object', 'additionalProperties': False, 'required': ['state', 'state_reason', 'basis', 'track_id', 'track_consistent', 'pad_a_aperture_rad', 'pad_b_aperture_rad', 'pad_a_state', 'pad_b_state', 'obstructed_pad_count', 'contact_pad_a', 'contact_pad_b', 'commanded_pad_a_rad', 'commanded_pad_b_rad', 'pad_a_aperture_change_rad', 'pad_b_aperture_change_rad', 'tcp_motion_m', 'aperture_margin_rad', 'pad_a_gap_m', 'pad_b_gap_m', 'aperture_margin_m', 'bar_offset_along_axis_m', 'bar_offset_along_axis_sigma_m', 'bar_offset_perp_axis_m', 'bar_offset_perp_axis_sigma_m', 'escape_margin_m', 'escape_margin_sigma_m', 'escape_ratio', 'escape_ratio_sigma', 'bar_age_s', 'sample_time_s', 'unavailable_reason'], 'properties': {'state': {'enum': ['engaged', 'sliding', 'escaped', 'unloaded', 'unknown']}, 'state_reason': {'enum': ['both_pads_obstructed', 'aperture_narrowed_with_tcp_advance', 'bar_axis_beyond_pad_face', 'one_pad_stroke_end_after_both_obstructed', 'no_pad_obstructed_after_prior_obstruction', 'no_pad_obstructed_without_prior_obstruction', 'one_pad_obstructed_without_prior_engagement', 'finger_telemetry_missing', None]}, 'basis': {'enum': ['measured_contact', 'inferred_geometry', None]}, 'track_id': {'type': ['string', 'null']}, 'track_consistent': {'type': ['boolean', 'null']}, 'pad_a_aperture_rad': {'type': ['number', 'null']}, 'pad_b_aperture_rad': {'type': ['number', 'null']}, 'pad_a_state': {'enum': ['closed_limit', 'open_limit', 'obstructed', 'unknown']}, 'pad_b_state': {'enum': ['closed_limit', 'open_limit', 'obstructed', 'unknown']}, 'obstructed_pad_count': {'type': ['integer', 'null']}, 'contact_pad_a': {'type': ['boolean', 'null']}, 'contact_pad_b': {'type': ['boolean', 'null']}, 'commanded_pad_a_rad': {'type': ['number', 'null']}, 'commanded_pad_b_rad': {'type': ['number', 'null']}, 'pad_a_aperture_change_rad': {'type': ['number', 'null']}, 'pad_b_aperture_change_rad': {'type': ['number', 'null']}, 'tcp_motion_m': {'type': ['number', 'null']}, 'aperture_margin_rad': {'type': ['number', 'null']}, 'pad_a_gap_m': {'type': ['number', 'null']}, 'pad_b_gap_m': {'type': ['number', 'null']}, 'aperture_margin_m': {'type': ['number', 'null']}, 'bar_offset_along_axis_m': {'type': ['number', 'null']}, 'bar_offset_along_axis_sigma_m': {'type': ['number', 'null']}, 'bar_offset_perp_axis_m': {'type': ['number', 'null']}, 'bar_offset_perp_axis_sigma_m': {'type': ['number', 'null']}, 'escape_margin_m': {'type': ['number', 'null']}, 'escape_margin_sigma_m': {'type': ['number', 'null']}, 'escape_ratio': {'type': ['number', 'null']}, 'escape_ratio_sigma': {'type': ['number', 'null']}, 'bar_age_s': {'type': ['number', 'null']}, 'sample_time_s': {'type': ['number', 'null']}, 'unavailable_reason': {'type': 'object', 'additionalProperties': False, 'required': ['pad_a_aperture_rad', 'pad_b_aperture_rad', 'pad_a_gap_m', 'pad_b_gap_m', 'aperture_margin_rad', 'aperture_margin_m', 'pad_a_aperture_change_rad', 'pad_b_aperture_change_rad', 'tcp_motion_m', 'obstructed_pad_count', 'bar_offset_along_axis_m', 'bar_offset_along_axis_sigma_m', 'bar_offset_perp_axis_m', 'bar_offset_perp_axis_sigma_m', 'escape_margin_m', 'escape_margin_sigma_m', 'escape_ratio', 'escape_ratio_sigma', 'commanded_pad_a_rad', 'commanded_pad_b_rad', 'bar_age_s', 'sample_time_s'], 'properties': {'pad_a_aperture_rad': {'enum': ['finger_telemetry_missing', None]}, 'pad_b_aperture_rad': {'enum': ['finger_telemetry_missing', None]}, 'pad_a_gap_m': {'enum': ['finger_telemetry_missing', 'pad_gap_calibration_missing', None]}, 'pad_b_gap_m': {'enum': ['finger_telemetry_missing', 'pad_gap_calibration_missing', None]}, 'aperture_margin_rad': {'enum': ['finger_telemetry_missing', None]}, 'aperture_margin_m': {'enum': ['finger_telemetry_missing', 'pad_gap_calibration_missing', None]}, 'pad_a_aperture_change_rad': {'enum': ['finger_telemetry_missing', 'previous_finger_telemetry_missing', None]}, 'pad_b_aperture_change_rad': {'enum': ['finger_telemetry_missing', 'previous_finger_telemetry_missing', None]}, 'tcp_motion_m': {'enum': ['tcp_pose_missing', 'previous_tcp_pose_missing', None]}, 'obstructed_pad_count': {'enum': ['finger_telemetry_missing', None]}, 'bar_offset_along_axis_m': {'enum': ['bar_geometry_missing', 'bar_correspondence_unavailable', 'tcp_pose_missing', None]}, 'bar_offset_along_axis_sigma_m': {'enum': ['bar_geometry_missing', 'bar_correspondence_unavailable', 'tcp_pose_missing', 'bar_geometry_uncertainty_missing', 'tcp_position_uncertainty_missing', None]}, 'bar_offset_perp_axis_m': {'enum': ['bar_geometry_missing', 'bar_correspondence_unavailable', 'tcp_pose_missing', 'bar_axis_parallel_to_gap', None]}, 'bar_offset_perp_axis_sigma_m': {'enum': ['bar_geometry_missing', 'bar_correspondence_unavailable', 'tcp_pose_missing', 'bar_axis_parallel_to_gap', 'bar_geometry_uncertainty_missing', 'tcp_position_uncertainty_missing', None]}, 'escape_margin_m': {'enum': ['bar_geometry_missing', 'bar_correspondence_unavailable', 'tcp_pose_missing', 'bar_axis_parallel_to_gap', None]}, 'escape_margin_sigma_m': {'enum': ['bar_geometry_missing', 'bar_correspondence_unavailable', 'tcp_pose_missing', 'bar_axis_parallel_to_gap', 'bar_geometry_uncertainty_missing', 'tcp_position_uncertainty_missing', 'bar_radius_uncertainty_missing', None]}, 'escape_ratio': {'enum': ['bar_geometry_missing', 'bar_correspondence_unavailable', 'tcp_pose_missing', 'bar_axis_parallel_to_gap', None]}, 'escape_ratio_sigma': {'enum': ['bar_geometry_missing', 'bar_correspondence_unavailable', 'tcp_pose_missing', 'bar_axis_parallel_to_gap', 'bar_geometry_uncertainty_missing', 'tcp_position_uncertainty_missing', 'bar_radius_uncertainty_missing', None]}, 'commanded_pad_a_rad': {'enum': ['commanded_aperture_missing', None]}, 'commanded_pad_b_rad': {'enum': ['commanded_aperture_missing', None]}, 'bar_age_s': {'enum': ['timestamp_missing', 'bar_time_missing', None]}, 'sample_time_s': {'enum': ['timestamp_missing', None]}}}}}, 'rejection': None}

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
