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
representative cases, then save the candidate set once. For example:
  from self_test import load_case, load_module, bind_recorded_reads
  import json
  packet = json.load(open("inputs/stage_context.json"))
  parameters = json.load(open("inputs/"+packet["critic_file"]))["parameters"]
  case, api = load_case("cases/case_01.json", parameters)
  tool = load_module("outputs/submission/proposal_one/tool.py")
  bind_recorded_reads(tool, case.context)  # only needed for public-read calls
  output = tool.run(case.inputs)
  critic = load_module("inputs/" + packet["critic_code_ref"]["file"])
  score = critic.evaluate(output, case, api)
  json.dumps(score, allow_nan=False)
Read the actual case filename from the current index. Ordinary pure functions
need no public-read binding. Test failures are useful evidence; do not fabricate
results. The host runs its own cases after this turn, without a repair query.
