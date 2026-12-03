## A4 goal and inputs
Write up to five complete task programs. current_program is Fix in the first
outer round, then the evolutionary best program when one exists. Review the
current candidate catalog, problem_summaries and use plans, real execution summaries,
formal tools, usage statistics and task assets. Try new candidates when useful;
you may freely implement ordinary control logic and call public APIs directly.
Detailed offline case outputs and diagnostics belong only to direction packages.

## Deliverable layout and interface
Save one folder per program under outputs/submission/:
  proposal_one/policy.py
  proposal_one/helpers/scalar.py   # optional ordinary local helper
policy.py exports run_task(public, tools). Import helpers as
from helpers.scalar import estimate. public contains published APIs and .obs.
Generic interface example (not a task solution):
  def run_task(public, tools):
      public.get_env_observation()
      context = tools.latest_observation()
      with tools.effect(context) as scope:
          value = scope.call("trial_w01_p01")
          # Use the value and public APIs to implement this task step.
The actual alias comes from candidates/formal_tools selection_name. Inherited aliases keep their exact frozen versions. New candidates use host
trial_wXX_pXX names; never reinterpret an inherited candidate_01. scope.call(name) applies the frozen preparer to context; scope.call(name,
inputs) supplies an explicit input dictionary instead. Use role="name" for a
combined effect check. Close the interval after the related public actions.
tools.latest_observation() returns the latest SAVED public context; it does not
capture a new image or advance simulation. Obtain a public observation first
when the algorithm needs a new one. Different intervals can use different contexts.

## Work sequence and local checks
Inspect current evidence, design complementary programs, implement, and check
imports/call signatures/control flow with small public stubs. Stubs are only local
interface tests; they do not prove task success. You may import tool_runtime.Runtime
for a local effect-scope stub. Save program folders and program_plan.json as final deliverables.
The controller freezes modules, tools and call metadata. A function/helper you
write here remains ordinary program code, not a newly registered pool tool.
Also write program_plan.json:
{"baseline":"baseline","variants":[
{"folder":"baseline","candidates":[],"relation":"shared_control"},
{"folder":"trial","candidates":["p01"],"relation":"tool_ablation"}],"not_tested":{}}
Variants match all submitted directories, at most five. B is your improved FULL
control program with no current candidates. Each tool variant should share its
control strategy with B and change only meaningful input/output consumption;
ordinary shared helpers are encouraged. Use joint_test for multi-tool trials,
program_comparison when control strategies differ. Optional tools lists select
formal aliases per variant. Explain every omitted candidate in not_tested.
Provide real input, invocation conditions and output consumption in code and
brief plan use_plan text. Task success takes priority; you may change the whole
program and omit inapplicable candidates with concrete reasons. No unused calls
for usage counts. Local structural check: python inputs/self_test.py A4 outputs/submission.
The host records actual usage and full-cohort comparisons; no usage bonus.

At most five valid distinct programs are accepted. Tool directions do not map
one-to-one to programs; combine or omit tools as useful. tool_usage_file separates
allowed tools from actual calls and effect checks; registration is not usage.
