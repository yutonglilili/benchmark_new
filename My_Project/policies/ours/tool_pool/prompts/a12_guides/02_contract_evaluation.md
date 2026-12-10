# a12_guide_design

Goal: align the capability, its actual consumer, and an evidence-supported
evaluation before formally freezing inputs.

1. State the functional outcome and which consumer decision will change. Define
   public inputs available both in replay and real use, output semantics,
   units/frames, normal/rejection behavior, and evidence-unavailable behavior.
   Confirm online input acquisition and invalidation conditions before choosing
   a single anchor or optional context_bindings. Bindings use earlier public
   captures from the same execution and require explicit online inputs; do not
   relax validity conditions merely to collect cases.
2. Distinguish exact computation from quality optimization. Exact computation
   may have a specified function. For quality optimization, fix shared semantics
   and necessary constraints while leaving meaningful method choices to A3.
   Do not convert an unsupported strategy preference into the only valid answer.
3. Separate necessary usability conditions from comparative quality metrics.
   A candidate passing the former must be interpretable by the declared consumer;
   the latter must explain why one legal output is more useful than another.
   Reconcile static consumer guards with the declared contract. A runtime guard
   based on new observations remains legitimate and is a different condition.
4. For each metric, state what candidate output it measures, which independent
   public input or authorized reference supports it, and why a better value changes
   the declared consumer decision. Separate exact mathematical correctness from
   quality optimization. A unique specified formula does not create three different
   functional methods merely by using three implementations. Inspect a small
   relevant sample to confirm availability before preparation.
5. Do not turn a strategy observed in a few successful executions into a universal
   necessary condition without supporting evidence. Historical outcomes label only
   the actions actually executed. Narrow unsupported claims before preparation;
   do not claim that a geometric proxy proves physical task completion.
6. Plan discriminating fixtures: useful versus poorer legal outputs, necessary
   condition failures, missing evidence, and valid rejection. The ordering must
   follow independent functional evidence, not resemblance to one preferred
   implementation. Keep synthetic fixtures separate from real formal cases.

Put these decisions in existing target/use_plan and critic drafts. No separate
design report is required. If a metric is unsupported, revise the unfrozen
design, narrow the honest capability, or choose a different justified problem;
do not manufacture evidence or rename a weak proxy as physical success.
Next: a12_guide_prepare once the input and evaluation design are mutually feasible.

Separate contract legality, necessary usability, local functional completion,
comparative quality and actual action effects. Indispensable functional correctness
must participate in ready through the existing gates; ranking/diagnostics alone
cannot establish completion. Legal and usable outputs may still have ready=False.
Continuous objectives need explicit evidence-based local completion conditions with
units fixed before freezing, not thresholds chosen for easy candidates. Exact
computation may genuinely finish on the first inner round. Score scales belong to
the frozen critic; do not impose a universal score cutoff or compare different epochs.
Measure actual numeric behavior against independent evidence. Labels, explanations
and uncalibrated confidence cannot raise functional scores by themselves. Verify
a label's corresponding numerical/geometric behavior when the contract gives it
meaning. A geometric property does not prove contact, collision freedom, reachability
or task completion. Never substitute private benchmark thresholds for a tool goal.
