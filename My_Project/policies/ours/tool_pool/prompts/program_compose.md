## A4 goal and inputs
Write up to five complete task programs. current_program is Fix in the first
outer round, then the evolutionary best program when one exists. Review the
current candidate catalog, compact direction rankings, real execution summaries,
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
          value = scope.call("candidate_01")
          # Use the value and public APIs to implement this task step.
The actual alias comes from candidates/formal_tools selection_name. The complete
current tool catalog is frozen for this program; aliases may be computed at run
time. scope.call(name) applies the frozen preparer to context; scope.call(name,
inputs) supplies an explicit input dictionary instead. Use role="name" for a
combined effect check. Close the interval after the related public actions.
tools.latest_observation() returns the latest SAVED public context; it does not
capture a new image or advance simulation. Obtain a public observation first
when the algorithm needs a new one. Different intervals can use different contexts.

## Work sequence and local checks
Inspect current evidence, design complementary programs, implement, and check
imports/call signatures/control flow with small public stubs. Stubs are only local
interface tests; they do not prove task success. You may import tool_runtime.Runtime
for a local effect-scope stub. Save only program folders as final deliverables.
The controller freezes modules, tools and call metadata. A function/helper you
write here remains ordinary program code, not a newly registered pool tool.
No integration plan, deployment manifest, binding IDs, hashes, dependency lists
or coverage declarations are required. The host records actual tool use.

At most five valid distinct programs are accepted. Tool directions do not map
one-to-one to programs; combine or omit tools as useful. tool_usage_file separates
allowed tools from actual calls and effect checks; registration is not usage.
