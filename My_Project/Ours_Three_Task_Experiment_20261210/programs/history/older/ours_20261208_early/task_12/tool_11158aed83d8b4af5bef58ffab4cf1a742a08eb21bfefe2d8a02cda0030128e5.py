"""Candidate 02 - table-driven, numpy-reduced pinch classifier for p02.

Same frozen classifier as the contract, expressed as a data table of ordered
(name, predicate) rules evaluated by a single first-match loop over a numpy
view of the joint vector.  The reduction (finiteness check, aperture
max/min, lift bound) is done with numpy mask/aggregate operations instead of
element-wise Python branching.
"""

import numpy as np

PARAMETERS = {
    "closed_floor_rad": 0.006,
    "open_limit_rad": 0.0435,
    "contact_floor_rad": 0.003,
    "lift_min_m": 0.0,
    "lift_max_m": 0.46,
    "joint_entries": 20,
    "active_indices": (16, 17),
    "idle_indices": (18, 19),
    "lift_index": 3,
}

# Ordered rules: the first predicate that returns True wins.
STATE_RULES = (
    ("marginal", lambda hi, lo, p: hi >= p["open_limit_rad"]),
    ("empty", lambda hi, lo, p: hi < p["closed_floor_rad"]),
    ("marginal", lambda hi, lo, p: lo < p["contact_floor_rad"]),
    ("held", lambda hi, lo, p: True),
)

RECOMMENDATION_TABLE = {
    "held": "continue_pull",
    "marginal": "watch_and_continue",
    "empty": "release_and_reseat",
}


def _vector(value):
    """Return the joint vector as a 1-D float64 numpy array."""
    if value is None:
        raise ValueError("InputUnavailable: joint_positions is null (no recorded sample)")
    if isinstance(value, dict):
        if not value.get("__ours_array__", True):
            raise ValueError("unsupported joint_positions container")
        items = value.get("items")
        if not isinstance(items, (list, tuple)):
            raise ValueError("joint_positions container has no item sequence")
        array = np.asarray(items, dtype=np.float64)
    else:
        array = np.asarray(value, dtype=np.float64)
    if array.ndim == 0:
        raise ValueError("joint_positions must be a one-dimensional vector")
    return array.reshape(-1)


def _ordered_pair(active, p):
    """max/min aperture via numpy, returned as Python floats."""
    hi = float(np.max(active))
    lo = float(np.min(active))
    return hi, lo


def _state(hi, lo, p):
    for state, predicate in STATE_RULES:
        if predicate(hi, lo, p):
            return state
    return "held"  # unreachable: the last rule is total


def run(inputs):
    if not isinstance(inputs, dict):
        raise ValueError("inputs must be a mapping")
    if inputs.get("operation") != "get_current_joint_positions":
        raise ValueError("unsupported operation: %r" % (inputs.get("operation"),))

    p = PARAMETERS
    vector = _vector(inputs.get("joint_positions"))
    if vector.size != p["joint_entries"]:
        raise ValueError(
            "InputUnavailable: expected %d joint entries, got %d"
            % (p["joint_entries"], vector.size)
        )
    if not bool(np.all(np.isfinite(vector))):
        raise ValueError("InputUnavailable: joint vector contains non-finite entries")

    active_idx = list(p["active_indices"])
    idle_idx = list(p["idle_indices"])
    active = vector[active_idx]
    idle = vector[idle_idx]

    hi, lo = _ordered_pair(active, p)
    state = _state(hi, lo, p)
    lift = float(vector[p["lift_index"]])

    return {
        "joint_count": int(vector.size),
        "active_fingers_rad": [float(active[0]), float(active[1])],
        "idle_fingers_rad": [float(idle[0]), float(idle[1])],
        "max_aperture_rad": hi,
        "min_aperture_rad": lo,
        "contact_margin_rad": float(lo - p["contact_floor_rad"]),
        "lift_joint_m": lift,
        "lift_within_limits": bool(p["lift_min_m"] <= lift <= p["lift_max_m"]),
        "pinch_state": state,
        "recommendation": RECOMMENDATION_TABLE[state],
    }
