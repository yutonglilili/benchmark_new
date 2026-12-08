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
