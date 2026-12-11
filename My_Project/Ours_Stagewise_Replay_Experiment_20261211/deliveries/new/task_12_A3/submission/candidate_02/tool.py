"""Graded pinch / articulated-motion estimator for one short public window.

candidate_02 - per-pad contact-evidence records and a decision table keyed by
counts of loaded / hard-stopped / parked pads, plus an error-propagated
uncertainty on the commanded displacement.

Contract read implemented here (metres, radians, world frame):

  input  : arm, aperture_start_rad[2], aperture_end_rad[2],
           aperture_start_gap, tcp_reference, motion_command, part_start,
           part_end.
  output : engagement, aperture_change_rad[2], commanded_displacement_m,
           commanded_displacement_uncertainty_m, achieved_displacement_m,
           displacement_ratio, joint_rotation_deg, hinge_radius_m,
           unavailable{...}; or a rejection with rejection_reason + detail.

Method: each pad is described by its own evidence record (state, signed
change, normalised press depth into the usable deflection band, and whether a
start deflection was released).  The grade is then read from a table indexed
by how many pads are loaded, how many sit on their hard stop, how many are
parked at the open limit and whether a start deflection was released.  The
table is a single decision rule keyed on public limits, so a window whose
command coincides with its reference pose is decided exactly like a window
whose command lands strictly inside it.  A pad parked at the open limit is
"no contact on this pad", never an unusable aperture reading.  Nothing is
fitted per seed and no call history is consulted.
"""

import math

# --- published mechanical / window constants -------------------------------
OPEN_LIMIT_RAD = 0.0435
CLOSED_LIMIT_RAD = 0.0015
APERTURE_MIN_RAD = -1.0e-4
APERTURE_MAX_RAD = 0.0500
BAND_RAD = OPEN_LIMIT_RAD - CLOSED_LIMIT_RAD

# Error model for the commanded displacement: each endpoint position is a
# measured/solved value with a per-axis sigma of 0.75 mm, and the Euclidean
# distance of two independent 3-vectors propagates to sqrt(2)*sigma.
ENDPOINT_SIGMA_M = 7.5e-4

PARKED = "parked_open"
STOPPED = "hard_stop"
LOADED = "loaded"

NAMED_ABSENCE = {
    "achieved_displacement_m":
        "no_post_window_tcp_sample: a single measured TCP pose has no travel",
    "displacement_ratio":
        "no_achieved_displacement: the ratio needs a measured travel",
    "joint_rotation_deg":
        "no_ordered_part_pair: no part estimate pair is ordered by this window",
    "hinge_radius_m":
        "not_identifiable: no hinge axis and handle displacement in one window",
    "commanded_displacement_m":
        "no_measured_reference_pose: the window carries no TCP position",
}


# --- parsing ---------------------------------------------------------------
def _num(value):
    if isinstance(value, bool):
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if math.isfinite(out) else None


def _pads(value):
    if value is None or isinstance(value, (str, bytes)):
        return None
    if isinstance(value, dict):
        left, right = _num(value.get("left")), _num(value.get("right"))
    else:
        try:
            items = list(value)
        except TypeError:
            return None
        if len(items) != 2:
            return None
        left, right = _num(items[0]), _num(items[1])
    if left is None or right is None:
        return None
    return [left, right]


def _xyz(block, key, size=3):
    if not isinstance(block, dict):
        return None
    raw = block.get(key)
    if raw is None or isinstance(raw, (str, bytes)):
        return None
    try:
        items = list(raw)
    except TypeError:
        return None
    if len(items) != size:
        return None
    values = [_num(item) for item in items]
    if any(item is None for item in values):
        return None
    return values


def _euclidean(p, q):
    return math.sqrt(sum((p[i] - q[i]) ** 2 for i in range(3)))


# --- per-pad evidence ------------------------------------------------------
def pad_record(start_reading, end_reading):
    """One pad's evidence record for this window."""
    if end_reading >= OPEN_LIMIT_RAD:
        state = PARKED
    elif end_reading <= CLOSED_LIMIT_RAD:
        state = STOPPED
    else:
        state = LOADED
    press = (OPEN_LIMIT_RAD - end_reading) / BAND_RAD
    press = min(1.0, max(0.0, press))
    was_loaded = CLOSED_LIMIT_RAD < start_reading < OPEN_LIMIT_RAD
    return {
        "state": state,
        "change_rad": float(end_reading - start_reading),
        "press_fraction": press,
        "was_loaded": was_loaded,
        "released": bool(was_loaded and state != LOADED),
    }


def decide(records):
    """Table over pad-evidence counts; returns grade or a rejection pair."""
    loaded = sum(1 for record in records if record["state"] == LOADED)
    stopped = sum(1 for record in records if record["state"] == STOPPED)
    parked = sum(1 for record in records if record["state"] == PARKED)
    released = any(record["released"] for record in records)

    table = {
        # both pads pressed by something between them
        (2, 0, 0): "engaged_on_part",
        # one pad carries the part, the other is parked open or on its stop
        (1, 1, 0): "one_pad_only",
        (1, 0, 1): "one_pad_only",
        # neither pad pressed: both on their hard stops -> closed on nothing
        (0, 2, 0): "empty_closed",
        # neither pad pressed: both parked open, a start deflection released
        (0, 0, 2): "slipping" if released else "no_pad_closure",
        # mixed park/stop pair with nothing pressed
        (0, 1, 1): "slipping" if released else "empty_closed",
    }
    key = (loaded, stopped, parked)
    verdict = table.get(key)
    if verdict is None:
        verdict = "slipping" if released else "empty_closed"
    if verdict == "no_pad_closure":
        return None, ("no_pad_closure",
                      "both pads still parked at the open limit under the "
                      "recorded command; neither was deflected at start")
    return verdict, None


def run(inputs):
    """Estimate graded engagement and measured part motion for one window."""
    data = inputs if isinstance(inputs, dict) else {}

    command = data.get("motion_command")
    command = command if isinstance(command, dict) else None
    target = _xyz(command, "target_position_world") if command else None
    if target is None:
        return {"rejection_reason": "no_commanded_motion",
                "detail": "no command target is attributable to this window"}

    start = _pads(data.get("aperture_start_rad"))
    end = _pads(data.get("aperture_end_rad"))
    if start is None or end is None:
        return {"rejection_reason": "aperture_out_of_range",
                "detail": "two finite pad readings are not present at both ends"}
    for reading in start + end:
        if reading < APERTURE_MIN_RAD or reading > APERTURE_MAX_RAD:
            return {"rejection_reason": "aperture_out_of_range",
                    "detail": ("pad reading %.6g rad is outside the joint "
                               "range [%.4g, %.4g]"
                               % (reading, APERTURE_MIN_RAD, APERTURE_MAX_RAD))}

    records = [pad_record(start[i], end[i]) for i in range(2)]

    grade, refusal = decide(records)
    if refusal is not None:
        return {"rejection_reason": refusal[0], "detail": refusal[1]}

    change = [records[0]["change_rad"], records[1]["change_rad"]]

    unavailable = {}
    pose = _xyz(data.get("tcp_reference"), "position_world")
    if pose is None:
        commanded = None
        uncertainty = None
        unavailable["commanded_displacement_m"] = NAMED_ABSENCE["commanded_displacement_m"]
    else:
        commanded = float(_euclidean(pose, target))
        uncertainty = float(math.sqrt(2.0) * ENDPOINT_SIGMA_M)

    unavailable["achieved_displacement_m"] = NAMED_ABSENCE["achieved_displacement_m"]
    unavailable["displacement_ratio"] = NAMED_ABSENCE["displacement_ratio"]
    unavailable["joint_rotation_deg"] = NAMED_ABSENCE["joint_rotation_deg"]
    unavailable["hinge_radius_m"] = NAMED_ABSENCE["hinge_radius_m"]

    return {
        "engagement": grade,
        "aperture_change_rad": change,
        "commanded_displacement_m": commanded,
        "commanded_displacement_uncertainty_m": uncertainty,
        "achieved_displacement_m": None,
        "displacement_ratio": None,
        "joint_rotation_deg": None,
        "hinge_radius_m": None,
        "unavailable": unavailable,
    }
