# a12_guide_critic

Goal: verify the frozen local assessment with independent functional answers.

1. Implement classify_case, evaluate and check_effect using the prepared contract,
   authorized references, frozen parameters and metrics. Share pure assessment
   across evaluate and same-function output_quality checks. Action checkpoints name
   public functions; follow the kind/checkpoint contract in the appendix.
2. READY means local functional completion. Indispensable correctness belongs in
   existing gates, not ranking alone; legal/usable can still be incomplete. Verify
   numeric behavior, not preferred labels or uncalibrated confidence. Self-consistency
   or a clipped reward cannot excuse leaving the target domain. Exact computation
   may finish immediately. Never relax frozen conditions to fit a candidate.
3. Supply independent functional positives, legal negatives, same-case better/worse,
   boundary, gate, missing and applicable rejection fixtures. Never derive expected
   from the tested critic. If schema guarantees an exact subgoal, use contract_error
   for invalid values and execute its normal checker; do not widen the contract
   or invent impossible legal failures. Reject only when the input justifies it.
4. classification_fixture(prepare_from_context=True, ...) needs independently written
   public context AND expected inputs: quality, plus expected_rejection when declared.
   The isolated frozen preparer must retain these legal inputs before classify.
   case_ref replay is not independent extraction coverage. Keep difficult inputs.
5. paired_output_quality_fixtures emits existing output/event records for one subject
   at subject_output_available, with two caller-supplied answers. Offline gets full
   references; online only its authorized subset. Use event_fixture otherwise.
   Missing roles/checkpoint/references yield Host unknown, not executed coverage.
   Each output_quality checker needs an executed independent fixture; test functional
   pass/fail when both are legally reachable. Subgoal pass is not overall READY;
   correct rejection may have ready=False and check pass. Local quality is not
   proof of actual action or task success. Effects use only associated operations
   and evidence visible at their checkpoint, never a later action.
6. Preserve missing-reference and math errors; do not catch them as zero scores or
   zero angular error. For coordinates, test independent basis and mixed rotations,
   reject degenerate directions and respect frame/quaternion order. The published
   rotate_vector_xyzw applies an active normalized XYZW rotation. Equal numeric
   behavior with different uncalibrated confidence needs equal independent scores.
   A unique formula's ties do not demonstrate improved task capability.

Complete critic.json, critic.py and critic_fixtures.jsonl using the appendix.
Run native self_test for each final problem, repair reported defects and recheck
changed bytes. Do not change frozen inputs; scientific conflicts follow the existing
failure path. Reuse read guides. Submit once checks pass; no extra reports or variants.
