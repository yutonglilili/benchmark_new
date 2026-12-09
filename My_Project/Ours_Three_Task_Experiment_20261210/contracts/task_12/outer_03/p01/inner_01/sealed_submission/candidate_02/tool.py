"""Pinch decision + failure attribution from one recorded Lift2 close attempt.

Candidate 02 - signed-margin feasibility test plus an ordered rule table.

Method
------
The frozen decision is rewritten as a vector of CONTINUOUS SIGNED MARGINS, and
the labels are then read off the signs of that vector:

    band margins of one pad (positive = strictly inside the contact band)
        floor_L = left  - epsilon          open_L = open_limit - left
        floor_R = right - epsilon          open_R = open_limit - right

    usability margins of the pair (positive = admissible, zero = exactly on the
    caller's inclusive limit)
        tight = tight_pad_limit_rad - widest aperture
        span  = pad_span_tolerance_rad - |left - right|

A pad is "stopped" when both of its band margins are strictly positive, which is
the frozen strict band in margin form; the reported pad count is the number of
pads with that property.  The decision itself is an ordered tuple of guarded
rules evaluated first-match-wins (RULE_TABLE), with the "no evidence at all"
case as an explicit default, so the attribution is total by construction:

    commit            two stopped pads, tight >= 0, span >= 0        -> none
    wide_pair         two stopped pads, tight < 0                    -> rescope
    asymmetric_pair   two stopped pads, tight >= 0, span < 0
    unilateral_miss   exactly one stopped pad
    slipped_past      no stopped pad, both pads closed past the bar,
                      close command reported contact
    unattributed_contact
                      no stopped pad, at least one boolean report is True
    no_object         no stopped pad and no report (default rule)

The first-match order makes the pad-count rules dominant and the report-based
attributions strictly residual: a boolean report can never upgrade a held pad
pair to a commit, and a pad that never closed can never be counted as pinching.
The same margins also produce grip_state (bilateral / unilateral / open /
empty) and hand_report_trustworthy.

Validation collects every unusable field into one message list and rejects with
the joined text, so an uninterpretable telemetry set is reported as a declared
rejection that names all of its defects instead of leaking a partial label.

Pure function of the declared inputs: no robot call, no I/O, no randomness.
"""

import math
import numbers

JOINT_COUNT = 20
LEFT_APERTURE_INDEX = 16
RIGHT_APERTURE_INDEX = 17

FIELDS = (
    "joint_positions_20",
    "finger_contact_epsilon_rad",
    "finger_open_limit_rad",
    "tight_pad_limit_rad",
    "pad_span_tolerance_rad",
    "close_command_contact",
    "in_hand_reported",
)

_NON_SEQUENCE = (str, bytes, bytearray, dict, set, frozenset)


def _number(value):
    if isinstance(value, (bool, str, bytes, bytearray)):
        return None
    try:
        out = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return out if math.isfinite(out) else None


def _bool(value):
    if isinstance(value, bool):
        return value
    if type(value).__name__ in ("bool_", "bool"):
        try:
            return bool(value)
        except Exception:
            return None
    if isinstance(value, numbers.Integral):
        try:
            flagged = int(value)
        except (TypeError, ValueError, OverflowError):
            return None
        if flagged in (0, 1):
            return bool(flagged)
    return None


def _vector(value):
    if isinstance(value, _NON_SEQUENCE):
        return None
    if isinstance(value, (list, tuple)):
        return list(value)
    tolist = getattr(value, "tolist", None)
    if callable(tolist):
        try:
            data = tolist()
        except Exception:
            return None
        return data if isinstance(data, list) else None
    return None


def _margins(left, right, epsilon, open_limit, tight, span_tolerance):
    widest = left if left >= right else right
    gap = (left - right) if left >= right else (right - left)
    stopped_l = (left - epsilon) > 0.0 and (open_limit - left) > 0.0
    stopped_r = (right - epsilon) > 0.0 and (open_limit - right) > 0.0
    return {
        "floor_l": left - epsilon,
        "open_l": open_limit - left,
        "floor_r": right - epsilon,
        "open_r": open_limit - right,
        "tight": tight - widest,
        "span": span_tolerance - gap,
        "stopped": int(stopped_l) + int(stopped_r),
        "closed_l": left <= epsilon,
        "closed_r": right <= epsilon,
        "open_pair": (left >= open_limit) and (right >= open_limit),
    }


def _rule_two_stopped_tight(m, reports):
    return m["stopped"] == 2 and m["tight"] >= 0.0 and m["span"] >= 0.0


def _rule_two_stopped_wide(m, reports):
    return m["stopped"] == 2 and m["tight"] < 0.0


def _rule_two_stopped_asymmetric(m, reports):
    return m["stopped"] == 2


def _rule_one_stopped(m, reports):
    return m["stopped"] == 1


def _rule_slipped_past(m, reports):
    return (m["stopped"] == 0 and m["closed_l"] and m["closed_r"]
            and reports["close"])


def _rule_contact_reported(m, reports):
    return m["stopped"] == 0 and (reports["close"] or reports["in_hand"])


# Ordered guarded rule table, first match wins: (guard, action, attribution).
RULE_TABLE = (
    (_rule_two_stopped_tight, "commit", "none"),
    (_rule_two_stopped_wide, "reseat", "wide_pair"),
    (_rule_two_stopped_asymmetric, "reseat", "asymmetric_pair"),
    (_rule_one_stopped, "reseat", "unilateral_miss"),
    (_rule_slipped_past, "reseat", "slipped_past"),
    (_rule_contact_reported, "reseat", "unattributed_contact"),
)

DEFAULT_RULE = ("abandon", "no_object")


def _apply_rules(margins, reports):
    for guard, action, attribution in RULE_TABLE:
        if guard(margins, reports):
            return action, attribution
    return DEFAULT_RULE


def _grip_state(margins):
    stopped = margins["stopped"]
    if stopped == 2:
        return "bilateral"
    if stopped == 1:
        return "unilateral"
    if margins["open_pair"]:
        return "open"
    return "empty"


def _validate(inputs):
    """Return (values, errors).  Decision is only taken with an empty errors list."""
    errors = []
    values = {}
    if not isinstance(inputs, dict):
        return values, ["inputs must be a mapping of the seven declared fields"]
    for name in FIELDS:
        if name not in inputs:
            errors.append("missing required field: " + name)
    if errors:
        return values, errors

    epsilon = _number(inputs["finger_contact_epsilon_rad"])
    open_limit = _number(inputs["finger_open_limit_rad"])
    tight = _number(inputs["tight_pad_limit_rad"])
    span_tolerance = _number(inputs["pad_span_tolerance_rad"])

    if epsilon is None or epsilon <= 0.0:
        errors.append("finger_contact_epsilon_rad must be a finite positive number")
    if open_limit is None or open_limit <= 0.0:
        errors.append("finger_open_limit_rad must be a finite positive number")
    if (epsilon is not None and open_limit is not None
            and not epsilon < open_limit):
        errors.append("degenerate finger model: finger_contact_epsilon_rad is not "
                      "strictly below finger_open_limit_rad, so the contact band "
                      "is empty")
    if tight is None or tight <= 0.0:
        errors.append("tight_pad_limit_rad must be a finite positive number")
    elif open_limit is not None and not tight < open_limit:
        errors.append("tight_pad_limit_rad must be strictly below "
                      "finger_open_limit_rad, otherwise a never-closed pad could "
                      "be counted as pinching")
    if span_tolerance is None or span_tolerance <= 0.0:
        errors.append("pad_span_tolerance_rad must be a finite positive number")

    close_contact = _bool(inputs["close_command_contact"])
    if close_contact is None:
        errors.append("close_command_contact is not a boolean report")
    in_hand = _bool(inputs["in_hand_reported"])
    if in_hand is None:
        errors.append("in_hand_reported is not a boolean report")

    joints = _vector(inputs["joint_positions_20"])
    left = right = None
    if joints is None:
        errors.append("joint_positions_20 is null or not a fixed-order sequence: "
                      "no measured pad aperture is available")
    elif len(joints) != JOINT_COUNT:
        errors.append("joint_positions_20 must contain exactly %d entries, got %d"
                      % (JOINT_COUNT, len(joints)))
    else:
        left = _number(joints[LEFT_APERTURE_INDEX])
        if left is None:
            errors.append("entry 16 (left pad aperture) is not a finite number")
        right = _number(joints[RIGHT_APERTURE_INDEX])
        if right is None:
            errors.append("entry 17 (right pad aperture) is not a finite number")

    values.update({"left": left, "right": right, "epsilon": epsilon,
                   "open_limit": open_limit, "tight": tight,
                   "span": span_tolerance, "close": close_contact,
                   "in_hand": in_hand})
    return values, errors


def run(inputs):
    """Pure decision over one recorded close attempt (no robot call)."""
    values, errors = _validate(inputs)
    if errors:
        return {"rejected": True, "reason": "; ".join(errors)}

    left = values["left"]
    right = values["right"]
    margins = _margins(left, right, values["epsilon"], values["open_limit"],
                       values["tight"], values["span"])
    reports = {"close": bool(values["close"]), "in_hand": bool(values["in_hand"])}

    action, attribution = _apply_rules(margins, reports)
    grip_state = _grip_state(margins)
    trustworthy = not (reports["in_hand"] and margins["stopped"] == 0
                       and not reports["close"])

    return {
        "action": action,
        "grip_state": grip_state,
        "pinch_sides": int(margins["stopped"]),
        "pad_apertures_rad": [float(left), float(right)],
        "hand_report_trustworthy": bool(trustworthy),
        "failure_attribution": attribution,
    }
