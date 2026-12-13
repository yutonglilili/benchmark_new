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
    return result if math.isfinite(result) else None


def _whole(value):
    if isinstance(value, bool) or value is None:
        return None
    try:
        result = int(value)
        restored = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(restored) or restored != float(result):
        return None
    return result


def _pose_xyz(value):
    if not isinstance(value, dict):
        return None
    raw_position = value.get("position_m")
    raw_quaternion = value.get("quaternion_xyzw")
    if not isinstance(raw_position, (list, tuple)) or len(raw_position) != 3:
        return None
    if not isinstance(raw_quaternion, (list, tuple)) or len(raw_quaternion) != 4:
        return None
    position = tuple(_finite(item) for item in raw_position)
    quaternion = tuple(_finite(item) for item in raw_quaternion)
    if any(item is None for item in position) or any(item is None for item in quaternion):
        return None
    return position


def _remaining_travel(joints, index, bounds):
    if not isinstance(joints, (list, tuple)):
        return None, "joint_state_unavailable"
    joint_index = _whole(index)
    if joint_index is None or joint_index < 0 or joint_index >= len(joints):
        return None, "joint_state_unavailable"
    position = _finite(joints[joint_index])
    if position is None:
        return None, "joint4_not_finite"
    high = None
    if isinstance(bounds, (list, tuple)) and len(bounds) == 2:
        high = _finite(bounds[1])
    if high is None:
        high = _HIGH_FALLBACK_M
    return high - position, None


def _verdict(remaining_m, required_m, rise_reason, tolerance_m):
    if remaining_m is None:
        return "unknown", "joint_state_unavailable"
    if required_m is None:
        if rise_reason == "grasp_pose_unavailable":
            return "unknown", "candidate_pose_unavailable"
        return "unknown", "current_tcp_unavailable"
    if required_m > remaining_m + tolerance_m:
        return "infeasible", "joint4_travel_exceeded"
    return "feasible", "none"


def _record(candidate, offset, remaining_m, travel_reason, tcp_xyz, lift_m, tolerance_m):
    if not isinstance(candidate, dict):
        candidate = {}
    index = _whole(candidate.get("candidate_index"))
    if index is None or index < 0:
        index = offset

    grasp_xyz = _pose_xyz(candidate.get("grasp"))
    pregrasp_xyz = _pose_xyz(candidate.get("pregrasp"))

    required_m = None
    rise_reason = None
    if grasp_xyz is None:
        rise_reason = "grasp_pose_unavailable"
    elif tcp_xyz is None:
        rise_reason = "current_tcp_unavailable"
    else:
        required_m = grasp_xyz[2] + lift_m - tcp_xyz[2]

    if pregrasp_xyz is None:
        standoff_m = None
        standoff_reason = "pregrasp_pose_unavailable"
    elif grasp_xyz is None:
        standoff_m = None
        standoff_reason = "grasp_pose_unavailable"
    else:
        standoff_m = math.sqrt(
            sum((grasp_xyz[i] - pregrasp_xyz[i]) ** 2 for i in range(3))
        )
        standoff_reason = None

    feasibility, binding = _verdict(remaining_m, required_m, rise_reason, tolerance_m)

    return {
        "candidate_index": index,
        "feasibility": feasibility,
        "binding_constraint": binding,
        "required_joint4_rise_m": required_m,
        "travel_remaining_m": remaining_m,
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

    remaining_m, travel_reason = _remaining_travel(
        data.get("joints_20d"), data.get("joint4_index"), data.get("joint4_bounds_m")
    )

    joint4_position = None
    joint4_reason = travel_reason
    joints = data.get("joints_20d")
    if isinstance(joints, (list, tuple)):
        joint_index = _whole(data.get("joint4_index"))
        if joint_index is not None and 0 <= joint_index < len(joints):
            joint4_position = _finite(joints[joint_index])
            if joint4_position is None:
                joint4_reason = "joint4_not_finite"
        else:
            joint4_reason = "joint_state_unavailable"
    else:
        joint4_reason = "joint_state_unavailable"

    tcp_xyz = _pose_xyz(data.get("current_tcp"))
    lift_m = _finite(data.get("postgrasp_lift_m"))
    if lift_m is None:
        lift_m = _LIFT_FALLBACK_M
    tolerance_m = _finite(data.get("joint4_margin_tolerance_m"))
    if tolerance_m is None:
        tolerance_m = _TOL_FALLBACK_M

    records = []
    feasible_indices = []
    for offset, candidate in enumerate(raw_candidates):
        record = _record(
            candidate, offset, remaining_m, travel_reason, tcp_xyz, lift_m, tolerance_m
        )
        records.append(record)
        if record["feasibility"] == "feasible":
            feasible_indices.append(record["candidate_index"])
    feasible_indices.sort()

    return {
        "candidates": records,
        "n_candidates": len(raw_candidates),
        "feasible_candidate_indices": feasible_indices,
        "evaluated_joint4_position_m": joint4_position,
        "unavailable_reason": {"evaluated_joint4_position_m": joint4_reason},
    }
