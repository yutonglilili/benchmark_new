"""Critic for the Lift2 drawer pull-grasp reach decision (task_11/p01).

Functional question, independent of any candidate claim: does the returned branch
decide the pull-grasp frame by a real lift2.solve_ik measurement of the exact frame
it returns (or report a measured no-accept with a step sized against a window it
measured), inside the declared frame family and the declared per-step limits, so that
tool_inputs/consume_tool/tool_creep can seat at once or take one bounded base step?

The critic recomputes the declared frame family from the call inputs and re-measures
the candidate's own frame with the read-only historical lift2 IK reference.  It never
scores a candidate claim against another candidate claim and never replaces a missing
measurement with zero.
"""
import math

try:
    from critic_math import (finite_array, rotate_vector_xyzw, orientation_error_xyzw,
                             direction_error, score_result, effect_result)
except ImportError:  # pragma: no cover - package-relative import
    from .critic_math import (finite_array, rotate_vector_xyzw, orientation_error_xyzw,
                              direction_error, score_result, effect_result)

ACCEPT_ALIASES = {"accepted", "accept", "plan", "plans", "seat", "seated", "ok", "measured_accept"}
ADJUST_ALIASES = {"adjustment", "adjust", "step", "base_delta", "lift_delta", "creep"}
NO_ACCEPT_ALIASES = {"no_measured_accept", "no_accept", "noaccept", "no_measured_acceptance",
                     "rejected", "no_seat", "infeasible", "infeasible_in_neighbourhood"}
ERROR_ALIASES = {"error", "invalid", "invalid_input", "invalid_inputs", "rejected_input"}

# A real measurement names the solver: the recorded 'lift2.solve_ik@1' / '...:rejection'
# provenance, or the contract's own residual_source value 'solve_ik_measurement'.
REAL_SOURCE_PREFIXES = ("lift2.solve_ik", "solve_ik_measurement", "solve_ik", "ik_measurement")
MODEL_HINTS = ("model", "envelope", "prediction", "predicted", "fitted", "fit", "interpolat",
               "surrogate", "analytic", "kinematic_model")


# --------------------------------------------------------------------- helpers
def _case_inputs(case):
    inputs = getattr(case, "inputs", None)
    if inputs is None and isinstance(case, dict):
        inputs = case.get("inputs")
    return inputs if isinstance(inputs, dict) else {}


def _case_context(case):
    context = getattr(case, "context", None)
    if context is None and isinstance(case, dict):
        context = case.get("context")
    return context if isinstance(context, dict) else {}


def _params(api):
    value = getattr(api, "parameters", None)
    return value if isinstance(value, dict) else {}


def _family(api):
    params = _params(api)
    family = dict(params.get("frame_family") or {})
    family.setdefault("standoff_window_m", [0.415, 0.55])
    family.setdefault("min_standoff_m", 0.25)
    family.setdefault("seat_depths_m", [0.006, 0.016])
    family.setdefault("grip_offsets_m", [-0.018, 0.0, 0.018])
    family.setdefault("pitch_limit_rad", 0.5585)
    family.setdefault("roll_limit_rad", 0.3491)
    family.setdefault("joint4_limits_m", [0.0, 0.46])
    family.setdefault("max_forward_step_m", 0.07)
    family.setdefault("max_lateral_step_m", 0.05)
    family.setdefault("max_yaw_step_rad", 0.2)
    family.setdefault("max_joint4_step_m", 0.05)
    family.setdefault("pregrasp_distance_m", 0.06)
    family.setdefault("probe_budget", 12)
    family.setdefault("position_tolerance_m", 0.02)
    family.setdefault("orientation_tolerance_deg", 8.0)
    return family


def _num(value):
    if type(value) in (int, float) and math.isfinite(float(value)):
        return float(value)
    return None


def _int(value):
    if type(value) is int:
        return value
    if type(value) is float and math.isfinite(value) and float(value).is_integer():
        return int(value)
    return None


def _vec(value, size):
    try:
        return finite_array(value, (size,))
    except (ValueError, TypeError):
        return None


def _quat_axes(quaternion):
    """(approach, opening) from a w,x,y,z quaternion, or None when malformed."""
    quat = _vec(quaternion, 4)
    if quat is None:
        return None
    if float(abs(quat).max()) == 0.0:
        return None
    xyzw = [float(quat[1]), float(quat[2]), float(quat[3]), float(quat[0])]
    try:
        return (rotate_vector_xyzw(xyzw, [1.0, 0.0, 0.0]),
                rotate_vector_xyzw(xyzw, [0.0, 1.0, 0.0]))
    except (ValueError, TypeError):
        return None


def _near_candidate(value, candidates, tolerance):
    if value is None or not candidates:
        return False
    return any(abs(value - float(entry)) <= tolerance
               for entry in candidates if type(entry) in (int, float))


def _status(branch):
    raw = branch.get("status") if isinstance(branch, dict) else None
    text = str(raw or "").strip().lower().replace("-", "_").replace(" ", "_")
    if text in ACCEPT_ALIASES:
        return "accept"
    if text in ADJUST_ALIASES:
        return "adjustment"
    if text in NO_ACCEPT_ALIASES:
        return "no_accept"
    if text in ERROR_ALIASES:
        return "error"
    return "unknown"


def _named_text(branch):
    """Field/problem text an error branch attaches, including a nested error object."""
    parts = []
    error = branch.get("error") if isinstance(branch, dict) else None
    if isinstance(error, dict):
        parts.append(str(error.get("field") or ""))
        parts.append(str(error.get("message") or ""))
    elif isinstance(error, str):
        parts.append(error)
    parts.append(str(branch.get("field") or branch.get("field_name") or ""))
    parts.append(str(branch.get("reason") or branch.get("message") or ""))
    return " ".join(part for part in parts if part)


def _branch_of(output):
    if isinstance(output, dict):
        inner = output.get("normal")
        if isinstance(inner, dict) and "status" not in output and "rejection" in output:
            return inner
        return output
    return None


def _input_problem(inputs):
    """Name the declared input field that makes the call invalid, else None."""
    if not isinstance(inputs, dict) or not inputs:
        return "inputs"
    required = ("aim_world", "outward_normal_world", "pull_tangent_world",
                "handle_half_length_m", "base_pose", "preferred_arm", "probe_budget",
                "pregrasp_distance_m", "seat_depths_m", "grip_offsets_m",
                "pitch_limit_rad", "roll_limit_rad", "standoff_window_m",
                "min_standoff_m", "joint4_limits_m", "max_forward_step_m",
                "max_lateral_step_m", "max_yaw_step_rad", "max_joint4_step_m",
                "position_tolerance_m", "orientation_tolerance_deg")
    for key in required:
        if inputs.get(key) is None:
            return key
    for key, size in (("aim_world", 3), ("outward_normal_world", 3), ("pull_tangent_world", 3)):
        if _vec(inputs.get(key), size) is None:
            return key
    normal = _vec(inputs.get("outward_normal_world"), 3)
    tangent = _vec(inputs.get("pull_tangent_world"), 3)
    if float(abs(normal).max()) == 0.0:
        return "outward_normal_world"
    if float(abs(tangent).max()) == 0.0:
        return "pull_tangent_world"
    base = inputs.get("base_pose")
    if not isinstance(base, dict) or any(_num(base.get(key)) is None for key in ("x", "y", "yaw")):
        return "base_pose"
    if _num(inputs.get("handle_half_length_m")) is None or _num(inputs.get("handle_half_length_m")) <= 0:
        return "handle_half_length_m"
    if _int(inputs.get("preferred_arm")) is None or _int(inputs.get("preferred_arm")) < 0:
        return "preferred_arm"
    budget = _int(inputs.get("probe_budget"))
    if budget is None or budget < 1:
        return "probe_budget"
    if _num(inputs.get("pregrasp_distance_m")) is None or _num(inputs.get("pregrasp_distance_m")) <= 0:
        return "pregrasp_distance_m"
    for key in ("seat_depths_m", "grip_offsets_m"):
        values = inputs.get(key)
        if not isinstance(values, (list, tuple)) or not values or any(_num(entry) is None for entry in values):
            return key
    window = inputs.get("standoff_window_m")
    window = _vec(window, 2) if window is not None else None
    if window is None or not (0.0 <= float(window[0]) < float(window[1])):
        return "standoff_window_m"
    if _num(inputs.get("min_standoff_m")) is None or _num(inputs.get("min_standoff_m")) < 0:
        return "min_standoff_m"
    limits = inputs.get("joint4_limits_m")
    limits = _vec(limits, 2) if limits is not None else None
    if limits is None or not (float(limits[0]) < float(limits[1])):
        return "joint4_limits_m"
    for key in ("pitch_limit_rad", "roll_limit_rad", "max_forward_step_m", "max_lateral_step_m",
                "max_yaw_step_rad", "max_joint4_step_m", "position_tolerance_m",
                "orientation_tolerance_deg"):
        value = _num(inputs.get(key))
        if value is None or value <= 0:
            return key
    state = inputs.get("current_joint_state_20")
    if state is not None:
        joints = _vec(state, 20)
        if joints is None:
            return "current_joint_state_20"
        if not (float(limits[0]) <= float(joints[3]) <= float(limits[1])):
            return "current_joint_state_20"
    return None


def _standoff(inputs, seat):
    """Planar base-to-point standoff (m) declared as frame_parameters.standoff_m."""
    base = inputs.get("base_pose") or {}
    point = _vec(seat, 3)
    if point is None or _num(base.get("x")) is None or _num(base.get("y")) is None:
        return None
    return float(math.hypot(float(point[0]) - float(base["x"]), float(point[1]) - float(base["y"])))


def _standoff_now(inputs):
    return _standoff(inputs, inputs.get("aim_world"))


def _frame_parameters(node):
    if not isinstance(node, dict):
        return None
    frame = node.get("frame_parameters")
    if isinstance(frame, dict):
        return frame
    keys = ("arm", "standoff_m", "seat_depth_m", "pull_axis_offset_m",
            "approach_pitch_rad", "wrist_roll_rad", "joint4_m")
    if all(key in node for key in keys):
        return node
    return None


def _records(branch):
    """Every returned frame-like record, tagged by role."""
    records = []
    if not isinstance(branch, dict):
        return records

    def add(node, kind):
        if isinstance(node, dict):
            records.append((kind, node))

    plans = branch.get("plans")
    if isinstance(plans, list):
        for entry in plans[:8]:
            add(entry, "plan")
    for key in ("accepted_frame", "accepted", "frame", "target_frame", "plan", "goal", "seat"):
        add(branch.get(key), "plan")
    if _status(branch) == "accept":
        add(branch, "plan")
    add(branch.get("best_rejected_frame"), "contrast")
    add(branch.get("best_frame"), "contrast")
    probes = branch.get("probes")
    if isinstance(probes, list):
        for probe in probes[:32]:
            if not isinstance(probe, dict):
                continue
            node = dict(probe)
            if "requested_position_m" in node and "seat_position_m" not in node:
                node["seat_position_m"] = node["requested_position_m"]
            if "requested_quaternion_wxyz" in node and "tcp_quaternion_wxyz" not in node:
                node["tcp_quaternion_wxyz"] = node["requested_quaternion_wxyz"]
            add(node, "probe")
    return records


def _source_of(node):
    for key in ("residual_source", "source", "measurement_source", "provenance"):
        value = node.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def _is_real_source(text):
    """True only for provenance that names a real lift2.solve_ik measurement."""
    low = str(text).strip().lower()
    if not low or any(hint in low for hint in MODEL_HINTS):
        return False
    return any(low.startswith(prefix) for prefix in REAL_SOURCE_PREFIXES) or "solve_ik" in low


def _residual_pair(node):
    return (_num(node.get("position_residual_m")),
            _num(node.get("orientation_residual_deg")))


def _resolve(api, name):
    try:
        return api.resolve(name)
    except Exception:
        return None


# --------------------------------------------- branch usability (consumer-facing)
JOINT_TARGET_KEYS = ("joint_target_20", "joint_target", "joint_positions_20",
                     "target_joint_positions", "joint_positions", "positions")


def _joint_target(node):
    """The complete 20D joint target a plan entry hands to the consumer, or None."""
    if not isinstance(node, dict):
        return None
    for key in JOINT_TARGET_KEYS:
        values = _vec(node.get(key), 20)
        if values is not None:
            return values
    for value in node.values():
        if isinstance(value, (list, tuple)) and len(value) == 20:
            values = _vec(value, 20)
            if values is not None:
                return values
    return None


def _has_executable_plan(branch):
    """An accept branch is only usable when some plan entry has a frame and a 20D target."""
    for kind, node in _records(branch):
        if kind != "plan" or node is branch:
            continue
        if _joint_target(node) is not None:
            return True
    return False


def _has_delta(branch):
    """An adjustment branch is only usable when it carries a numeric step."""
    adjustment = branch.get("recommended_adjustment") if isinstance(branch, dict) else None
    if not isinstance(adjustment, dict):
        return False
    base_delta = adjustment.get("base_delta") if isinstance(adjustment.get("base_delta"), dict) else adjustment
    for key in ("forward_m", "lateral_m", "yaw_rad", "joint4_m"):
        if _num(base_delta.get(key)) is not None or _num(adjustment.get(key)) is not None:
            return True
    return False


def _has_measured_floor(branch):
    """A no-accept answer must carry a measured residual floor, directly or per probe."""
    floor = branch.get("residual_floor") if isinstance(branch, dict) else None
    if isinstance(floor, dict) and _num(floor.get("position_m", floor.get("position_residual_m"))) is not None:
        return True
    if _num(branch.get("best_position_residual_m")) is not None:
        return True
    probes = branch.get("probes") if isinstance(branch, dict) else None
    if isinstance(probes, list):
        for probe in probes:
            if isinstance(probe, dict) and _is_real_source(_source_of(probe)) and \
                    _residual_pair(probe)[0] is not None:
                return True
    return False


def _useless_branch(branch):
    """Name the reason a returned branch carries no consumer decision, or None."""
    status = _status(branch)
    if status == "unknown":
        return "undeclared_branch"
    if status == "error":
        return "error_branch_without_declared_invalid_input"
    if status == "accept" and not _has_executable_plan(branch):
        return "no_executable_plan"
    if status == "adjustment" and not _has_delta(branch):
        return "adjustment_without_delta"
    if status == "no_accept" and not _has_measured_floor(branch):
        return "no_measured_floor"
    return None


# ------------------------------------------------------- component 1: provenance
def _provenance(inputs, branch, api, family, params):
    violations = []
    status = _status(branch)
    probes = branch.get("probes") if isinstance(branch.get("probes"), list) else []
    measured = 0
    wellformed = 0
    for probe in probes:
        if not isinstance(probe, dict):
            violations.append("malformed_probe_record")
            continue
        position = _vec(probe.get("requested_position_m", probe.get("seat_position_m")), 3)
        quaternion = _vec(probe.get("requested_quaternion_wxyz",
                                    probe.get("tcp_quaternion_wxyz")), 4)
        if position is not None and quaternion is not None:
            wellformed += 1
        else:
            violations.append("malformed_probe_pose")
        source = _source_of(probe)
        real = _is_real_source(source)
        claimed = probe.get("measured") is True
        if claimed and real:
            measured += 1
        if claimed and not real:
            violations.append("modelled_probe_counted_as_measured")
        if probe.get("accepted") is True and not real:
            violations.append("accept_not_measured")
        error_text = probe.get("error_text")
        if probe.get("ok") is False:
            if claimed:
                violations.append("failed_probe_counted_as_measured")
            if real or _is_real_source(source):
                if not (isinstance(error_text, str) and error_text.strip()):
                    violations.append("failed_probe_without_error_text")
    accepted_records = [(kind, node) for kind, node in _records(branch)
                        if kind == "plan" and node is not branch]
    for kind, node in accepted_records:
        source = _source_of(node)
        claimed = _residual_pair(node)
        if source or claimed[0] is not None or claimed[1] is not None:
            if not _is_real_source(source):
                violations.append("accept_not_measured")
    constants = params.get("model_residual_constants") or {}
    position_constant = _num(constants.get("position_residual_m"))
    orientation_constant = _num(constants.get("orientation_residual_deg"))
    tolerance = _num(constants.get("constant_tolerance")) or 1e-6
    candidates = list(accepted_records)
    if branch.get("best_position_residual_m") is not None or \
            branch.get("best_orientation_residual_deg") is not None:
        candidates.append(("branch", branch))
    for _, node in candidates:
        position, orientation = _residual_pair(node)
        if (position is not None and orientation is not None and
                position_constant is not None and orientation_constant is not None and
                abs(position - position_constant) <= tolerance and
                abs(orientation - orientation_constant) <= tolerance):
            violations.append("model_constant_residual")
    used = _int(branch.get("probes_used"))
    budget = _int(inputs.get("probe_budget"))
    if used is not None and used != len(probes):
        violations.append("probe_accounting")
    if used is not None and budget is not None and used > budget:
        violations.append("probe_budget_exceeded")
    reported_measured = _int(branch.get("measured_probes"))
    if reported_measured is not None and reported_measured != measured:
        violations.append("measured_probe_count")
    if status in ("accept", "adjustment", "no_accept"):
        has_real_frame = any(_is_real_source(_source_of(node)) and
                             _residual_pair(node)[0] is not None
                             for _, node in accepted_records)
        if measured == 0 and not has_real_frame:
            violations.append("no_real_solver_probe")
    unique = sorted(set(violations))
    score = max(0.0, 1.0 - float(params.get("violation_step", 0.25)) * len(unique))
    measurements = {"measured_probes": float(measured),
                    "listed_probes": float(len(probes)),
                    "wellformed_probes": float(wellformed),
                    "provenance_defects": float(len(unique))}
    if probes:
        measurements["measured_probe_fraction"] = float(measured) / float(len(probes))
    return score, unique, measurements


# ------------------------------------------------------ component 2: conformity
def _conformity(inputs, branch, api, family, params):
    status = _status(branch)
    records = _records(branch)
    tolerance = _num(params.get("geometry_tolerance_m")) or 0.005
    family_tolerance = max(tolerance, 0.01)
    angle_tolerance = _num(params.get("angle_tolerance_rad")) or 0.0087
    window = family["standoff_window_m"]
    lo_eff = max(float(window[0]), float(family["min_standoff_m"]))
    hi = float(window[1])
    aim = _vec(inputs.get("aim_world"), 3)
    normal = _vec(inputs.get("outward_normal_world"), 3)
    tangent = _vec(inputs.get("pull_tangent_world"), 3)
    if aim is None or normal is None or tangent is None:
        return None, [], {}
    normal = normal / float(math.hypot(*normal))
    tangent = tangent / float(math.hypot(*tangent))
    violations = []
    checked = 0
    joint_targets = 0
    for kind, node in records:
        frame = _frame_parameters(node)
        if frame is None:
            # The accepted branch object itself carries the plan list, not a frame;
            # only an explicit plan/accepted record must supply frame parameters.
            if kind == "plan" and node is not branch:
                violations.append("frame_parameters_missing")
            continue
        checked += 1
        arm = _int(frame.get("arm"))
        standoff = _num(frame.get("standoff_m"))
        depth = _num(frame.get("seat_depth_m"))
        offset = _num(frame.get("pull_axis_offset_m"))
        pitch = _num(frame.get("approach_pitch_rad"))
        roll = _num(frame.get("wrist_roll_rad"))
        joint4 = _num(frame.get("joint4_m"))
        if None in (standoff, depth, offset, pitch, roll, joint4):
            violations.append("frame_parameters_incomplete")
            continue
        if not _near_candidate(depth, inputs.get("seat_depths_m"), family_tolerance):
            violations.append("seat_depth_outside_family")
        if not _near_candidate(offset, inputs.get("grip_offsets_m"), family_tolerance):
            violations.append("pull_axis_offset_outside_family")
        if abs(pitch) > float(family["pitch_limit_rad"]) + angle_tolerance or \
                abs(roll) > float(family["roll_limit_rad"]) + angle_tolerance:
            violations.append("pitch_roll_outside_limits")
        limits = family["joint4_limits_m"]
        if not (float(limits[0]) - tolerance <= joint4 <= float(limits[1]) + tolerance):
            violations.append("joint4_outside_limits")
        if standoff <= 0.0:
            violations.append("standoff_nonpositive")
        seat = _vec(node.get("seat_position_m"), 3)
        if seat is not None:
            planar = _standoff(inputs, seat)
            if planar is None or abs(planar - standoff) > tolerance:
                violations.append("standoff_mismatch")
            delta = seat - aim
            axial = float(delta @ normal)
            transverse = float(delta @ tangent)
            leftover = delta - axial * normal - transverse * tangent
            if abs(axial + depth) > family_tolerance:
                violations.append("seat_depth_mismatch")
            if abs(transverse - offset) > family_tolerance:
                violations.append("pull_axis_offset_mismatch")
            if float(math.hypot(*leftover)) > family_tolerance:
                violations.append("seat_off_declared_face")
            if kind == "plan":
                if planar is not None and planar > hi + tolerance:
                    violations.append("accept_outside_window")
                if planar is not None and planar < lo_eff - tolerance:
                    violations.append("accept_too_close")
        quaternion = node.get("tcp_quaternion_wxyz")
        axes = _quat_axes(quaternion)
        if quaternion is not None and axes is None:
            violations.append("malformed_quaternion")
        elif axes is not None:
            approach, opening = axes
            approach = approach / float(math.hypot(*approach))
            opening = opening / float(math.hypot(*opening))
            pitch_angle = math.acos(max(-1.0, min(1.0, float(approach @ (-normal)))))
            roll_angle = math.acos(max(-1.0, min(1.0, abs(float(opening @ tangent)))))
            if pitch_angle > float(family["pitch_limit_rad"]) + angle_tolerance:
                violations.append("approach_outside_pitch_family")
            if roll_angle > float(family["roll_limit_rad"]) + angle_tolerance:
                violations.append("opening_outside_roll_family")
            if float(approach @ normal) >= 0.0:
                violations.append("approach_points_away_from_face")
            pregrasp = _vec(node.get("pregrasp_position_m"), 3)
            if pregrasp is not None and seat is not None:
                expected = seat - approach * float(family["pregrasp_distance_m"])
                if float(math.hypot(*(pregrasp - expected))) > family_tolerance:
                    violations.append("pregrasp_mismatch")
            target = _joint_target(node)
            if target is not None:
                joint_targets += 1
                values = _vec(target, 20)
                if values is None:
                    violations.append("joint_target_invalid")
                else:
                    if not (float(limits[0]) - tolerance <= float(values[3]) <= float(limits[1]) + tolerance):
                        violations.append("joint_target_joint4_outside_limits")
                    if abs(float(values[3]) - joint4) > tolerance:
                        violations.append("joint_target_joint4_mismatch")
        if arm is not None and _int(inputs.get("preferred_arm")) is not None:
            if arm != _int(inputs.get("preferred_arm")):
                violations.append("arm_differs_from_declared")
    if checked == 0 and status == "accept":
        violations.append("missing_frame")
    unique = sorted(set(violations))
    if checked == 0 and status != "accept":
        return None, [], {"frames_checked": 0.0}
    score = max(0.0, 1.0 - float(params.get("violation_step", 0.25)) * len(unique))
    return score, unique, {"frames_checked": float(checked),
                           "joint_targets_checked": float(joint_targets),
                           "conformity_defects": float(len(unique))}


# ------------------------------------------------------------ component 3: step
def _required_forward(inputs, family, target):
    standoff = _standoff_now(inputs)
    if standoff is None:
        return None
    window = family["standoff_window_m"]
    lo_eff = max(float(window[0]), float(family["min_standoff_m"]))
    hi = float(window[1])
    if standoff > hi:
        return standoff - float(target)
    if standoff < lo_eff:
        return standoff - float(target)
    return 0.0


def _step(inputs, branch, api, family, params):
    status = _status(branch)
    tolerance = max(_num(params.get("geometry_tolerance_m")) or 0.005, 0.01)
    step_limit = float(family["max_forward_step_m"])
    window = family["standoff_window_m"]
    lo_eff = max(float(window[0]), float(family["min_standoff_m"]))
    hi = float(window[1])
    standoff = _standoff_now(inputs)
    adjustment = branch.get("recommended_adjustment")
    if not isinstance(adjustment, dict):
        if status == "adjustment":
            return max(0.0, 1.0 - float(params.get("violation_step", 0.25))), \
                ["adjustment_without_step"], {"step_defects": 1.0}
        if status == "no_accept" and standoff is not None and standoff > hi + tolerance:
            need = _required_forward(inputs, family, hi)
            if need is not None and 0.0 < need <= step_limit + tolerance:
                return max(0.0, 1.0 - float(params.get("violation_step", 0.25))), \
                    ["reachable_window_not_stepped"], {"step_defects": 1.0}
        return None, [], {}
    kind = str(adjustment.get("kind") or ("lift_delta" if "joint4_m" in adjustment else "base_delta"))
    base_delta = adjustment.get("base_delta") if isinstance(adjustment.get("base_delta"), dict) else adjustment
    forward = _num(base_delta.get("forward_m"))
    lateral = _num(base_delta.get("lateral_m"))
    yaw = _num(base_delta.get("yaw_rad"))
    lift = _num(adjustment.get("joint4_m", base_delta.get("joint4_m")))
    violations = []
    if kind.startswith("lift") or (forward is None and lift is not None):
        if lift is None:
            violations.append("step_without_delta")
        elif abs(lift) > float(family["max_joint4_step_m"]) + 1e-9:
            violations.append("lift_step_exceeds_limit")
        unique = sorted(set(violations))
        score = None if not unique else max(0.0, 1.0 - float(params.get("violation_step", 0.25)) * len(unique))
        return score, unique, {"step_defects": float(len(unique))}
    if forward is None:
        violations.append("step_without_delta")
        forward = 0.0
    if lateral is not None and abs(lateral) > float(family["max_lateral_step_m"]) + 1e-9:
        violations.append("lateral_step_exceeds_limit")
    if yaw is not None and abs(yaw) > float(family["max_yaw_step_rad"]) + 1e-9:
        violations.append("yaw_step_exceeds_limit")
    if abs(forward) > step_limit + 1e-9:
        violations.append("forward_step_exceeds_limit")
    target = None
    for key in ("accepted_standoff_m", "target_standoff_m"):
        if _num(branch.get(key)) is not None:
            target = _num(branch.get(key))
            break
    if target is None:
        for key in ("accepted_standoff_m", "target_standoff_m"):
            if _num(adjustment.get(key)) is not None:
                target = _num(adjustment.get(key))
                break
    if target is not None and not (lo_eff - tolerance <= target <= hi + tolerance):
        violations.append("step_target_outside_window")
        target = None
    named_target = hi if target is None else float(target)
    need = _required_forward(inputs, family, named_target)
    steps_needed = None
    further = branch.get("further_steps")
    if further is None:
        further = adjustment.get("further_steps")
    reported_steps = _int(branch.get("steps_needed"))
    if reported_steps is None:
        reported_steps = _int(adjustment.get("steps_needed"))
    if need is None:
        unique = sorted(set(violations))
        score = max(0.0, 1.0 - float(params.get("violation_step", 0.25)) * len(unique))
        return score, unique, {"step_defects": float(len(unique))}
    if abs(need) <= tolerance:
        if abs(forward) > 0.01 or (yaw is not None and abs(yaw) > 0.02):
            violations.append("step_inside_window")
    else:
        if need > 0.0:
            if forward <= 0.0 and abs(forward) > tolerance:
                violations.append("step_opposite_to_window")
            expected = min(abs(need), step_limit)
            if abs(abs(forward) - expected) > max(tolerance, 0.01):
                violations.append("step_not_sized_to_window")
            steps_needed = max(1, int(math.ceil(abs(need) / step_limit - 1e-9)))
        else:
            expected = -min(abs(need), step_limit)
            if abs(forward - expected) > max(tolerance, 0.01):
                violations.append("step_not_sized_to_window")
            steps_needed = max(1, int(math.ceil(abs(need) / step_limit - 1e-9)))
        missing = _num(branch.get("missing_standoff_m"))
        if missing is None:
            missing = _num(adjustment.get("missing_standoff_m"))
        if missing is None:
            if further is True or (steps_needed is not None and steps_needed > 1):
                violations.append("missing_standoff_unreported")
        elif abs(missing - abs(need)) > max(tolerance, 0.01):
            violations.append("missing_standoff_mismatch")
        if steps_needed is not None:
            if reported_steps is None:
                if further is True or steps_needed > 1:
                    violations.append("steps_needed_unreported")
            elif reported_steps != steps_needed:
                violations.append("steps_needed_mismatch")
            if further is not None and bool(further) != (steps_needed > 1):
                violations.append("further_steps_mismatch")
            if further is False and abs(need) > step_limit + tolerance:
                violations.append("one_step_claim_unreachable")
    unique = sorted(set(violations))
    score = max(0.0, 1.0 - float(params.get("violation_step", 0.25)) * len(unique))
    return score, unique, {"forward_step_m": float(forward),
                           "required_forward_m": float(abs(need)),
                           "steps_needed": float(steps_needed if steps_needed is not None else 0.0),
                           "step_defects": float(len(unique))}


# --------------------------------------------------- component 4: independent IK
def _best_test_frame(inputs, branch):
    """The exact frame whose residual the branch claims, with its arm and quaternion."""
    status = _status(branch)
    plans = []
    for kind, node in _records(branch):
        if kind != "plan":
            continue
        if node is branch and "plans" in branch:
            continue
        plans.append(node)
    if plans and status == "accept":
        for node in plans:
            position = _vec(node.get("seat_position_m"), 3)
            quaternion = _vec(node.get("tcp_quaternion_wxyz"), 4)
            if position is not None and quaternion is not None:
                frame = _frame_parameters(node) or {}
                arm = _int(frame.get("arm"))
                if arm is None:
                    arm = _int(inputs.get("preferred_arm"))
                return node, position, quaternion, arm, _residual_pair(node)
    probes = [node for kind, node in _records(branch) if kind == "probe"]
    ranked = []
    for node in probes:
        position = _vec(node.get("requested_position_m", node.get("seat_position_m")), 3)
        quaternion = _vec(node.get("requested_quaternion_wxyz", node.get("tcp_quaternion_wxyz")), 4)
        if position is None or quaternion is None:
            continue
        residuals = _residual_pair(node)
        rank = residuals[0] if residuals[0] is not None else float("inf")
        ranked.append((rank, node, position, quaternion, residuals))
    if not ranked:
        return None
    ranked.sort(key=lambda row: row[0])
    _, node, position, quaternion, residuals = ranked[0]
    frame = _frame_parameters(node) or {}
    arm = _int(frame.get("arm"))
    if arm is None:
        arm = _int(inputs.get("preferred_arm"))
    return node, position, quaternion, arm, residuals


def _independent_ik(inputs, branch, api, family, params):
    status = _status(branch)
    resolved = _resolve(api, params.get("ik_reference_name", "ik_reference"))
    if resolved is None or not getattr(resolved, "available", False):
        return None, [], {}
    test = _best_test_frame(inputs, branch)
    if test is None:
        return None, [], {}
    node, position, quaternion, arm, claimed = test
    if arm is None:
        return None, [], {}
    pose = {"position_world": [float(value) for value in position],
            "quaternion_wxyz_world": [float(value) for value in quaternion]}
    try:
        result = api.evaluate_ik(params.get("ik_reference_name", "ik_reference"),
                                 pose, int(arm), False)
    except Exception as exc:  # reference/model failure is not a candidate defect
        return None, [], {"independent_ik_error": 0.0,
                          "independent_ik_status": -1.0}
    if not isinstance(result, dict):
        return None, [], {}
    verdict = str(result.get("status") or "").upper()
    position_error = _num(result.get("position_error_m"))
    orientation_error = _num(result.get("orientation_error_rad"))
    measurements = {"independent_ik_status": 1.0 if verdict == "FOUND" else
                    (0.0 if verdict == "NOT_FOUND" else -1.0)}
    if verdict != "FOUND" or position_error is None or orientation_error is None:
        return None, [], measurements
    orientation_deg = math.degrees(orientation_error)
    position_tolerance = float(family["position_tolerance_m"])
    orientation_tolerance = float(family["orientation_tolerance_deg"])
    factor = _num(params.get("residual_agreement_factor")) or 2.0
    measurements.update({"independent_position_residual_m": position_error,
                         "independent_orientation_residual_deg": orientation_deg})
    claimed_position, claimed_orientation = claimed
    if claimed_position is None or claimed_orientation is None:
        if status == "accept":
            inside = (position_error <= position_tolerance and
                      orientation_deg <= orientation_tolerance)
            return (1.0 if inside else 0.3), ([] if inside else ["independent_accept_contradicted"]), measurements
        return None, [], measurements
    position_gap = abs(claimed_position - position_error)
    orientation_gap = abs(claimed_orientation - orientation_deg)
    measurements.update({"claimed_position_residual_m": claimed_position,
                         "claimed_orientation_residual_deg": claimed_orientation,
                         "residual_position_gap_m": position_gap,
                         "residual_orientation_gap_deg": orientation_gap})
    score = 0.5 * max(0.0, 1.0 - position_gap / (factor * position_tolerance)) + \
        0.5 * max(0.0, 1.0 - orientation_gap / (factor * orientation_tolerance))
    violations = []
    if status == "accept" and (position_error > position_tolerance or
                               orientation_deg > orientation_tolerance):
        violations.append("independent_accept_contradicted")
        score = min(score, 0.3)
    target_joint4 = None
    frame = _frame_parameters(node) or {}
    target_joint4 = _num(frame.get("joint4_m"))
    solution = result.get("joint_positions")
    if target_joint4 is not None and isinstance(solution, (list, tuple)) and len(solution) == 20:
        independent_joint4 = _num(solution[3])
        if independent_joint4 is not None:
            gap = abs(independent_joint4 - target_joint4)
            measurements["independent_joint4_gap_m"] = gap
            if gap > (_num(params.get("independent_joint4_tolerance_m")) or 0.03):
                violations.append("independent_joint4_mismatch")
                score = min(score, 0.5)
    return score, sorted(set(violations)), measurements


# ------------------------------------------------------------- public interface
def classify_case(case, api):
    """Quality when the public inputs define a decidable pull-grasp call."""
    inputs = _case_inputs(case)
    problem = _input_problem(inputs)
    if problem:
        return {"evaluation_status": "expected_rejection",
                "reason": "declared invalid input field '" + problem +
                          "': the tool must return status error naming that field"}
    base = inputs.get("base_pose") or {}
    if any(_num(base.get(key)) is None for key in ("x", "y", "yaw")):
        return {"evaluation_status": "unscorable",
                "reason": "no measured planar base pose is bound to this call"}
    normal = _vec(inputs.get("outward_normal_world"), 3)
    tangent = _vec(inputs.get("pull_tangent_world"), 3)
    if float(abs(normal).max()) == 0.0 or float(abs(tangent).max()) == 0.0:
        return {"evaluation_status": "expected_rejection",
                "reason": "declared zero-length normal or tangent: invalid input, not a difficult case"}
    return {"evaluation_status": "quality",
            "reason": "complete public aim, normal, tangent, base pose and declared frame family"}


def evaluate(output, case, api):
    """Score one returned branch on independent geometry, accounting and IK."""
    params = _params(api)
    family = _family(api)
    inputs = _case_inputs(case)
    problem = _input_problem(inputs)
    branch = _branch_of(output)
    if branch is None:
        return score_result(0.0, {"applicable_components": 0.0,
                                  "measurement_provenance": 0.0,
                                  "frame_family_conformity": 0.0,
                                  "step_sizing_consistency": 0.0})
    if problem:
        status = _status(branch)
        named = _named_text(branch)
        good = status == "error" and problem in named
        return score_result(1.0 if good else 0.0,
                            {"error_contract": 1.0 if good else 0.0,
                             "invalid_field": 1.0,
                             "applicable_components": 1.0})
    useless = _useless_branch(branch)
    if useless is not None:
        return score_result(0.0, {useless: 0.0, "applicable_components": 0.0})
    components = {}
    measurements = {}
    defects = {}
    score, violations, extra = _provenance(inputs, branch, api, family, params)
    components["measurement_provenance"] = score
    measurements.update(extra)
    defects["provenance"] = ",".join(violations)
    score, violations, extra = _conformity(inputs, branch, api, family, params)
    if score is not None:
        components["frame_family_conformity"] = score
        measurements.update(extra)
        defects["conformity"] = ",".join(violations)
    score, violations, extra = _step(inputs, branch, api, family, params)
    if score is not None:
        components["step_sizing_consistency"] = score
        measurements.update(extra)
        defects["step"] = ",".join(violations)
    score, violations, extra = _independent_ik(inputs, branch, api, family, params)
    if score is not None:
        components["independent_ik_agreement"] = score
        defects["independent_ik"] = ",".join(violations)
    measurements.update(extra)
    if not components:
        return score_result(0.0, measurements)
    values = list(components.values())
    mean = sum(values) / float(len(values))
    lowest = min(values)
    ratio = _num(params.get("min_weight_ratio")) or 0.5
    total = ratio * lowest + (1.0 - ratio) * mean
    measurements.update(components)
    measurements["applicable_components"] = float(len(values))
    measurements["component_mean"] = float(mean)
    measurements["component_min"] = float(lowest)
    for key, text in defects.items():
        if text:
            measurements["defect_" + key] = text
    measurements["branch"] = {"accept": 1.0, "adjustment": 2.0, "no_accept": 3.0,
                              "error": 4.0, "unknown": 0.0}[_status(branch)]
    return score_result(max(0.0, min(1.0, total)), measurements)


# ------------------------------------------------------------------- effects
def _flat(node, prefix="", out=None, depth=0):
    if out is None:
        out = {}
    if depth > 4:
        return out
    if isinstance(node, dict):
        for key, value in node.items():
            _flat(value, prefix + "/" + str(key), out, depth + 1)
    elif isinstance(node, (list, tuple)):
        numbers = [_num(entry) for entry in node]
        if node and all(value is not None for value in numbers):
            out[prefix] = list(numbers)
        else:
            for index, value in enumerate(node):
                _flat(value, prefix + "/" + str(index), out, depth + 1)
    elif _num(node) is not None:
        out[prefix] = _num(node)
    return out


def _values(node):
    return _flat(node)


def _find_sequence(flat, length, tolerance, target):
    for key, value in flat.items():
        if isinstance(value, list) and len(value) == length:
            if all(abs(a - b) <= tolerance for a, b in zip(value, target)):
                return key
    return None


def _op_name(operation):
    for key in ("operation", "name", "tool", "action"):
        value = operation.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def _op_payloads(operation):
    return [operation.get(key) for key in
            ("args", "kwargs", "inputs", "parameters", "observation", "output", "result", "returned")]


def check_effect(event, api):
    """goal_1: measurement-backed answer; consumer_seat: adopted action outcome."""
    checker = str(getattr(event, "checker_id", "") or getattr(event, "name", "") or "")
    subjects = list(getattr(event, "subjects", []) or [])
    if not subjects:
        return effect_result("unknown", {}, "no subject output for this checker")
    subject = subjects[0]
    output = getattr(subject, "output", None)
    inputs = getattr(subject, "inputs", None)
    inputs = inputs if isinstance(inputs, dict) else {}
    branch = _branch_of(output)
    params = _params(api)
    family = _family(api)
    if checker.startswith("consumer"):
        return _consumer_seat(event, branch, inputs, api, family, params)
    if branch is None:
        return effect_result("unknown", {}, "no branch output was returned")
    status = _status(branch)
    problem = _input_problem(inputs)
    measurements = {"goal1_measurement_backed": 0.0}
    if problem:
        named = _named_text(branch)
        if status == "error" and problem in named:
            measurements["goal1_measurement_backed"] = 1.0
            return effect_result("pass", measurements,
                                 "invalid input field '" + problem + "' named as required")
        return effect_result("fail", measurements,
                             "declared invalid input '" + problem + "' not reported as an error branch")
    useless = _useless_branch(branch)
    if useless is not None:
        measurements[useless] = 0.0
        return effect_result("fail", measurements,
                             "the returned branch carries no consumer decision: " + useless)
    provenance, provenance_defects, extra = _provenance(inputs, branch, api, family, params)
    conformity, conformity_defects, conformity_extra = _conformity(inputs, branch, api, family, params)
    step, step_defects, step_extra = _step(inputs, branch, api, family, params)
    measurements.update(extra)
    measurements.update(conformity_extra)
    measurements.update(step_extra)
    measurements["measurement_provenance"] = provenance
    if conformity is not None:
        measurements["frame_family_conformity"] = conformity
    if step is not None:
        measurements["step_sizing_consistency"] = step
    defects = list(provenance_defects) + list(conformity_defects) + list(step_defects)
    if status == "unknown":
        return effect_result("fail", measurements, "no declared branch status was returned")
    if defects:
        return effect_result("fail", measurements,
                             "measured functional defect: " + ", ".join(sorted(set(defects))))
    measurements["goal1_measurement_backed"] = 1.0
    return effect_result("pass", measurements,
                         "branch is measurement-backed, inside the declared frame family and step limits")


def _consumer_seat(event, branch, inputs, api, family, params):
    checkpoint = getattr(event, "checkpoint", None)
    operations = list(getattr(checkpoint, "operations", []) or [])
    measurements = {"consumer_seat_evidence": 0.0}
    if not operations:
        return effect_result("unknown", {}, "no downstream operation was observed after this answer")
    standoff = _standoff_now(inputs) if inputs else None
    window = family["standoff_window_m"]
    lo_eff = max(float(window[0]), float(family["min_standoff_m"]))
    hi = float(window[1])
    position_tolerance = float(family["position_tolerance_m"])
    orientation_tolerance = float(family["orientation_tolerance_deg"])
    target = None
    step_forward = None
    if _status(branch) == "accept":
        for kind, node in _records(branch):
            if kind != "plan":
                continue
            values = _joint_target(node)
            if values is not None:
                target = [float(value) for value in values]
                break
    adjustment = branch.get("recommended_adjustment") if isinstance(branch, dict) else None
    if isinstance(adjustment, dict):
        base_delta = adjustment.get("base_delta") if isinstance(adjustment.get("base_delta"), dict) else adjustment
        step_forward = _num(base_delta.get("forward_m"))
    adopted = None
    adopted_index = None
    for index, operation in enumerate(operations):
        if not isinstance(operation, dict):
            continue
        flat = _values(operation)
        if target is not None:
            key = _find_sequence(flat, 20, 0.02, target)
            if key is not None:
                adopted, adopted_index = "joint_target_20", index
                break
        if step_forward is not None and abs(step_forward) > 1e-6:
            for key, value in flat.items():
                if isinstance(value, float) and ("forward_m" in key or "creep_m" in key or
                                                 "distance_m" in key):
                    if abs(value - step_forward) <= 0.02:
                        adopted, adopted_index = "base_step", index
                        break
            if adopted:
                break
    if adopted is None:
        return effect_result("unknown", measurements,
                             "no downstream operation adopted the returned target or step")
    outcome = {}
    for operation in operations[adopted_index + 1:]:
        if isinstance(operation, dict):
            outcome.update(_values(operation))
    position_error = None
    orientation_error = None
    for key, value in outcome.items():
        if isinstance(value, float):
            if position_error is None and ("position_error_m" in key or "residual_m" in key or
                                           "seat_residual_m" in key):
                position_error = value
            if orientation_error is None and ("orientation_error_deg" in key or
                                              "orientation_residual_deg" in key):
                orientation_error = value
    measured_standoff = None
    for key, value in outcome.items():
        if isinstance(value, float) and "standoff_m" in key:
            measured_standoff = value
    measurements["adopted"] = 1.0 if adopted == "joint_target_20" else 2.0
    if position_error is not None:
        measurements["post_action_position_error_m"] = position_error
    if orientation_error is not None:
        measurements["post_action_orientation_error_deg"] = orientation_error
    if measured_standoff is not None:
        measurements["post_action_standoff_m"] = measured_standoff
    if adopted == "joint_target_20":
        if position_error is None and orientation_error is None:
            return effect_result("unknown", measurements,
                                 "the returned joint target was commanded but no post-action residual was observed")
        good = ((position_error is None or position_error <= position_tolerance) and
                (orientation_error is None or orientation_error <= orientation_tolerance))
        measurements["consumer_seat_evidence"] = 1.0 if good else 0.0
        return effect_result("pass" if good else "fail", measurements,
                             "commanded target " + ("reached" if good else "did not reach") +
                             " the declared tolerances")
    if measured_standoff is None:
        return effect_result("unknown", measurements,
                             "the returned step was executed but no post-action standoff was observed")
    good = lo_eff - 0.005 <= measured_standoff <= hi + 0.005
    if standoff is not None:
        measurements["standoff_before_m"] = standoff
    measurements["consumer_seat_evidence"] = 1.0 if good else 0.0
    return effect_result("pass" if good else "fail", measurements,
                         "executed step reached standoff " + format(measured_standoff, ".4f") +
                         (" inside" if good else " outside") + " the declared window")
