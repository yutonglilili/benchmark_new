import math

CLOSED_TOL_RAD = 0.001
OPEN_TOL_RAD = 0.0005
PUBLISHED_CLOSED_LIMIT_RAD = 0.0
PUBLISHED_OPEN_LIMIT_RAD = 0.044


def _measurement(value):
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
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)) and value in (0, 1):
        return bool(value)
    return None


def _pad_state(angle, closed_edge, open_edge):
    if angle <= closed_edge:
        return "closed"
    if angle >= open_edge:
        return "open"
    return "obstructed"


def run(inputs):
    data = inputs if isinstance(inputs, dict) else {}

    declared_closed = _measurement(data.get("closed_limit_rad"))
    declared_open = _measurement(data.get("open_limit_rad"))
    closed_limit = PUBLISHED_CLOSED_LIMIT_RAD if declared_closed is None else declared_closed
    open_limit = PUBLISHED_OPEN_LIMIT_RAD if declared_open is None else declared_open

    closed_edge = closed_limit + CLOSED_TOL_RAD
    open_edge = open_limit - OPEN_TOL_RAD

    pads = []
    for side in ("left", "right"):
        angle = _measurement(data.get(side + "_pad_angle_rad"))
        pads.append({
            "side": side,
            "angle": angle,
            "contact": _contact(data.get(side + "_pad_contact")),
            "state": None if angle is None else _pad_state(angle, closed_edge, open_edge),
        })
    left_pad, right_pad = pads

    if left_pad["angle"] is None or right_pad["angle"] is None:
        classification = "unknown"
        classification_reason = "finger_telemetry_missing"
    else:
        obstructed_count = sum(1 for pad in pads if pad["state"] == "obstructed")
        absent_contact = any(pad["contact"] is False for pad in pads)
        if obstructed_count == 0:
            classification = "empty"
        elif obstructed_count == 1 or absent_contact:
            classification = "one_pad"
        else:
            classification = "held"
        classification_reason = None

    resolution = _measurement(data.get("finger_telemetry_resolution_rad"))
    timestamp = _measurement(data.get("measurement_timestamp_s"))

    unavailable = {
        "left_pad_aperture_rad": None if left_pad["angle"] is not None else "finger_telemetry_missing",
        "right_pad_aperture_rad": None if right_pad["angle"] is not None else "finger_telemetry_missing",
        "left_pad_contact": None if left_pad["contact"] is not None else "contact_telemetry_missing",
        "right_pad_contact": None if right_pad["contact"] is not None else "contact_telemetry_missing",
        "finger_telemetry_resolution_rad": None if resolution is not None else "resolution_not_declared",
        "measurement_timestamp_s": None if timestamp is not None else "timestamp_missing",
        "classification": classification_reason,
    }

    try:
        arm = int(data.get("arm", 0))
    except (TypeError, ValueError):
        arm = 0

    return {
        "arm": arm,
        "left_pad_aperture_rad": left_pad["angle"],
        "right_pad_aperture_rad": right_pad["angle"],
        "left_pad_contact": left_pad["contact"],
        "right_pad_contact": right_pad["contact"],
        "finger_telemetry_resolution_rad": resolution,
        "classification": classification,
        "measurement_timestamp_s": timestamp,
        "unavailable_reason": unavailable,
    }
