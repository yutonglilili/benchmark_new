## A4 — Compose and improve task programs

Your primary objective is to produce the most reliable complete control programs
for the current task, within the existing official execution contract. You may
improve any part of the program: perception use, motion and manipulation logic,
control flow, recovery, parameters, and use of available tools.

This outer round has already invested in up to three newly evolved candidate
skills. Treat these candidates as first-class tools, not merely as reading
material. Start by reading each candidate's **reusable functionality** and the
A12 `use_plan`; identify what public observations it needs, what it returns,
and how that return could change a meaningful decision or physical action in
this task. Prefer genuinely integrating suitable new candidates when doing so
can help accomplish the task. The candidates are available now even though
they have not been promoted into the formal skill pool.

For a proposed use, obtain the required real public input, call the exact
published tool alias, and consume the returned value in subsequent control.
When an effect checker applies, use the existing tools.effect scope to relate
the tool output to the actual public actions. Merely importing a tool, having
it in the registry, or calling it and ignoring its output is not useful
integration. A candidate may be inapplicable; do not force a meaningless call
or weaken a better task strategy to increase usage counts.

Submit **one to five** distinct, runnable, full programs in separate folders:
  <proposal_name>/policy.py
  <proposal_name>/tool_requirements.json
  <proposal_name>/helpers/*.py       (optional)
Each policy.py defines run_task(public, tools).

Use your program slots deliberately. Prefer a small set of substantive,
task-relevant hypotheses; you may compare alternative ways to use a candidate,
a meaningful program-level control change, use of an existing tool, or a
candidate combination. A shared baseline and formal tool ablations are
**optional**, never mandatory. Do not generate unrelated variants just to
reach five programs. If different programs change both the skill and the
control strategy, do not describe their score difference as proof of a tool's
independent causal contribution.

Use the frozen tool aliases and signatures in the authorized catalog. Previous
incumbent bindings remain fixed. Public APIs may be called directly and
ordinary local helpers remain program code, not registered pool tools.

Inspect relevant evidence and code once, implement the chosen programs, and
run the supplied mandatory program contract check with self_test({}). A local stub is not a
physics simulation; do not build a substitute simulator or reinterpret
local checks as task success. The official development execution and
scoring are performed by the host after submission.

Deliver only the complete program folders, then stop. Do not redo A12 problem
selection, revise A3 candidates/critics, maintain the pool, or perform
another stage's work. No new policy-reward or tool-usage bonus exists.

Use task_packet for program locations, candidate I/O/use_plan, exact aliases,
results and relevant failures. Read linked source only for the next concrete edit. current_program is the incumbent;
candidates are this outer round's Top1s and formal_tools are active library skills.
Call scope.call using the exact published selection_name (trial_wXX_pXX for a new
candidate); inherited aliases retain their exact versions. tools.latest_observation()
returns the normalized saved public context with its original capture metadata.
Save it immediately after the relevant public observation, before another API
call changes the latest context. Use that saved context for the frozen preparer:
    observation = public.get_object_pose(query)
    context = tools.latest_observation()
    with tools.effect(context) as scope:
        value = scope.call(alias)
        # Consume value in task decisions/public actions inside this interval.
The live API may return Open3D geometry objects while saved contexts carry their
numeric dictionary representation. Do not replace geometry with None through a
hand-written JSON converter or invent entity/camera/frame metadata. The existing
context interface already preserves the representation used by offline cases.
Mandatory final check: self_test({}); the CLI is a debugging tool only.
It shares layout/signature/helper/dependency checks with Builder, without executing
robot actions or guessing dynamic scope.call names. Passing does not prove task success.

Each tool_requirements.json must contain {"aliases":["exact_selection_name", ...]}.
Declare the generated tools this program may call, including conditional branches;
variables and dynamic access to scope.call are allowed for declared versions. Use
{"aliases":[]} when no generated tool is needed. Choose from the full authorized
catalog; do not list the entire pool as insurance or force every candidate into a
program. The host freezes exact versions and preloads them before policy actions.
An undeclared actual call is a program dependency error. Declarations are possible
uses; only Monitor's actual calls demonstrate use. Consume useful tool outputs in
task decisions/actions. Public API calls need no generated-tool declaration.
