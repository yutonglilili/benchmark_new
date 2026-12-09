"""Candidate 02 - phasor / complex-plane recovery audit of one recorded
lift2.navigate_relative result.

The whole audit is expressed in the complex plane.  The world-frame planar
residual is the complex number z = (goal_x - final_x) + i*(goal_y - final_y).
Rotating z by the recorded final base yaw with the unit phasor
exp(-i*final_yaw_rad) gives the residual in the robot's current local frame,
whose real part is the +forward component and whose imaginary part is the
+left lateral component, matching the recorded navigate_relative arguments.
The yaw residual is wrapped with atan2(sin(.), cos(.)) so that the result is
an angle in (-pi, pi] with -pi reported as +pi.

Everything else - the recorded tolerance comparison, the documented
1 m / 45 deg per-call bounds, the exact "PAYLOAD_CONTACT_LOST" failure-code
comparison, the ordered recovery-action rule and the recorded-error replay
check - is evaluated directly on the recorded values, and the recorded
reported_position_error_m / reported_yaw_error_rad are replayed as absolute
mismatch magnitudes (null stays null: missing evidence is never agreement).

A recording whose requested call arguments or requested tolerances fall
outside the documented navigate_relative domain yields the declared rejection
branch and nothing else.  Pure Python standard library (math); the complex
values used internally are plain Python complex numbers, so no array library,
robot API, perception service or network access is imported.
"""

from __future__ import annotations

import math

# Documented navigate_relative interface constants (frozen contract values).
TRANSLATION_LIMIT_M = 1.0
YAW_LIMIT_RAD = 0.7853981633974483
TOLERANCE_XY_RANGE_M = (0.002, 0.01)
TOLERANCE_YAW_RANGE_RAD = (0.004363323129985824, 0.05235987755982989)
PAYLOAD_FAILURE_CODE = "PAYLOAD_CONTACT_LOST"
REJECTION_ERROR = "unusable_navigation_result"

PI = math.pi
TAU = 2.0 * math.pi


class UnusableRecordedNavigation(ValueError):
    """Recorded context lies outside the documented navigate_relative domain."""

    def __init__(self, reason):
        text = str(reason).strip() or "recorded navigation result is unusable"
        super().__init__(text)
        self.reason = text

    def branch(self):
        return {"error": REJECTION_ERROR, "reason": self.reason}


def _require_float(value, field, *, allow_null=False):
    """Convert one recorded scalar; null is honoured only where the schema allows it."""
    if value is None:
        if allow_null:
            return None
        raise UnusableRecordedNavigation("recorded %s is missing (null)" % field)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise UnusableRecordedNavigation("recorded %s is not a plain number" % field)
    out = float(value)
    if not math.isfinite(out):
        raise UnusableRecordedNavigation("recorded %s is not finite" % field)
    return out


def _recorded(inputs, field, *, allow_null=False):
    if field not in inputs:
        raise UnusableRecordedNavigation("recorded %s is missing from the decoded context" % field)
    return _require_float(inputs[field], field, allow_null=allow_null)


def _wrap_angle(angle):
    """Angle in (-pi, pi] via atan2(sin, cos); -pi is reported as +pi."""
    wrapped = math.atan2(math.sin(angle), math.cos(angle))
    if wrapped == -PI:
        return PI
    return wrapped


def _check_interface_domain(forward, lateral, delta_yaw, tolerance_xy, tolerance_yaw):
    """Enumerate the documented bounds; raise on the first violated one."""
    violations = (
        (abs(forward) > TRANSLATION_LIMIT_M,
         "recorded requested_forward_m %.12g m exceeds the documented "
         "navigate_relative per-call translation bound of 1.0 m" % forward),
        (abs(lateral) > TRANSLATION_LIMIT_M,
         "recorded requested_lateral_m %.12g m exceeds the documented "
         "navigate_relative per-call translation bound of 1.0 m" % lateral),
        (abs(complex(forward, lateral)) > TRANSLATION_LIMIT_M,
         "recorded requested translation |%.12g + i*%.12g| m exceeds the "
         "documented navigate_relative per-call translation bound of 1.0 m"
         % (forward, lateral)),
        (abs(delta_yaw) > YAW_LIMIT_RAD,
         "recorded requested_delta_yaw_rad %.12g rad exceeds the documented "
         "navigate_relative per-call yaw bound of 0.7853981633974483 rad (45 deg)"
         % delta_yaw),
        (not (TOLERANCE_XY_RANGE_M[0] <= tolerance_xy <= TOLERANCE_XY_RANGE_M[1]),
         "recorded tolerance_xy_m %.12g m lies outside the documented "
         "final_xy_tolerance domain 0.002..0.01 m" % tolerance_xy),
        (not (TOLERANCE_YAW_RANGE_RAD[0] <= tolerance_yaw <= TOLERANCE_YAW_RANGE_RAD[1]),
         "recorded tolerance_yaw_rad %.12g rad lies outside the documented "
         "final_yaw_tolerance domain 0.004363323129985824..0.05235987755982989 rad"
         % tolerance_yaw),
    )
    for violated, reason in violations:
        if violated:
            raise UnusableRecordedNavigation(reason)


def run(inputs):
    """Audit one recorded navigate_relative result; normal or rejection branch."""
    if not isinstance(inputs, dict):
        return UnusableRecordedNavigation(
            "decoded input is not a mapping of the frozen audit fields").branch()

    try:
        final_pose = complex(_recorded(inputs, "final_x"),
                             _recorded(inputs, "final_y"))
        goal_pose = complex(_recorded(inputs, "goal_x"),
                            _recorded(inputs, "goal_y"))
        final_yaw = _recorded(inputs, "final_yaw_rad")
        goal_yaw = _recorded(inputs, "goal_yaw_rad")
        forward = _recorded(inputs, "requested_forward_m")
        lateral = _recorded(inputs, "requested_lateral_m")
        delta_yaw = _recorded(inputs, "requested_delta_yaw_rad")
        tolerance_xy = _recorded(inputs, "tolerance_xy_m")
        tolerance_yaw = _recorded(inputs, "tolerance_yaw_rad")
        _check_interface_domain(forward, lateral, delta_yaw,
                                tolerance_xy, tolerance_yaw)
        reported_position = _recorded(inputs, "reported_position_error_m",
                                      allow_null=True)
        reported_yaw = _recorded(inputs, "reported_yaw_error_rad", allow_null=True)
        failure_code = inputs.get("reported_failure_code")
    except UnusableRecordedNavigation as exc:
        return exc.branch()

    # World residual as a complex planar vector, then rotate into the robot's
    # current local frame with the unit phasor exp(-i * final_yaw).
    world_residual = goal_pose - final_pose
    phasor = complex(math.cos(final_yaw), -math.sin(final_yaw))
    local = world_residual * phasor

    correction_forward = local.real
    correction_lateral = local.imag
    residual_xy = abs(world_residual)
    residual_yaw = _wrap_angle(goal_yaw - final_yaw)
    correction_translation = abs(local)

    within_tolerances = bool(residual_xy <= tolerance_xy
                             and abs(residual_yaw) <= tolerance_yaw)
    single_call_admissible = bool(correction_translation <= TRANSLATION_LIMIT_M
                                  and abs(residual_yaw) <= YAW_LIMIT_RAD)
    payload_contact_lost = bool(isinstance(failure_code, str)
                                and failure_code == PAYLOAD_FAILURE_CODE)

    rule = (
        (payload_contact_lost, "restore_payload_before_motion"),
        (within_tolerances, "accept_docking"),
        (single_call_admissible, "issue_local_correction"),
    )
    recovery_action = "reobserve_and_replan"
    for matched, action in rule:
        if matched:
            recovery_action = action
            break

    return {
        "residual_xy_m": residual_xy,
        "residual_yaw_rad": residual_yaw,
        "correction_forward_m": correction_forward,
        "correction_lateral_m": correction_lateral,
        "correction_delta_yaw_rad": residual_yaw,
        "correction_translation_m": correction_translation,
        "within_tolerances": within_tolerances,
        "single_call_admissible": single_call_admissible,
        "payload_contact_lost": payload_contact_lost,
        "recovery_action": recovery_action,
        "reported_position_error_mismatch_m": (
            None if reported_position is None
            else abs(reported_position - residual_xy)),
        "reported_yaw_error_mismatch_rad": (
            None if reported_yaw is None
            else abs(reported_yaw - abs(residual_yaw))),
    }
