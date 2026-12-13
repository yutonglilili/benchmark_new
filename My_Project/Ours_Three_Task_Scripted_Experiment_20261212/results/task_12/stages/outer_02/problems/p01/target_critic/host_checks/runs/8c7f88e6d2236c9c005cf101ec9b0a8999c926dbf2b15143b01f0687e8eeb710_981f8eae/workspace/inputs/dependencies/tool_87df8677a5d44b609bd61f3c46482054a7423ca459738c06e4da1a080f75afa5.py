import math

CLOSED_TOL_RAD = 0.001
OPEN_TOL_RAD = 0.0005
PUBLISHED_CLOSED_LIMIT_RAD = 0.0
PUBLISHED_OPEN_LIMIT_RAD = 0.044


def _finite(value):
    """Return a finite float, or None when the value is not a measurement."""
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    return number


def _contact(value):
    """Return a measured boolean contact, or None when not measured."""
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        if value == 0:
            return False
        if value == 1:
            return True
    return None


def run(inputs):
    data = inputs if isinstance(inputs, dict) else {}

    closed_limit = _finite(data.get("closed_limit_rad"))
    if closed_limit is None:
        closed_limit = PUBLISHED_CLOSED_LIMIT_RAD
    open_limit = _finite(data.get("open_limit_rad"))
    if open_limit is None:
        open_limit = PUBLISHED_OPEN_LIMIT_RAD

    closed_edge = closed_limit + CLOSED_TOL_RAD
    open_edge = open_limit - OPEN_TOL_RAD

    left_angle = _finite(data.get("left_pad_angle_rad"))
    right_angle = _finite(data.get("right_pad_angle_rad"))
    left_contact = _contact(data.get("left_pad_contact"))
    right_contact = _contact(data.get("right_pad_contact"))
    resolution = _finite(data.get("finger_telemetry_resolution_rad"))
    timestamp = _finite(data.get("measurement_timestamp_s"))

    try:
        arm = int(data.get("arm", 0))
    except (TypeError, ValueError):
        arm = 0

    reasons = {
        "left_pad_aperture_rad": None if left_angle is not None else "finger_telemetry_missing",
        "right_pad_aperture_rad": None if right_angle is not None else "finger_telemetry_missing",
        "left_pad_contact": None if left_contact is not None else "contact_telemetry_missing",
        "right_pad_contact": None if right_contact is not None else "contact_telemetry_missing",
        "finger_telemetry_resolution_rad": None if resolution is not None else "resolution_not_declared",
        "measurement_timestamp_s": None if timestamp is not None else "timestamp_missing",
        "classification": None,
    }

    if left_angle is None or right_angle is None:
        classification = "unknown"
        reasons["classification"] = "finger_telemetry_missing"
    else:
        left_obstructed = closed_edge < left_angle < open_edge
        right_obstructed = closed_edge < right_angle < open_edge
        count = int(left_obstructed) + int(right_obstructed)
        if count == 0:
            classification = "empty"
        elif count == 1:
            classification = "one_pad"
        elif left_contact is False or right_contact is False:
            classification = "one_pad"
        else:
            classification = "held"

    return {
        "arm": arm,
        "left_pad_aperture_rad": left_angle,
        "right_pad_aperture_rad": right_angle,
        "left_pad_contact": left_contact,
        "right_pad_contact": right_contact,
        "finger_telemetry_resolution_rad": resolution,
        "classification": classification,
        "measurement_timestamp_s": timestamp,
        "unavailable_reason": reasons,
    }
