"""Post-lift retention decision for one recorded Lift2 ``grasp_object`` result.

Frozen problem p01 (manipulation): audit the recorded post-grasp retention
evidence of one ``lift2.grasp_object`` call so the placement stage can decide
whether to carry the cup, re-grasp it or re-observe before committing.

Method (candidate_03): staged pipeline with a feature record and an ordered
rule list.

  1. validate   - a fixed stage sequence checks the recorded container, the
                  required key set, the declared field kinds and the
                  finiteness of numbers; the first failing stage yields the
                  rejection reason;
  2. extract    - the validated flags are reduced to a four-field Evidence
                  record (post-lift sample, canonical mode label, canonical
                  failure code, recorded retention flag);
  3. classify   - CONTACT_RULES is walked in declared order and the first rule
                  whose predicate holds names the post-lift contact class;
  4. decide     - DECISIONS maps that class to (next_action, retention truth),
                  where the retention truth is the three-valued contact-derived
                  state (True retained / False lost / None undecidable);
  5. agree      - a three-valued agreement between the retention truth and the
                  recorded object_retained flag gives
                  recorded_retained_consistent.

The flags are the recorded public values of one call: no length, angle or force
unit is involved, nothing is re-measured, sampled, repaired or executed, and no
frame conversion applies.
"""

import math
from collections import namedtuple
from collections.abc import Mapping

UNUSABLE = "unusable_grasp_result"

#: recorded key -> declared kind ("boolean" flags may be bool|null, "label"
#: fields str|null; null always means the recording supplied no value)
FIELD_KINDS = (
    ("grasp_reached", "boolean"),
    ("gripper_closed", "boolean"),
    ("contact_at_grasp", "boolean"),
    ("contact_mode_at_grasp", "label"),
    ("contact_after_lift", "boolean"),
    ("contact_mode_after_lift", "label"),
    ("object_retained", "boolean"),
    ("failure_code", "label"),
    ("failure_phase", "label"),
)
REQUIRED_KEYS = tuple(name for name, _kind in FIELD_KINDS)

#: canonical post-lift mode labels of the frozen contract
KNOWN_MODES = ("bilateral", "unilateral", "none")

#: normalized failure_code -> declared failure_class ("" is an absent code)
FAILURE_CLASSES = {
    "object_not_retained_after_lift": "not_retained",
    "postgrasp_lift_failed": "postgrasp_lift",
    "grasp_execution_failed": "grasp_execution",
    "pregrasp_planning_failed": "pregrasp_planning",
    "payload_contact_lost": "payload_contact_lost",
    "": "none",
}

#: contact class -> (next_action, contact-derived retention truth)
#: truth True = contact evidence says retained, False = lost, None = undecidable
DECISIONS = {
    "retained_bilateral": ("continue_to_goal", True),
    "retained_unilateral": ("continue_to_goal", True),
    "retained_unclassified": ("continue_to_goal", True),
    "lost": ("recover_regrasp", False),
    "indeterminate": ("reobserve_before_decision", None),
}

Evidence = namedtuple("Evidence", "after_lift mode code recorded")


class _Unusable(Exception):
    """The supplied recording is structurally unusable for a decision."""


def _numpy_scalar(value, names):
    return (type(value).__name__ in names
            and type(value).__module__.split(".")[0] == "numpy")


def _is_boolean(value):
    return isinstance(value, bool) or _numpy_scalar(value, ("bool_", "bool8"))


def _is_label(value):
    return isinstance(value, str) or _numpy_scalar(value, ("str_", "unicode_"))


# ===========================================================================
# stage 1: validation
# ===========================================================================
def _stage_container(inputs):
    if not isinstance(inputs, Mapping):
        raise _Unusable(
            "inputs is not a decoded recorded grasp_object flag mapping "
            "(got %s)" % type(inputs).__name__)
    if inputs.get("__ours_type__") == "dict":
        items = inputs.get("items")
        if not isinstance(items, Mapping):
            raise _Unusable("encoded dict payload carries no field mapping")
        return items
    if "__ours_type__" in inputs:
        raise _Unusable("inputs is an encoded non-dict public value")
    return inputs


def _stage_keys(flags):
    missing = [name for name in REQUIRED_KEYS if name not in flags]
    if missing:
        raise _Unusable("missing required recorded keys: " + ", ".join(missing))
    return flags


def _stage_kinds(flags):
    for name, kind in FIELD_KINDS:
        value = flags[name]
        if value is None:
            continue
        if kind == "boolean" and not _is_boolean(value):
            raise _Unusable("%s is not a recorded boolean flag (got %s)"
                            % (name, type(value).__name__))
        if kind == "label" and not _is_label(value):
            raise _Unusable("%s is not a recorded label (got %s)"
                            % (name, type(value).__name__))
    return flags


def _stage_finiteness(flags):
    for name in REQUIRED_KEYS:
        value = flags[name]
        if isinstance(value, float) and not math.isfinite(value):
            raise _Unusable("%s carries a non-finite recorded value" % name)
    return flags


STAGES = (_stage_container, _stage_keys, _stage_kinds, _stage_finiteness)


def _validated(inputs):
    flags = inputs
    for stage in STAGES:
        flags = stage(flags)
    return flags


# ===========================================================================
# stage 2: feature extraction
# ===========================================================================
def _canonical(value):
    """Recorded label copied lowercased; absent label -> empty string."""
    if value is None:
        return ""
    return str(value).strip().lower()


def _evidence(flags):
    after_lift = flags["contact_after_lift"]
    return Evidence(
        after_lift=None if after_lift is None else bool(after_lift),
        mode=_canonical(flags["contact_mode_after_lift"]),
        code=_canonical(flags["failure_code"]),
        recorded=None if flags["object_retained"] is None
        else bool(flags["object_retained"]),
    )


# ===========================================================================
# stage 3: ordered contact classification
# ===========================================================================
CONTACT_RULES = (
    ("post_lift_sample_absent",
     lambda ev: ev.after_lift is None,
     "indeterminate"),
    ("post_lift_contact_recorded_false",
     lambda ev: ev.after_lift is False,
     "lost"),
    ("contradictory_true_with_mode_none",
     lambda ev: ev.mode == KNOWN_MODES[2],
     "indeterminate"),
    ("bilateral_contact_after_lift",
     lambda ev: ev.mode == KNOWN_MODES[0],
     "retained_bilateral"),
    ("unilateral_contact_after_lift",
     lambda ev: ev.mode == KNOWN_MODES[1],
     "retained_unilateral"),
    ("mode_absent_empty_or_unrecognised",
     lambda ev: True,
     "retained_unclassified"),
)


def _contact_class(ev):
    for _name, predicate, contact_class in CONTACT_RULES:
        if predicate(ev):
            return contact_class
    raise AssertionError("contact rule list is not exhaustive")


# ===========================================================================
# stage 4/5: decision and three-valued agreement
# ===========================================================================
def _failure_class(ev):
    if not ev.code:
        return "none"
    return FAILURE_CLASSES.get(ev.code, "other")


def _agreement(truth, recorded):
    """recorded object_retained vs contact-derived retention truth."""
    if truth is None or recorded is None:
        return None
    return recorded is truth


def run(inputs):
    try:
        ev = _evidence(_validated(inputs))
    except _Unusable as exc:
        return {"error": UNUSABLE, "reason": str(exc)}

    contact_class = _contact_class(ev)
    next_action, truth = DECISIONS[contact_class]
    return {
        "contact_class": contact_class,
        "failure_class": _failure_class(ev),
        "next_action": next_action,
        "recorded_retained_consistent": _agreement(truth, ev.recorded),
    }
