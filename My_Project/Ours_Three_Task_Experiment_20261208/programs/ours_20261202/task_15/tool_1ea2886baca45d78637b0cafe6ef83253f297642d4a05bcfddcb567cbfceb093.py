"""OBB-informed docking pose that deliberately keeps the gate's measured anchor.

The observed OBB extent is used to *diagnose* the geometry of the capture:

* a small blob (horizontal extent <= 1.2 m) is the whole object, so the anchor
  is the object centre and the +Y standoff point is free space;
* a large blob (> 1.2 m) is a face or a big fixture (counter, cabinet side), so
  the anchor is a visible surface patch, and the +Y standoff point may still lie
  inside the observed axis-aligned footprint (``half_y > standoff``).  That is
  reported as ``goal_inside_observed_footprint`` so a caller can ask for a
  different approach side.

What it does *not* do is grow the standoff by the half extent.  The consumer
recomputes its desired base pose from the same measured anchor
(``anchor + (0, 0.44)``, heading back at the anchor with 0.35 rad slack), so
extent compensation is pure gate residual: ``standoff + half_y`` leaves the
0.25 m window as soon as ``half_y > 0.25``.  The amount that would have been
added is reported as ``rejected_extent_compensation_m``.

    goal = (anchor_x, anchor_y + 0.44)
    yaw  = atan2(anchor_y - goal_y, anchor_x - goal_x)   # = -pi/2

Returned keys: ``goal_pose_world_xyyaw`` (deliverable), ``standoff_m``,
``docking_regime``, ``observed_half_extent_m`` and diagnostics.
"""
import math

STANDOFF_M = 0.44
BLOB_EXTENT_SPLIT_M = 1.20
EXTENT_GAIN = 0.5
MAX_EXTENT_INPUT_M = 6.0
_ANCHOR_KEYS = ("object_center_world", "object_centre_world", "object_center",
                "centre", "center", "position_world")


def _number(value):
    """Finite float from a scalar-like value, else None."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (str, bytes)):
        try:
            value = float(value)
        except (TypeError, ValueError):
            return None
    if not isinstance(value, (int, float)):
        try:
            value = float(value)
        except (TypeError, ValueError):
            return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _vector(value, length):
    """Finite float list of exactly ``length`` entries, else None."""
    if value is None or isinstance(value, (str, bytes, dict)):
        return None
    try:
        items = list(value)
    except TypeError:
        return None
    if len(items) != length:
        return None
    numbers = [_number(item) for item in items]
    if any(number is None for number in numbers):
        return None
    return numbers


def _anchor(inputs):
    """Observed world-frame surface centre (x, y, z), else None."""
    if not isinstance(inputs, dict):
        return None
    for key in _ANCHOR_KEYS:
        vector = _vector(inputs.get(key), 3)
        if vector is not None:
            return vector
    return None


def _wrap(angle):
    """Angle wrapped to (-pi, pi]."""
    if not math.isfinite(angle):
        return -math.pi / 2.0
    return math.atan2(math.sin(angle), math.cos(angle))


def _halves(extent):
    """Half extents along the OBB axes, each capped to a sane length."""
    if extent is None:
        return None
    cap = MAX_EXTENT_INPUT_M / 2.0
    return [min(abs(value) / 2.0, cap) for value in extent]


def plan_docking_pose(inputs):
    """World-frame docking pose ``[x, y, yaw]`` plus planning diagnostics."""
    anchor = _anchor(inputs)
    extent = _vector(inputs.get("object_extent_m"), 3) if isinstance(inputs, dict) else None
    halves = _halves(extent)

    if anchor is None:
        return {
            "goal_pose_world_xyyaw": [0.0, STANDOFF_M, -math.pi / 2.0],
            "standoff_m": STANDOFF_M,
            "anchor_available": False,
            "status": "no finite observed world position in inputs",
        }

    goal_x = anchor[0]
    goal_y = anchor[1] + STANDOFF_M
    yaw = _wrap(math.atan2(anchor[1] - goal_y, anchor[0] - goal_x))

    output = {
        "goal_pose_world_xyyaw": [goal_x, goal_y, yaw],
        "standoff_m": math.hypot(anchor[0] - goal_x, anchor[1] - goal_y),
        "anchor_available": True,
        "docking_anchor_world_xy": [anchor[0], anchor[1]],
        "docking_regime": "unknown",
        "rejected_extent_compensation_m": 0.0,
        "goal_inside_observed_footprint": False,
    }
    if halves is not None:
        horizontal = max(halves[0], halves[1])
        output["observed_half_extent_m"] = halves
        output["observed_horizontal_extent_m"] = horizontal
        output["docking_regime"] = ("object-scale" if horizontal <= BLOB_EXTENT_SPLIT_M / 2.0
                                    else "fixture-scale")
        output["rejected_extent_compensation_m"] = EXTENT_GAIN * min(halves[1], STANDOFF_M)
        # Worst-case world-frame Y half thickness: the OBB axes are not observed,
        # so any axis rotation can project the largest half extent onto world Y.
        output["goal_inside_observed_footprint"] = bool(max(halves) > STANDOFF_M)
    name = inputs.get("object_name") if isinstance(inputs, dict) else None
    if isinstance(name, str) and name.strip():
        output["object_name"] = name.strip()
    return output


def run(inputs):
    """Plan one docking pose from one saved public entity observation."""
    return plan_docking_pose(inputs)
