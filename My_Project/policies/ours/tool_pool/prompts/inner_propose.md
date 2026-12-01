## A3 goal and inputs
Propose up to five reusable computational tools for the fixed direction goal.
Use target_file, contract_file, prepare_source_ref, critic_file, critic_code_ref,
cases and current_feedback. Inspect relevant assets as needed. In the first inner
round there is no previous-round feedback. Later rounds provide scores/errors,
candidate summaries and selected detailed records. previous_tools lists earlier
inner-round modules that this turn can import. Tool aliases apply to the current
packet; use them rather than remembered bindings from a previous outer round.

## Deliverables
submit.json names candidate folders:
  {"candidates":["proposal_one","proposal_two"]}
Each folder contains tool.py with run(inputs), and card.json, for example:
  {"name":"Scalar estimator","purpose":"Estimate a scalar",
   "method":"Describe the computation and known limitations"}
Generic tool.py interface:
  def run(inputs):
      return {"value":float(inputs["value"])}
If no proposal is supported, submit {"candidates":[],"reason":"Explain why"}.
No critic revision or alternate stage action is accepted.

## Runtime and dependency rules
During real execution public.<name> and bare public API names are injected.
Offline tests can replay only a matching saved public read; actions cannot advance
the simulator offline. Generated tools can use ordinary imports such as
  from tool_round_01_tool_01 import run as previous
Use the actual alias listed in formal_tools or previous_tools. The corresponding
module and its dependencies are present under inputs/dependencies. The controller
resolves imports; no dependency/parent/version/hash declaration is needed.
Tool execution receives public inputs and APIs, not private truth or snapshot
readers. Keep reusable code separate from instance observations stored in inputs.

## Work sequence and optional tests
Inspect useful prior errors and cases, make concrete computational changes, test
representative cases, then save the candidate set once. Use the batch entry directly:
  python inputs/self_test.py A3 outputs/submission --cases all
Or call host self_test with {"cases":["all"]}; the host waits for completion.
The script loads dependencies, fixed cases/references and recorded reads, runs
isolated candidate/case calls and the fixed critic, and saves details separately.
It returns score/READY/coverage/errors; low scores are not runtime errors.
Read direction_state for this direction's frozen current conclusions. A3 must not
change target, preparer, critic, thresholds or cases. Final handoff selects the
original ranking's Top1 across all inner rounds; up to five candidates per round
and previous-round dependency imports remain supported.

The host-generated dependency_graph_file is loader metadata for the complete
frozen closure, including superseded versions needed by allowed tools. Only
formal_tools and previous_tools grant direct selection/import aliases; graph
nodes alone do not grant new selectable tools. Batch score_q uses the same
seed-balanced integer quantization as formal ranking; score is its display value.
Partial or interrupted tests are explicitly marked and are not formal totals.
