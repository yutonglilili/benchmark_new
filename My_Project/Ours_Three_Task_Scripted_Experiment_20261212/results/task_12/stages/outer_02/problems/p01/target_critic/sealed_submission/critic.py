import math

import numpy as np

CLOSED_TOL_RAD = 0.001
OPEN_TOL_RAD = 0.0005
SLIDING_APERTURE_EPS_RAD = 0.0005
SLIDING_TCP_MOTION_M = 0.005
BAR_RADIUS_MIN_M = 0.001
BAR_RADIUS_MAX_M = 0.06


def classify_case(case, api):
    return {
        "evaluation_status": "quality",
        "reason": "independent pad apertures, aperture margin and change, grip-relative bar "
                  "displacement, TCP travel and the engaged/one_pad/sliding_out/empty/unknown "
                  "state derived only from the prepared public sample",
    }


def _inputs(case):
    if isinstance(case, dict):
        return case.get("inputs") or {}
    return getattr(case, "inputs", {}) or {}


def _num(value):
    if value is None or isinstance(value, (bool, np.bool_)):
        return None
    if isinstance(value, (int, float, np.integer, np.floating)):
        number = float(value)
        return number if math.isfinite(number) else None
    return None


def _vector(value, size):
    if value is None:
        return None
    try:
        array = np.asarray(value, dtype=float)
    except (TypeError, ValueError):
        return None
    if array.shape != (size,) or not np.isfinite(array).all():
        return None
    return np.array(array, dtype=float, copy=True)


def _quaternion(value):
    quat = _vector(value, 4)
    if quat is None:
        return None
    norm = float(np.linalg.norm(quat))
    if not math.isfinite(norm) or norm == 0.0:
        return None
    return quat / norm


def _bar(value):
    if not isinstance(value, dict):
        return None
    centre = _vector(value.get("center_m"), 3)
    axis = _vector(value.get("axis_unit"), 3)
    radius = _num(value.get("radius_m"))
    track = value.get("track_id")
    track = track if isinstance(track, str) and track else None
    valid = False
    if centre is not None and axis is not None and radius is not None:
        axis_norm = float(np.linalg.norm(axis))
        valid = (math.isfinite(axis_norm) and axis_norm > 0.0
                 and BAR_RADIUS_MIN_M <= radius <= BAR_RADIUS_MAX_M)
    return {"centre": centre, "axis": axis, "radius": radius, "track": track, "valid": valid}


def _sample(value):
    if not isinstance(value, dict):
        return None
    contact_a = value.get("pad_a_contact")
    contact_b = value.get("pad_b_contact")
    return {
        "a": _num(value.get("pad_a_angle_rad")),
        "b": _num(value.get("pad_b_angle_rad")),
        "ca": contact_a if isinstance(contact_a, (bool, np.bool_)) else None,
        "cb": contact_b if isinstance(contact_b, (bool, np.bool_)) else None,
        "tcp": _vector(value.get("tcp_position_m"), 3),
        "quat": _quaternion(value.get("tcp_quaternion_xyzw")),
        "time": _num(value.get("timestamp_s")),
        "bar": _bar(value.get("bar_observation")),
    }


def _rotate(quat, vector):
    u = quat[:3]
    w = float(quat[3])
    twist = 2.0 * np.cross(u, vector)
    return vector + w * twist + np.cross(u, twist)


def expected_output(case, api):
    data = _inputs(case)
    limits = data.get("pad_limits_rad") or {}
    closed = _num(limits.get("closed_rad"))
    opened = _num(limits.get("open_rad"))
    if closed is None or opened is None:
        raise ValueError("pad_limits_rad must declare finite closed_rad and open_rad")
    resolution = _num(limits.get("aperture_resolution_rad"))
    closed_tol = max(CLOSED_TOL_RAD, resolution if resolution is not None else 0.0)
    open_tol = max(OPEN_TOL_RAD, resolution if resolution is not None else 0.0)
    sampled = _sample(data.get("sampled"))
    if sampled is None:
        raise ValueError("sampled pad state is required")
    previous = _sample(data.get("previous"))
    calibration = data.get("pad_gap_calibration_m_per_rad")
    k_a = _num(calibration.get("pad_a")) if isinstance(calibration, dict) else None
    k_b = _num(calibration.get("pad_b")) if isinstance(calibration, dict) else None

    aperture_a = None if sampled["a"] is None else sampled["a"] - closed
    aperture_b = None if sampled["b"] is None else sampled["b"] - closed

    def interior(angle):
        return angle is not None and (closed + closed_tol) < angle < (opened - open_tol)

    interior_a = interior(sampled["a"])
    interior_b = interior(sampled["b"])
    if sampled["a"] is None or sampled["b"] is None:
        count = None
    else:
        count = int(interior_a) + int(interior_b)

    gap_a = None if (aperture_a is None or k_a is None) else aperture_a * k_a
    gap_b = None if (aperture_b is None or k_b is None) else aperture_b * k_b
    margin_rad = None if (aperture_a is None or aperture_b is None) else min(aperture_a, aperture_b)
    if aperture_a is None or aperture_b is None or k_a is None or k_b is None:
        margin_m = None
    else:
        margin_m = min(aperture_a * k_a, aperture_b * k_b)

    change_a = None
    change_b = None
    if aperture_a is not None and previous is not None and previous["a"] is not None:
        change_a = aperture_a - (previous["a"] - closed)
    if aperture_b is not None and previous is not None and previous["b"] is not None:
        change_b = aperture_b - (previous["b"] - closed)

    tcp_motion = None
    if sampled["tcp"] is not None and sampled["quat"] is not None:
        if previous is not None and previous["tcp"] is not None and previous["quat"] is not None:
            tcp_motion = float(np.linalg.norm(sampled["tcp"] - previous["tcp"]))

    bar_now = sampled["bar"]
    bar_prev = previous["bar"] if previous is not None else None
    into = None
    along = None
    if bar_now is None or not bar_now["valid"]:
        displacement_reason = "bar_geometry_missing"
    elif bar_prev is None or not bar_prev["valid"]:
        displacement_reason = "previous_bar_observation_missing"
    elif bar_now["track"] is None or bar_prev["track"] is None or bar_now["track"] != bar_prev["track"]:
        displacement_reason = "bar_correspondence_unavailable"
    elif sampled["tcp"] is None or sampled["quat"] is None:
        displacement_reason = "tcp_pose_missing"
    elif previous["tcp"] is None or previous["quat"] is None:
        displacement_reason = "previous_tcp_pose_missing"
    else:
        displacement_reason = None
        relative = ((bar_now["centre"] - bar_prev["centre"])
                    - (sampled["tcp"] - previous["tcp"]))
        into = float(np.dot(relative, _rotate(sampled["quat"], np.array([0.0, 1.0, 0.0]))))
        along = float(np.dot(relative, _rotate(sampled["quat"], np.array([1.0, 0.0, 0.0]))))

    engaged_prev = (previous is not None and interior(previous["a"]) and interior(previous["b"])
                    and previous["ca"] is True and previous["cb"] is True)
    aperture_drop = ((change_a is not None and change_a <= -SLIDING_APERTURE_EPS_RAD)
                     or (change_b is not None and change_b <= -SLIDING_APERTURE_EPS_RAD))
    slip = (engaged_prev and aperture_drop and tcp_motion is not None
            and tcp_motion >= SLIDING_TCP_MOTION_M and count is not None and count >= 1)
    contacting = int(bool(interior_a and sampled["ca"] is True)) \
        + int(bool(interior_b and sampled["cb"] is True))

    if sampled["a"] is None or sampled["b"] is None:
        classification, reason = "unknown", "finger_telemetry_missing"
    elif count == 0:
        classification, reason = "empty", None
    elif sampled["ca"] is None or sampled["cb"] is None:
        classification, reason = "unknown", "contact_telemetry_missing"
    elif bar_now is None or not bar_now["valid"]:
        classification, reason = "unknown", "bar_geometry_missing"
    elif count == 2 and sampled["ca"] is True and sampled["cb"] is True:
        classification, reason = "engaged", None
    elif slip:
        classification, reason = "sliding_out", None
    elif contacting == 1:
        classification, reason = "one_pad", None
    else:
        classification, reason = "empty", None

    reasons = {
        "pad_a_aperture_rad": None if aperture_a is not None else "finger_telemetry_missing",
        "pad_b_aperture_rad": None if aperture_b is not None else "finger_telemetry_missing",
        "pad_a_gap_m": None if gap_a is not None else (
            "finger_telemetry_missing" if aperture_a is None else "pad_gap_calibration_missing"),
        "pad_b_gap_m": None if gap_b is not None else (
            "finger_telemetry_missing" if aperture_b is None else "pad_gap_calibration_missing"),
        "aperture_margin_rad": None if margin_rad is not None else "finger_telemetry_missing",
        "aperture_margin_m": None if margin_m is not None else (
            "finger_telemetry_missing"
            if (aperture_a is None or aperture_b is None) else "pad_gap_calibration_missing"),
        "pad_a_aperture_change_rad": None if change_a is not None else (
            "finger_telemetry_missing" if aperture_a is None else "previous_finger_telemetry_missing"),
        "pad_b_aperture_change_rad": None if change_b is not None else (
            "finger_telemetry_missing" if aperture_b is None else "previous_finger_telemetry_missing"),
        "bar_displacement_into_gap_m": displacement_reason,
        "bar_displacement_along_gap_m": displacement_reason,
        "tcp_motion_m": None if tcp_motion is not None else (
            "tcp_pose_missing" if (sampled["tcp"] is None or sampled["quat"] is None)
            else "previous_tcp_pose_missing"),
        "obstructed_pad_count": None if count is not None else "finger_telemetry_missing",
        "sample_time_s": None if sampled["time"] is not None else "timestamp_missing",
    }

    return {
        "classification": classification,
        "classification_reason": reason,
        "pad_a_aperture_rad": aperture_a,
        "pad_b_aperture_rad": aperture_b,
        "pad_a_gap_m": gap_a,
        "pad_b_gap_m": gap_b,
        "aperture_margin_rad": margin_rad,
        "aperture_margin_m": margin_m,
        "bar_displacement_into_gap_m": into,
        "bar_displacement_along_gap_m": along,
        "tcp_motion_m": tcp_motion,
        "pad_a_aperture_change_rad": change_a,
        "pad_b_aperture_change_rad": change_b,
        "obstructed_pad_count": count,
        "sample_time_s": sampled["time"],
        "unavailable_reason": reasons,
    }


# Host-generated deterministic comparison; scientific settings in critic.json.
from types import SimpleNamespace as _HostCase
from critic_math import compare_expected as _host_compare
from validation import validate_output as _host_validate_output
_HOST_OUTPUT_SCHEMA = {'normal': {'type': 'object', 'additionalProperties': False, 'required': ['classification', 'classification_reason', 'pad_a_aperture_rad', 'pad_b_aperture_rad', 'pad_a_gap_m', 'pad_b_gap_m', 'aperture_margin_rad', 'aperture_margin_m', 'bar_displacement_into_gap_m', 'bar_displacement_along_gap_m', 'tcp_motion_m', 'pad_a_aperture_change_rad', 'pad_b_aperture_change_rad', 'obstructed_pad_count', 'sample_time_s', 'unavailable_reason'], 'properties': {'classification': {'enum': ['engaged', 'one_pad', 'sliding_out', 'empty', 'unknown']}, 'classification_reason': {'enum': ['finger_telemetry_missing', 'contact_telemetry_missing', 'bar_geometry_missing', None]}, 'pad_a_aperture_rad': {'type': ['number', 'null']}, 'pad_b_aperture_rad': {'type': ['number', 'null']}, 'pad_a_gap_m': {'type': ['number', 'null']}, 'pad_b_gap_m': {'type': ['number', 'null']}, 'aperture_margin_rad': {'type': ['number', 'null']}, 'aperture_margin_m': {'type': ['number', 'null']}, 'bar_displacement_into_gap_m': {'type': ['number', 'null']}, 'bar_displacement_along_gap_m': {'type': ['number', 'null']}, 'tcp_motion_m': {'type': ['number', 'null']}, 'pad_a_aperture_change_rad': {'type': ['number', 'null']}, 'pad_b_aperture_change_rad': {'type': ['number', 'null']}, 'obstructed_pad_count': {'type': ['integer', 'null']}, 'sample_time_s': {'type': ['number', 'null']}, 'unavailable_reason': {'type': 'object', 'additionalProperties': False, 'required': ['pad_a_aperture_rad', 'pad_b_aperture_rad', 'pad_a_gap_m', 'pad_b_gap_m', 'aperture_margin_rad', 'aperture_margin_m', 'pad_a_aperture_change_rad', 'pad_b_aperture_change_rad', 'bar_displacement_into_gap_m', 'bar_displacement_along_gap_m', 'tcp_motion_m', 'obstructed_pad_count', 'sample_time_s'], 'properties': {'pad_a_aperture_rad': {'enum': ['finger_telemetry_missing', None]}, 'pad_b_aperture_rad': {'enum': ['finger_telemetry_missing', None]}, 'pad_a_gap_m': {'enum': ['finger_telemetry_missing', 'pad_gap_calibration_missing', None]}, 'pad_b_gap_m': {'enum': ['finger_telemetry_missing', 'pad_gap_calibration_missing', None]}, 'aperture_margin_rad': {'enum': ['finger_telemetry_missing', None]}, 'aperture_margin_m': {'enum': ['finger_telemetry_missing', 'pad_gap_calibration_missing', None]}, 'pad_a_aperture_change_rad': {'enum': ['finger_telemetry_missing', 'previous_finger_telemetry_missing', None]}, 'pad_b_aperture_change_rad': {'enum': ['finger_telemetry_missing', 'previous_finger_telemetry_missing', None]}, 'bar_displacement_into_gap_m': {'enum': ['bar_geometry_missing', 'previous_bar_observation_missing', 'bar_correspondence_unavailable', 'tcp_pose_missing', 'previous_tcp_pose_missing', None]}, 'bar_displacement_along_gap_m': {'enum': ['bar_geometry_missing', 'previous_bar_observation_missing', 'bar_correspondence_unavailable', 'tcp_pose_missing', 'previous_tcp_pose_missing', None]}, 'tcp_motion_m': {'enum': ['tcp_pose_missing', 'previous_tcp_pose_missing', None]}, 'obstructed_pad_count': {'enum': ['finger_telemetry_missing', None]}, 'sample_time_s': {'enum': ['timestamp_missing', None]}}}}}, 'rejection': None}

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
