import math

CLOSED_TOL_RAD = 0.001
OPEN_TOL_RAD = 0.0005
PUBLISHED_CLOSED_LIMIT_RAD = 0.0
PUBLISHED_OPEN_LIMIT_RAD = 0.044

_QUANTITIES = (
    ("left_pad_aperture_rad", "aperture"),
    ("right_pad_aperture_rad", "aperture"),
    ("left_pad_contact", "contact"),
    ("right_pad_contact", "contact"),
    ("finger_telemetry_resolution_rad", "resolution"),
    ("measurement_timestamp_s", "timestamp"),
)

_MISSING_REASON = {
    "aperture": "finger_telemetry_missing",
    "contact": "contact_telemetry_missing",
    "resolution": "resolution_not_declared",
    "timestamp": "timestamp_missing",
}


def _scalar(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    return number


def _flag(value):
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)) and value in (0, 1):
        return bool(value)
    return None


def _coerce(value, kind):
    if kind == "contact":
        return _flag(value)
    return _scalar(value)


def run(inputs):
    data = inputs if isinstance(inputs, dict) else {}

    measured = {}
    unavailable = {}
    for name, kind in _QUANTITIES:
        value = _coerce(data.get(name), kind)
        measured[name] = value
        unavailable[name] = None if value is not None else _MISSING_REASON[kind]

    closed_limit = _scalar(data.get("closed_limit_rad"))
    open_limit = _scalar(data.get("open_limit_rad"))
    if closed_limit is None:
        closed_limit = PUBLISHED_CLOSED_LIMIT_RAD
    if open_limit is None:
        open_limit = PUBLISHED_OPEN_LIMIT_RAD
    closed_edge = closed_limit + CLOSED_TOL_RAD
    open_edge = open_limit - OPEN_TOL_RAD

    left = measured["left_pad_aperture_rad"]
    right = measured["right_pad_aperture_rad"]
    contacts = (measured["left_pad_contact"], measured["right_pad_contact"])

    if left is None or right is None:
        classification = "unknown"
        unavailable["classification"] = "finger_telemetry_missing"
    else:
        obstructed = [closed_edge < angle < open_edge for angle in (left, right)]
        count = sum(1 for inside in obstructed if inside)
        if count == 0:
            classification = "empty"
        elif count == 1 or any(contact is False for contact in contacts):
            classification = "one_pad"
        else:
            classification = "held"
        unavailable["classification"] = None

    try:
        arm = int(data.get("arm", 0))
    except (TypeError, ValueError):
        arm = 0

    return {
        "arm": arm,
        "left_pad_aperture_rad": left,
        "right_pad_aperture_rad": right,
        "left_pad_contact": measured["left_pad_contact"],
        "right_pad_contact": measured["right_pad_contact"],
        "finger_telemetry_resolution_rad": measured["finger_telemetry_resolution_rad"],
        "classification": classification,
        "measurement_timestamp_s": measured["measurement_timestamp_s"],
        "unavailable_reason": unavailable,
    }
