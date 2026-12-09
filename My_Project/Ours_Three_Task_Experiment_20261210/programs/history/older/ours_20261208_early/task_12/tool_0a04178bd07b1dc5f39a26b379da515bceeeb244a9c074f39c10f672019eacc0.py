"""Candidate 02 - numpy-vectorised, rule-table grip-and-pull audit.

The recorded 20D sample is decoded to a 1-D float64 numpy view; aperture
extremes, finiteness and the lift bound are reduced with numpy aggregates, and
the three-way pinch class is resolved by walking an ordered table of
(name, predicate) rules and taking the first match.  Thresholds, index slices
and limits live in one parameter mapping so the same data documents the frozen
contract.
"""

import numpy as np

PARAMETERS = {
    "closed_limit_rad": 0.006,
    "open_limit_rad": 0.0435,
    "contact_floor_rad": 0.003,
    "lift_lower_m": 0.0,
    "lift_upper_m": 0.46,
    "pull_stroke_m": 0.10,
    "joint_entries": 20,
    "lift_index": 3,
    "active_indices": (16, 17),
    "idle_indices": (18, 19),
    "operation": "get_current_joint_positions",
}

# Ordered rules: the first predicate that returns True wins.
STATE_RULES = (
    ("marginal", lambda hi, lo, p: hi >= p["open_limit_rad"]),
    ("empty", lambda hi, lo, p: hi < p["closed_limit_rad"]),
    ("marginal", lambda hi, lo, p: lo < p["contact_floor_rad"]),
    ("held", lambda hi, lo, p: True),
)

RECOMMENDATION_TABLE = {
    "held": "continue_pull",
    "marginal": "watch_and_continue",
    "empty": "release_and_reseat",
}


def _vector(value):
    """Decode the transported joint vector into a flat float64 numpy array."""
    if value is None:
        raise ValueError("InputUnavailable: joint_positions is null (no recorded sample)")
    if isinstance(value, dict):
        if not value.get("__ours_array__", True):
            raise ValueError("unsupported joint_positions container")
        items = value.get("items")
        if not isinstance(items, (list, tuple)):
            raise ValueError("InputUnavailable: joint_positions has no item sequence")
        array = np.asarray(items, dtype=np.float64)
    else:
        array = np.asarray(value, dtype=np.float64)
    if array.ndim == 0:
        raise ValueError("joint_positions must be a one-dimensional vector")
    return array.reshape(-1)


def _state(hi, lo, p):
    for state, predicate in STATE_RULES:
        if predicate(hi, lo, p):
            return state
    return "held"  # unreachable: the final rule is total


def run(inputs):
    if not isinstance(inputs, dict):
        raise ValueError("inputs must be a mapping")
    p = PARAMETERS
    if inputs.get("operation") != p["operation"]:
        raise ValueError("unsupported operation: %r" % (inputs.get("operation"),))

    vector = _vector(inputs.get("joint_positions"))
    if vector.size != p["joint_entries"]:
        raise ValueError(
            "InputUnavailable: expected %d joint entries, got %d"
            % (p["joint_entries"], vector.size)
        )
    finite_mask = np.isfinite(vector)
    if not bool(np.all(finite_mask)):
        raise ValueError("InputUnavailable: joint vector contains non-finite entries")

    active = vector[list(p["active_indices"])]
    idle = vector[list(p["idle_indices"])]
    hi = float(np.max(active))
    lo = float(np.min(active))
    state = _state(hi, lo, p)

    lift = float(vector[p["lift_index"]])
    remaining = float(p["lift_upper_m"] - lift)
    within = bool(np.logical_and(lift >= p["lift_lower_m"], lift <= p["lift_upper_m"]))
    stroke = bool(remaining >= p["pull_stroke_m"])

    return {
        "joint_count": int(vector.size),
        "active_fingers_rad": [float(active[0]), float(active[1])],
        "idle_fingers_rad": [float(idle[0]), float(idle[1])],
        "max_aperture_rad": hi,
        "min_aperture_rad": lo,
        "contact_margin_rad": float(lo - p["contact_floor_rad"]),
        "lift_joint_m": lift,
        "remaining_lift_m": remaining,
        "lift_within_limits": within,
        "pull_stroke_possible": stroke,
        "pinch_state": state,
        "recommendation": RECOMMENDATION_TABLE[state],
    }
