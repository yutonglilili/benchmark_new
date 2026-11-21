TASK
Define the evaluator for this accepted target. On a revision request, read the prior critic and the cited evidence, then submit a complete replacement evaluator for the same A1 contract.

READ
Use the frozen target contract, prepare_inputs and public schemas. Inspect
history, preview cases and their source windows as needed to design the evaluator.
Use the supplied atom catalog, reference profiles, task tolerances and authorized
snapshot L2/L3 services. Initial preparation has no inner feedback. For a revision, inspect only the supplied request and its authorized evidence.
For task opening goals use opening_angle_from_closed (deg) or opening_distance_from_closed (m), bound to the moving entity in the joint frame. For closing use closed_angle_residual (deg) or closed_distance_residual (m). Compound drawer opening also bounds joint_transverse_distance (m). Use the task catalog thresholds and operators. rotation_since_reset measures episode motion only.
Only an unchanged legal subset of this exact preview may become frozen cases.

DO
Choose mathematical atoms and state exactly which output quantity is compared
with which reference. Bind entity, semantic anchor, frame, unit, capture and camera.
Q is a retrieval category, not a metric whitelist. Atoms may be composed.
Available atoms include difference, norm, L2 distance, point-to-set distance,
direction/quaternion angle, overlap, interval violation, membership/equality,
aggregation, clipping and pure numerical composition. Use only available entries.
Declare atom arguments in measurements/parameters and use the same explicit
arguments in Python: axes, norm order p, directedness, quaternion order/symmetry,
and empty-set/zero-denominator handling whenever applicable.
Return raw measurements plus one finite score in [0,1], higher is better.
Freeze scales, weights, missing-data rules and reference bindings before search.

Write critic.json and critic.py. Python exports
evaluate(tool_output, public_case, reference_api) and is the scoring implementation.
Declare portable effect_checkers for the accepted local goals using subject_role,
consumer_contract_id, target_binding and checkpoint. Do not invent a future
program call_site or consumer function. A later integration plan binds those.
Separate output quality from the physical effect after the consumer executes.
An old action's after-state is not the outcome of a new offline proposal.

For early READY, use an official task requirement, a supplied consumer tolerance,
or a checkable derived geometric bound. Cite its source and required coverage.
A normalization scale is not an acceptance tolerance. Without a supported bound,
set readiness.mode="unavailable" and continue ordinary ranked search.
Supply at least one strict calibration pair in critic.json. public_case_ref is
the supplied case_ref, for example "case_01". expected_relation is exactly ">"
or "<" for a strict pair; equal controls may use "==". Each pair declares public_case_ref, better_output, worse_output,
expected_relation and reason. Use valid outputs from a supplied public case;
do not change the reference. Candidate ties alone do not invalidate an evaluator.
Use unknown for unavailable real-effect evidence; do not label it a tool failure.

DELIVER
Write critic.json, critic.py and any declared calibration files. Submit
action="defer" with a concrete reason if no valid offline evaluator is available.

STOP
Do not generate tools, change target semantics, fetch unlisted records or begin
simulation. action="ready" means submitted for calibration, not search READY.

Example delivery shapes follow. Use IDs, profiles and files from your stage packet.

```json
{
  "action": "ready",
  "target_id": "t_o01_perception",
  "critic_file": "critic.py",
  "calibration_pairs": [{
    "public_case_ref": "case_01",
    "better_output": {"center_world": [0.0, 0.0, 0.0]},
    "worse_output": {"center_world": [1.0, 0.0, 0.0]},
    "expected_relation": ">",
    "reason": "Replace both example outputs with legal values for the selected case."
  }],
  "references": [{
    "id": "R1",
    "profile": "visible_geometry",
    "entity_binding": "context.target_entity",
    "camera_binding": "context.input_camera",
    "time_binding": "context.input_frame",
    "semantic": "visible_obb_center",
    "frame": "world",
    "unit": "m"
  }],
  "measurements": [{
    "id": "center_error",
    "atom": "l2_distance",
    "prediction_path": ["center_world"],
    "reference_id": "R1",
    "unit": "m",
    "better": "lower"
  }],
  "parameters": {"normalization_scale_m": 0.1},
  "score": {
    "range": [0, 1],
    "better": "higher",
    "description": "clip(1-center_error/normalization_scale_m,0,1)"
  },
  "readiness": {
    "mode": "predicates",
    "case_quantifier": "all",
    "coverage_profile_ref": "task.visible_center_local_coverage_v1",
    "all": [{
      "measurement": "center_error",
      "operator": "<=",
      "threshold_ref": "contract.consumer_max_position_error_m"
    }]
  },
  "effect_checkers": [{
    "checker_id": "visible_center_quality.v1",
    "goal_id": "target_center_quality",
    "goal_kind": "output_quality",
    "subject_role": "center_estimate",
    "consumer_contract_id": "center_for_geometry.v1",
    "Q": "perception",
    "target_binding": "context.target_entity",
    "checkpoint": "subject_output_available",
    "availability": "available",
    "reference_ids": ["R1"],
    "parameter_bindings": {
      "center_tolerance_m": "contract.consumer_max_position_error_m"
    }
  }]
}
```

```python
from ours_critic_api import atoms, ReferenceUnavailable


def _error(output, reference_api):
    reference = reference_api.resolve("R1")
    if not reference.available:
        raise ReferenceUnavailable("R1")
    return float(atoms.l2_distance(output["center_world"], reference.value))


def evaluate(tool_output, public_case, reference_api):
    error = _error(tool_output, reference_api)
    scale = reference_api.parameters["normalization_scale_m"]
    score = max(0.0, min(1.0, 1.0 - error / scale))
    return {"measurements": {"center_error": error}, "score": score}


def check_effect(effect_context, reference_api):
    if (
        effect_context.checker_id != "visible_center_quality.v1"
        or effect_context.goal_kind != "output_quality"
        or not effect_context.checkpoint.reached
        or len(effect_context.subjects) != 1
    ):
        return {
            "status": "unknown",
            "measurements": {},
            "reason": "No matching completed quality-check context.",
        }
    reference = reference_api.resolve("R1")
    if not reference.available:
        return {
            "status": "unknown",
            "measurements": {},
            "reason": "The same-input-frame reference is unavailable.",
        }
    error = _error(effect_context.subjects[0].output, reference_api)
    tolerance = reference_api.parameters["center_tolerance_m"]
    return {
        "status": "pass" if error <= tolerance else "fail",
        "measurements": {"center_error": error},
        "reason": "Actual output checked against the frozen tolerance.",
    }
```

Registered checkpoints are subject_output_available, consumer_completed and
after_<public API name>. The last two require a completed bound consumer with
an observed public operation. Available reference profiles are listed in the
packet. held_target measures the native held-object predicate at one checkpoint
for context.arm. It does not measure the subsequent duration of a grasp.
Declare offline_reference_ids if the evaluator uses additional reference IDs
beyond its measurement declarations. References used only by a post-action
checker have no offline after-state requirement.

For a declared historical_ik robot reference, reference_api.evaluate_ik(reference_id, pose, arm, include_lift) returns FOUND, NOT_FOUND or UNAVAILABLE. Supply position_world and quaternion_wxyz_world and optionally offset_translation in the target frame. Collision testing is outside this reference.

evaluate receives decoded tool_output and a public_case namespace containing
.inputs and .context (dictionaries). check_effect receives a namespace with
.subjects, .checkpoint, .public_context. Access arrays directly. Reference
entity_binding is a single context field. For rotation_since_reset use semantic
rotation_since_reset, frame world, unit deg. Use only listed reference profiles.
