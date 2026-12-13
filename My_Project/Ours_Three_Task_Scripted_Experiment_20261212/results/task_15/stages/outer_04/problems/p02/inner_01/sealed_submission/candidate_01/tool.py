import math

_HIGH_FALLBACK_M = 0.46
_LIFT_FALLBACK_M = 0.10
_TOL_FALLBACK_M = 1e-6
_PLAN_EFFORT_REASON = "no_public_plan_effort_model"


def _finite(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(result):
        return None
    return result


def _index(value):
    if isinstance(value, bool) or value is None:
        return None
    try:
        result = int(value)
    except (TypeError, ValueError, OverflowError):
        return None
    try:
        restored = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(restored) or restored != float(result):
        return None
    return result


def _strict_position(value):
    """World XYZ of a pose only when position and XYZW quaternion are complete and finite."""
    if not isinstance(value, dict):
        return None
    position = value.get("position_m")
    quaternion = value.get("quaternion_xyzw")
    if not isinstance(position, (list, tuple)) or len(position) != 3:
        return None
    if not isinstance(quaternion, (list, tuple)) or len(quaternion) != 4:
        return None
    coords = [_finite(item) for item in position]
    quat = [_finite(item) for item in quaternion]
    if any(item is None for item in coords) or any(item is None for item in quat):
        return None
    return coords


def _joint4_position(data):
    joints = data.get("joints_20d")
    if not isinstance(joints, (list, tuple)):
        return None, "joint_state_unavailable"
    joint_index = _index(data.get("joint4_index"))
    if joint_index is None or joint_index < 0 or joint_index >= len(joints):
        return None, "joint_state_unavailable"
    position = _finite(joints[joint_index])
    if position is None:
        return None, "joint4_not_finite"
    return position, None


def _candidate_record(candidate, fallback_index, travel_m, travel_reason, tcp_position, lift_m, tol_m):
    if not isinstance(candidate, dict):
        candidate = {}
    index = _index(candidate.get("candidate_index"))
    if index is None or index < 0:
        index = fallback_index

    grasp_position = _strict_position(candidate.get("grasp"))
    pregrasp_position = _strict_position(candidate.get("pregrasp"))

    rise_m = None
    rise_reason = None
    if grasp_position is None:
        rise_reason = "grasp_pose_unavailable"
    elif tcp_position is None:
        rise_reason = "current_tcp_unavailable"
    else:
        rise_m = grasp_position[2] + lift_m - tcp_position[2]

    standoff_m = None
    standoff_reason = None
    if pregrasp_position is None:
        standoff_reason = "pregrasp_pose_unavailable"
    elif grasp_position is None:
        standoff_reason = "grasp_pose_unavailable"
    else:
        standoff_m = math.sqrt(
            (grasp_position[0] - pregrasp_position[0]) ** 2
            + (grasp_position[1] - pregrasp_position[1]) ** 2
            + (grasp_position[2] - pregrasp_position[2]) ** 2
        )

    if travel_m is None:
        feasibility = "unknown"
        binding = "joint_state_unavailable"
    elif rise_m is None:
        feasibility = "unknown"
        if rise_reason == "grasp_pose_unavailable":
            binding = "candidate_pose_unavailable"
        else:
            binding = "current_tcp_unavailable"
    elif rise_m > travel_m + tol_m:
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
        "travel_remaining_m": travel_m,
        "pregrasp_standoff_m": standoff_m,
        "estimated_pregrasp_plan_s": None,
        "unavailable_reason": {
            "required_joint4_rise_m": rise_reason,
            "travel_remaining_m": travel_reason,
            "pregrasp_standoff_m": standoff_reason,
            "estimated_pregrasp_plan_s": _PLAN_EFFORT_REASON,
        },
    }


def run(inputs):
    data = inputs if isinstance(inputs, dict) else {}
    raw_candidates = data.get("candidates")
    if not isinstance(raw_candidates, (list, tuple)):
        raw_candidates = []

    joint4_m, joint4_reason = _joint4_position(data)
    travel_m = None
    travel_reason = None
    if joint4_m is None:
        travel_reason = joint4_reason
    else:
        boundaries = data.get("joint4_bounds_m")
        high = None
        if isinstance(boundaries, (list, tuple)) and len(boundaries) == 2:
            high = _finite(boundaries[1])
        if high is None:
            high = _HIGH_FALLBACK_M
        travel_m = high - joint4_m

    tcp_position = _strict_position(data.get("current_tcp"))
    lift_m = _finite(data.get("postgrasp_lift_m"))
    if lift_m is None:
        lift_m = _LIFT_FALLBACK_M
    tol_m = _finite(data.get("joint4_margin_tolerance_m"))
    if tol_m is None:
        tol_m = _TOL_FALLBACK_M

    records = []
    feasible_indices = []
    for offset, candidate in enumerate(raw_candidates):
        record = _candidate_record(
            candidate, offset, travel_m, travel_reason, tcp_position, lift_m, tol_m
        )
        records.append(record)
        if record["feasibility"] == "feasible":
            feasible_indices.append(record["candidate_index"])

    feasible_indices.sort()
    return {
        "candidates": records,
        "n_candidates": len(raw_candidates),
        "feasible_candidate_indices": feasible_indices,
        "evaluated_joint4_position_m": joint4_m,
        "unavailable_reason": {"evaluated_joint4_position_m": joint4_reason},
    }
