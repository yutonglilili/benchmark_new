# a12_guide_critic

Goal: implement the planned capability evaluation against the prepared fixed
cases, with independent checks that expose weak or unusable outputs.

1. Load the prepared contract and cases through the existing readers. Implement
   classify_case, evaluate, and check_effect with the declared references,
   parameters, metrics, and output handling. Do not alter frozen public inputs.
   output_quality uses subject_output_available. execution_effect explicitly uses
   consumer_completed or after_<public function name> from the issued public
   catalog; a version, alias, path, typo or missing checkpoint is not valid.
2. Enforce every necessary gate explicitly. A diagnostic metric that is only
   returned does not reject a candidate. Keep usability and comparative quality
   distinct; passing necessary gates alone is not sufficient evidence of quality.
3. Ensure legal high-scoring outputs meet the declared consumer's static
   acceptance conditions. Do not remove a justified consumer check merely to
   make a preferred method pass. Unknown evidence cannot be promoted to pass.
4. Use the existing fixture mechanisms for independent same-case better/worse
   outputs, boundaries, rejection, missing evidence, and applicable effect events.
   Specify expected answers, independent sources, parameters, reached flags,
   and reference availability explicitly. Helpers format fixtures; they do not
   choose scientific answers or prove causal benefit.
5. For execution-effect checks, identify the actual associated public action
   and required observation/checkpoint. An absent action or missing evidence is
   not a successful effect. Exact mathematical correctness proves that function
   only, not grasp retention, target identity, or overall task completion.
   Fixtures must describe only actions and evidence visible at that checkpoint;
   never use a later operation's result to justify an earlier check.
6. Check that the evaluation can distinguish genuinely different legal outputs
   when the objective is quality optimization. If all outputs tie because the
   target specifies a unique formula, do not claim the tie demonstrates improved
   task capability. Keep the original scoring/READY rules and their scope clear.

Complete critic.json, critic.py, and critic_fixtures.jsonl. Use only the relevant
authoring reference; do not rediscover Host implementation or add a new report.
For each complete final problem, run the existing native self_test. Repair the
specific reported format, fixture, binding, source, or mathematical defect, then
recheck changed final bytes. Do not alter frozen inputs to hide another defect.
Continue another selected problem with the already-read guides when needed.
Once every listed problem is complete and its final checks pass, submit and stop.
Do not add variants, new reports, or unrelated exploration to fill available time.

## Authoritative format reference

```json
{
  "signatures": {
    "classify_case": "classify_case(case,api)",
    "evaluate": "evaluate(output,case,api)",
    "check_effect": "check_effect(event,api)"
  },
  "returns": {
    "classify_case": {
      "evaluation_status": [
        "quality",
        "expected_rejection",
        "unscorable"
      ],
      "reason": "text"
    },
    "evaluate": {
      "score": "finite nonnegative number, never bool",
      "ready": "strict bool",
      "measurements": "dict"
    },
    "check_effect": {
      "status": [
        "pass",
        "fail",
        "unknown"
      ],
      "measurements": "dict",
      "reason": "text"
    }
  },
  "fixtures": {
    "max_records": 64,
    "expected_fields": {
      "output": [
        "ready",
        "score_min",
        "score_max",
        "measurements",
        "contract_error"
      ],
      "event": [
        "status",
        "measurements"
      ],
      "classification": [
        "evaluation_status"
      ]
    },
    "output_roles": [
      "better",
      "worse",
      "boundary",
      "example"
    ],
    "answer_source_kinds": [
      "analytic_literal",
      "trusted_operator",
      "independent_reference"
    ],
    "gate_probes": [
      "satisfied",
      "boundary",
      "failed",
      "missing"
    ],
    "case": "exactly one case_ref or synthetic case:{inputs,context}; event needs no dummy case",
    "independent": "expected and answer_source:{kind,explanation} supplied explicitly; never compute answers through the tested critic/candidate",
    "pair": "better/worse: explicit same pair_id, identical case/context/references, different outputs; boundary requires expected.ready",
    "atol": "optional finite nonnegative TOP-LEVEL atol, assertion only; never a relaxation of gate/READY thresholds",
    "references": "synthetic references explicitly give available, semantic, frame, unit, value/reason, matching declared IDs; no invented availability",
    "event": "event_fixture(checker=declared effect_checkers entry, public_context,subjects=[{inputs,output,subject_role}],reached=explicit bool,references,expected,answer_source)",
    "coverage": "original better/worse+boundary and every necessary gate satisfied/boundary/failed/missing remain required; not_tested is not passed"
  },
  "critic": {
    "metrics": {
      "required_fields": [
        "name",
        "semantic",
        "unit",
        "reference",
        "applicability",
        "role",
        "missing",
        "scopes"
      ],
      "roles": [
        "gate",
        "ranking",
        "diagnostic"
      ],
      "scopes": [
        "quality",
        "output_quality",
        "execution_effect"
      ],
      "missing": [
        "error",
        "unknown"
      ],
      "gate_operators": [
        "ge",
        "le",
        "eq"
      ],
      "gate": "add finite literal threshold; optional output_pointer"
    },
    "parameters": "bind_parameter(critic,parameter=...,metric=...,value=explicit_value) generates parameters and literal threshold; critic uses api.parameters, no Python defaults",
    "references": "profile, required:bool, optional name; subject entity_id/entity_binding or robot_id for robot references. visible_mask/visible_geometry require camera_binding+time_binding; camera_state requires camera subject+time_binding. Dynamic units explicit; sample_phase before/after/terminal",
    "effects": "optional list: name,kind,checkpoint,subject_role/subject_roles,references (reference NAMES). A default effect is output_quality/subject_output_available. Output quality permits only that checkpoint. execution_effect requires explicit consumer_completed or after_<public function name> from the complete authorized public catalog, not a version/alias/path or observed trace subset. Explicit null, unknown names and mixed kind/checkpoint pairs are rejected; no automatic correction. Normalize via the shared effect_checkpoint/normalize_critic. No execution_effect is invented.",
    "objects": "case is an object: case.inputs/case.context are dictionaries. api.resolve(name): available/value/semantic/frame/unit; event.public_context dict, subjects objects .inputs/.output/.subject_role, checkpoint .reached/.event/.ref/.seq/.operation_invocation_id/.operations. Operations remain dictionaries and contain only the downstream window visible at this checkpoint. Unmet event roles/checkpoint/required references produce Host unknown without calling checker.",
    "checkpoint_details": {
      "defaults": {
        "ref": null,
        "seq": null,
        "operation_invocation_id": null,
        "operations": []
      },
      "format": "event_fixture checkpoint_details optionally supplies ref/operation_invocation_id (null or nonempty text), seq (null or positive integer, not bool), operations (list of dictionaries). Supplied operation started_seq/finished_seq must be positive integers with start < finish; finish cannot exceed a supplied checkpoint seq. Cannot override reached/event/checker_id/goal_kind. Synthetic metadata is not Host evidence."
    }
  },
  "published_inputs": {
    "bundle_fields": [
      "version",
      "preview",
      "preparation_contract",
      "prepare_sha256",
      "input_schemas",
      "summary"
    ],
    "summary": "Deterministic preparation counts, seed coverage and exclusions; not critic score, READY or task success. Durations remain native/Host diagnostics only.",
    "helper_query": {
      "source": "helper:authoring.py",
      "functions": [
        "event_fixture"
      ]
    },
    "input_schemas": "sample structure previews, not the input contract",
    "reference_profiles_file": "stage_context.json field relative to inputs/; references section offers exact profiles",
    "not_tested": "explicit uncovered branches/checkers, never acceptance",
    "normalize": "from ours_delivery import normalize_critic; normalize_critic(config,profiles,primary_Q)['effect_checkers'] supplies declared checker metadata. Without a catalog this validates format/kind pairing only; public_operations=complete_names checks authorized public function names. Formal self_test and freezing always check that complete catalog."
  },
  "lifecycle": "Zero problems: submit the manifest and short integration_note for Host acceptance; no critic self_test. Actual problems: first successful prepare freezes problem/use_plan,target,preparer and full real cases; then critic/independent fixtures; native self_test must pass current bytes, original accept_critic freezes epoch. stage_status.manifest_valid reports current format only; checked_current_bytes is per problem, not final A12 acceptance. Unfinished other declarations do not invalidate this problem's receipt. No automatic unfreezing or deletion of already-prepared problems.",
  "example": {
    "case": {
      "inputs": {
        "value": 7
      },
      "context": {
        "operation": "recorded_numeric_read"
      }
    },
    "output": {
      "value": 7
    },
    "role": "example",
    "expected": {
      "measurements": {
        "value": 7
      }
    },
    "answer_source": {
      "kind": "analytic_literal",
      "explanation": "The explicitly supplied integer 7 is unchanged; an interface example, not a task threshold."
    }
  }
}
```
