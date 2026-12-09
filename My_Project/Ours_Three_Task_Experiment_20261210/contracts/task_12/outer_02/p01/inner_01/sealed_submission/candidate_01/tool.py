"""Pinch-commit decision from one recorded Lift2 close attempt.

Candidate 01 - enumerative decision table over per-pad contact classes.

Method
------
Each of the two measured left-gripper pad apertures (fixed-order 20D joint
state entries 16 and 17) is first mapped to one of three contact classes with
the caller's finger model:

    BELOW_OR_AT_FLOOR  aperture <= finger_contact_epsilon_rad   (not stopped)
    INSIDE_BAND        epsilon < aperture < finger_open_limit_rad (stopped)
    AT_OR_ABOVE_OPEN   aperture >= finger_open_limit_rad        (fully open)

The state of the PAIR is then read from a literal 3x3 lookup table indexed by
(left class, right class), which yields the pooled grip_state and the number of
pads stopped on an object (0, 1 or 2).  That table is the whole classification
rule: no order statistics, no arithmetic aggregation, no tolerance band.  The
strictness of the two frozen band boundaries lives in exactly one place, the
per-pad classifier, and every table entry is written out explicitly, so the
nine possible inputs are enumerable and auditable.

The consumer decision follows the frozen count table:

    stopped == 2 : a second 2x2 usability table, indexed by
                   (widest pad <= tight_pad_limit_rad,
                    |left - right| <= pad_span_tolerance_rad)
                   -> commit only for (True, True), otherwise reseat
    stopped == 1 : reseat (a pinch is present but only one pad reached the bar)
    stopped == 0 : abandon (nothing stopped, including the fully open pair)

Inclusive ``<=`` is used only where the frozen contract is inclusive (the two
caller-declared usability limits); the contact band edges stay strict.  The
recorded close/in-hand booleans are validated but never decide the label; the
in-hand report is believed unless it claims an object while fewer than two
pads stopped.

Uninterpretable telemetry (missing field, null / non-finite / wrong-length
joint state, bad aperture, non-positive or degenerate finger model, usability
limits outside their declared range, non-boolean report) is answered with the
declared rejection branch, which carries no label.

Pure function of the declared inputs: no robot call, no I/O, no randomness.
"""

import math

JOINT_COUNT = 20
LEFT_APERTURE_INDEX = 16
RIGHT_APERTURE_INDEX = 17

REQUIRED_FIELDS = (
    "joint_positions_20",
    "finger_contact_epsilon_rad",
    "finger_open_limit_rad",
    "tight_pad_limit_rad",
    "pad_span_tolerance_rad",
    "close_command_contact",
    "in_hand_reported",
)

# Per-pad contact classes (the three regions of the declared finger model).
BELOW_OR_AT_FLOOR = 0
INSIDE_BAND = 1
AT_OR_ABOVE_OPEN = 2

# Complete 3x3 table over (left class, right class) -> (grip_state, stopped pads).
PAIR_TABLE = {
    (BELOW_OR_AT_FLOOR, BELOW_OR_AT_FLOOR): ("empty", 0),
    (BELOW_OR_AT_FLOOR, INSIDE_BAND): ("unilateral", 1),
    (BELOW_OR_AT_FLOOR, AT_OR_ABOVE_OPEN): ("empty", 0),
    (INSIDE_BAND, BELOW_OR_AT_FLOOR): ("unilateral", 1),
    (INSIDE_BAND, INSIDE_BAND): ("bilateral", 2),
    (INSIDE_BAND, AT_OR_ABOVE_OPEN): ("unilateral", 1),
    (AT_OR_ABOVE_OPEN, BELOW_OR_AT_FLOOR): ("empty", 0),
    (AT_OR_ABOVE_OPEN, INSIDE_BAND): ("unilateral", 1),
    (AT_OR_ABOVE_OPEN, AT_OR_ABOVE_OPEN): ("open", 0),
}

# Complete 2x2 usability table over two stopped pads ->
# (widest pad within the tight limit, span within the tolerance) -> action.
USABILITY_TABLE = {
    (True, True): "commit",
    (True, False): "reseat",
    (False, True): "reseat",
    (False, False): "reseat",
}

ACTION_BY_STOPPED = {0: "abandon", 1: "reseat"}


def _reject(reason):
    return {"rejected": True, "reason": str(reason)}


def _number(value):
    """Finite float or None; booleans, text and non-numbers are unusable evidence."""
    if isinstance(value, (bool, str, bytes, bytearray)):
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(out):
        return None
    return out


def _flag(value):
    """Boolean report or None; Python/numpy bool and 0/1 ints are accepted."""
    if isinstance(value, bool):
        return value
    if type(value).__name__ == "bool_":
        return bool(value)
    if isinstance(value, int) and value in (0, 1):
        return bool(value)
    return None


def _sequence(value):
    """Fixed-order sequence or None (strings, mappings and sets are rejected)."""
    if isinstance(value, (str, bytes, bytearray, dict, set, frozenset)):
        return None
    if isinstance(value, (list, tuple)):
        return list(value)
    tolist = getattr(value, "tolist", None)
    if callable(tolist):
        try:
            data = tolist()
        except Exception:
            return None
        if isinstance(data, list):
            return data
    if hasattr(value, "__len__") and hasattr(value, "__getitem__"):
        try:
            return [value[index] for index in range(len(value))]
        except Exception:
            return None
    return None


def _pad_class(aperture, contact_floor, open_limit):
    """Three-way contact class of ONE pad under the declared finger model."""
    if aperture <= contact_floor:
        return BELOW_OR_AT_FLOOR
    if aperture < open_limit:
        return INSIDE_BAND
    return AT_OR_ABOVE_OPEN


def _validation_rules(inputs, model):
    """Ordered (ok, reason) rules; the first failing rule is the rejection."""
    for name in REQUIRED_FIELDS:
        if name not in inputs:
            return False, "missing required field: " + name
    contact_floor = model["contact_floor"]
    if contact_floor is None or contact_floor <= 0.0:
        return False, "finger_contact_epsilon_rad must be a finite positive number"
    open_limit = model["open_limit"]
    if open_limit is None or open_limit <= 0.0:
        return False, "finger_open_limit_rad must be a finite positive number"
    if not contact_floor < open_limit:
        return False, (
            "degenerate finger model: finger_contact_epsilon_rad is not strictly "
            "below finger_open_limit_rad, so no pad can be inside the contact band"
        )
    tight = model["tight"]
    if tight is None or tight <= 0.0:
        return False, "tight_pad_limit_rad must be a finite positive number"
    if not tight < open_limit:
        return False, (
            "tight_pad_limit_rad must be strictly below finger_open_limit_rad; the "
            "caller's tight-pad limit would otherwise admit a never-closed finger"
        )
    span = model["span"]
    if span is None or span <= 0.0:
        return False, "pad_span_tolerance_rad must be a finite positive number"
    if model["close_contact"] is None:
        return False, "close_command_contact must be a boolean report"
    if model["in_hand"] is None:
        return False, "in_hand_reported must be a boolean report"
    if model["joints"] is None:
        return False, (
            "joint_positions_20 is null or not a fixed-order sequence: no measured "
            "pad aperture is available"
        )
    if len(model["joints"]) != JOINT_COUNT:
        return False, (
            "joint_positions_20 must contain exactly %d entries, got %d"
            % (JOINT_COUNT, len(model["joints"]))
        )
    if model["left"] is None:
        return False, "entry 16 (left pad aperture) is not a finite number"
    if model["right"] is None:
        return False, "entry 17 (right pad aperture) is not a finite number"
    return True, ""


def run(inputs):
    if not isinstance(inputs, dict):
        return _reject("inputs must be a mapping of the seven declared fields")

    model = {
        "contact_floor": _number(inputs.get("finger_contact_epsilon_rad")),
        "open_limit": _number(inputs.get("finger_open_limit_rad")),
        "tight": _number(inputs.get("tight_pad_limit_rad")),
        "span": _number(inputs.get("pad_span_tolerance_rad")),
        "close_contact": _flag(inputs.get("close_command_contact")),
        "in_hand": _flag(inputs.get("in_hand_reported")),
        "joints": None,
        "left": None,
        "right": None,
    }
    joints = _sequence(inputs.get("joint_positions_20"))
    if joints is not None:
        model["joints"] = joints
        if len(joints) == JOINT_COUNT:
            model["left"] = _number(joints[LEFT_APERTURE_INDEX])
            model["right"] = _number(joints[RIGHT_APERTURE_INDEX])

    ok, reason = _validation_rules(inputs, model)
    if not ok:
        return _reject(reason)

    contact_floor = model["contact_floor"]
    open_limit = model["open_limit"]
    tight = model["tight"]
    span = model["span"]
    left = model["left"]
    right = model["right"]
    in_hand = model["in_hand"]

    left_class = _pad_class(left, contact_floor, open_limit)
    right_class = _pad_class(right, contact_floor, open_limit)
    grip_state, stopped = PAIR_TABLE[(left_class, right_class)]

    if stopped == 2:
        widest = left if left >= right else right
        asymmetric = abs(left - right)
        tight_ok = widest <= tight
        span_ok = asymmetric <= span
        action = USABILITY_TABLE[(tight_ok, span_ok)]
    else:
        action = ACTION_BY_STOPPED[stopped]

    # Independent re-count from the classes: the table entry must agree with the
    # number of pads the classifier put inside the band.
    recounted = int(left_class == INSIDE_BAND) + int(right_class == INSIDE_BAND)
    if recounted != stopped:
        return _reject(
            "internal inconsistency: pair table gave %d stopped pad(s), classifier "
            "counted %d" % (stopped, recounted)
        )

    # The recorded close result is context only; it never selects the label.
    _ = model["close_contact"]

    return {
        "action": action,
        "grip_state": grip_state,
        "pinch_sides": int(stopped),
        "pad_apertures_rad": [float(left), float(right)],
        "hand_report_trustworthy": bool((not in_hand) or stopped == 2),
    }
