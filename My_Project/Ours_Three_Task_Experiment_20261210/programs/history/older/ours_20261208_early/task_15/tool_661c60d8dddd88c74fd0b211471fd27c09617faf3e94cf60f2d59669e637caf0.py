"""Recovery triage of one recorded Lift2 ``grasp_object`` result (candidate_03).

Method: feature extraction followed by a phase classifier and a decision map.
The recorded result is first reduced to a small, explicit feature record
(observation present, exception reported, recorded booleans, unsatisfied flags,
completed phase count).  A classifier then names the single blocking phase by
walking the declared precedence stages, and a static decision map keyed by that
phase supplies outcome, next action, relocalization and retry requirements.

Separating "which phase blocked" from "what to do about it" makes the frozen
precedence order auditable independently of the action mapping.
"""

from collections import namedtuple
from collections.abc import Mapping
from typing import Any

FLAG_ORDER = (
    "pregrasp_reached",
    "grasp_reached",
    "postgrasp_lift_reached",
    "gripper_closed",
    "contact_at_grasp",
    "contact_after_lift",
    "object_retained",
    "retention_established",
)

COUNTED = ("pregrasp_reached", "grasp_reached", "postgrasp_lift_reached")

# blocking_phase -> (outcome, next_action, requires_relocalization, retry_original_pose)
DECISION_MAP = {
    "attempt_not_executed": ("blocked", "operator_review", False, True),
    "retained": ("retained", "carry_to_target", False, False),
    "pregrasp_planning": ("blocked", "resample_grasp_pose", False, False),
    "post_lift_retention": ("blocked", "relocalize_object", True, False),
    "grasp_execution": ("blocked", "try_next_candidate", False, False),
}

REASON_NO_RESULT = (
    "observation_available is false: no grasp_object result was recorded, so the "
    "recovery branch is unavailable and no phase decision is emitted"
)

Recorded = namedtuple(
    "Recorded",
    "observation success exception failure_phase flags completed unsatisfied",
)


def _true(value: Any) -> bool:
    return value is True


def _recorded_text(value: Any) -> bool:
    return isinstance(value, str) and len(value) > 0


def _fields(inputs: Any) -> Mapping:
    if not isinstance(inputs, Mapping):
        raise TypeError("inputs must be a mapping of recorded grasp_object fields")
    if inputs.get("__ours_type__") == "dict" and isinstance(inputs.get("items"), Mapping):
        return inputs["items"]
    return inputs


def _extract(data: Mapping) -> Recorded:
    flags = {name: data.get(name) for name in FLAG_ORDER}
    return Recorded(
        observation=_true(data.get("observation_available")),
        success=_true(data.get("success")),
        exception=_recorded_text(data.get("error"))
        or _recorded_text(data.get("exception_type")),
        failure_phase=data.get("failure_phase"),
        flags=flags,
        completed=sum(1 for name in COUNTED if _true(flags[name])),
        unsatisfied=tuple(name for name in FLAG_ORDER if not _true(flags[name])),
    )


def _classify(rec: Recorded) -> str:
    """Name the first blocking phase of the declared precedence order."""
    if rec.exception:
        return "attempt_not_executed"
    if rec.success and _true(rec.flags["object_retained"])\
            and _true(rec.flags["postgrasp_lift_reached"]):
        return "retained"
    if rec.failure_phase == "pregrasp_plan_execute" or not _true(rec.flags["pregrasp_reached"]):
        return "pregrasp_planning"
    if (
        rec.failure_phase == "postgrasp_lift_contact_check"
        or _true(rec.flags["postgrasp_lift_reached"])
        or (_true(rec.flags["contact_after_lift"]) and not _true(rec.flags["object_retained"]))
    ):
        return "post_lift_retention"
    return "grasp_execution"


def run(inputs: Any) -> dict:
    rec = _extract(_fields(inputs))

    if not rec.observation:
        return {"status": "unavailable", "reason": REASON_NO_RESULT}

    phase = _classify(rec)
    outcome, next_action, relocalize, retry = DECISION_MAP[phase]

    return {
        "status": "triaged",
        "outcome": outcome,
        "blocking_phase": None if phase == "retained" else phase,
        "completed_phases": rec.completed,
        "next_action": next_action,
        "requires_relocalization": relocalize,
        "retry_original_pose": retry,
        "blocking_evidence": [] if phase == "retained" else list(rec.unsatisfied),
    }
