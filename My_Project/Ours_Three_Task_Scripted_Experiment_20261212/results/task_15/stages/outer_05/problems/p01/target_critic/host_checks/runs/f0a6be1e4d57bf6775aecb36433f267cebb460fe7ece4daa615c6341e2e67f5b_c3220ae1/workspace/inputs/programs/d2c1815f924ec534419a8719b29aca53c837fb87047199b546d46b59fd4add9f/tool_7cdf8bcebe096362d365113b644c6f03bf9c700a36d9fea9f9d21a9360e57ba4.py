import math

_HIGH_FALLBACK_M = 0.46
_LIFT_FALLBACK_M = 0.10
_TOL_FALLBACK_M = 1e-6
_PLAN_EFFORT_REASON = "no_public_plan_effort_model"


def _number(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(result):
        return None
    return result


def _as_index(value):
    if isinstance(value, bool) or value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number) or number != int(number):
        return None
    return int(number)


def _xyz(value):
    """World XYZ tuple for any pose object with a complete finite position."""
    if not isinstance(value, dict):
        return None
    raw = value.get("position_m")
    if not isinstance(raw, (list, tuple)) or len(raw) != 3:
        return None
    position = tuple(_number(item) for item in raw)
    if any(item is None for item in position):
        return None
    return position


class _Joint4Budget:
    """Measured joint4 prismatic position and free travel within the supplied bounds."""

    def __init__(self, joints, index, bounds):
        self.position_m = None
        self.remaining_m = None
        self.reason = "joint_state_unavailable"
        if not isinstance(joints, (list, tuple)):
            return
        joint_index = _as_index(index)
        if joint_index is None or joint_index < 0 or joint_index >= len(joints):
            return
        position = _number(joints[joint_index])
        if position is None:
            self.reason = "joint4_not_finite"
            return
        high = None
        if isinstance(bounds, (list, tuple)) and len(bounds) == 2:
            high = _number(bounds[1])
        if high is None:
            high = _HIGH_FALLBACK_M
        self.position_m = position
        self.remaining_m = high - position
        self.reason = None


def _evaluate(candidate, offset, budget, tcp_xyz, lift_m, tolerance):
    if not isinstance(candidate, dict):
        candidate = {}
    index = _as_index(candidate.get("candidate_index"))
    if index is None or index < 0:
        index = offset

    grasp_xyz = _xyz(candidate.get("grasp"))
    pregrasp_xyz = _xyz(candidate.get("pregrasp"))

    rise_m = None
    rise_reason = None
    if grasp_xyz is None:
        rise_reason = "grasp_pose_unavailable"
    elif tcp_xyz is None:
        rise_reason = "current_tcp_unavailable"
    else:
        rise_m = grasp_xyz[2] + lift_m - tcp_xyz[2]

    standoff_m = None
    standoff_reason = None
    if pregrasp_xyz is None:
        standoff_reason = "pregrasp_pose_unavailable"
    elif grasp_xyz is None:
        standoff_reason = "grasp_pose_unavailable"
    else:
        standoff_m = math.dist(grasp_xyz, pregrasp_xyz)

    remaining_m = budget.remaining_m
    if remaining_m is None:
        feasibility = "unknown"
        binding = "joint_state_unavailable"
    elif rise_m is None:
        feasibility = "unknown"
        binding = (
            "candidate_pose_unavailable"
            if rise_reason == "grasp_pose_unavailable"
            else "current_tcp_unavailable"
        )
    elif rise_m > remaining_m + tolerance:
        feasibility = "infeasible"
        binding = "joint4_travel_exceeded"
    else:
        feasibility = "feasible"
        binding = "none"

    return {
        "candidate_index": index,
        "feasibility": feasibility,
        "binding_constraint": binding,
        "required_joint4_rise_m": rise_m,
        "travel_remaining_m": remaining_m,
        "pregrasp_standoff_m": standoff_m,
        "estimated_pregrasp_plan_s": None,
        "unavailable_reason": {
            "required_joint4_rise_m": rise_reason,
            "travel_remaining_m": budget.reason,
            "pregrasp_standoff_m": standoff_reason,
            "estimated_pregrasp_plan_s": _PLAN_EFFORT_REASON,
        },
    }


def run(inputs):
    data = inputs if isinstance(inputs, dict) else {}
    raw_candidates = data.get("candidates")
    if not isinstance(raw_candidates, (list, tuple)):
        raw_candidates = []

    budget = _Joint4Budget(
        data.get("joints_20d"), data.get("joint4_index"), data.get("joint4_bounds_m")
    )
    tcp_xyz = _xyz(data.get("current_tcp"))
    lift_m = _number(data.get("postgrasp_lift_m"))
    if lift_m is None:
        lift_m = _LIFT_FALLBACK_M
    tolerance = _number(data.get("joint4_margin_tolerance_m"))
    if tolerance is None:
        tolerance = _TOL_FALLBACK_M

    records = []
    feasible = []
    for offset, candidate in enumerate(raw_candidates):
        record = _evaluate(candidate, offset, budget, tcp_xyz, lift_m, tolerance)
        records.append(record)
        if record["feasibility"] == "feasible":
            feasible.append(record["candidate_index"])
    feasible.sort()

    return {
        "candidates": records,
        "n_candidates": len(raw_candidates),
        "feasible_candidate_indices": feasible,
        "evaluated_joint4_position_m": budget.position_m,
        "unavailable_reason": {"evaluated_joint4_position_m": budget.reason},
    }
