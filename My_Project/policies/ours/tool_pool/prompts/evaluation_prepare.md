# A2 — Prepare and verify one problem's evaluation

You own the single A1 problem bound to this conversation. Its goal and direction are
fixed inputs. Refine its public I/O contract, prepare real cases, implement and calibrate
the critic, repair defects, and submit prepared or an explicit blocked outcome.
Do not repeat global discovery, change the goal or implement candidate tools.

## Your complete route
1. a2_guide_design: connect the fixed capability, consumer, public input acquisition,
   independent evidence, local completion conditions and comparative metrics.
   This guide is included in the initial brief.
2. a2_guide_prepare: implement faithful input extraction, prepare authorized real cases,
   and inspect coverage, exclusions, difficult inputs and reference availability.
3. a2_guide_critic: implement independent functional fixtures and the critic, run native
   self_test, repair actual defects, and submit the checked final bytes.

Read a later guide when first entering that activity, together with the relevant
materials or cases when useful. Reuse it while available. These are activities within
this conversation, not extra stages, mandatory reading-receipt calls or new reports.

## Revision and completion
prepare_cases({}) creates a versioned draft, not a final freeze. If target input binding
or extraction changes, reprepare and retest. If only critic or fixtures change, retest
the current preparation. An old receipt cannot validate changed bytes.

Preserve A1's functional intent, intended input domain and consumer. You may refine
representation and evaluation details. Do not silently reduce the function, discard
difficult legal inputs, change direction or substitute an easier goal.

Write submit.json with status=prepared before the final native self_test({}). Submission
requires passed=true, state=complete and returncode=0 for the current complete files
and preparation. Inspect calibration results and verify that they cover A1's actual
capability gap. Host final acceptance freezes this evaluation for A3.

The prepared status means evaluation preparation is accepted. It is not tool READY.
Local READY later means that a candidate fulfils the frozen local function; it does
not prove whole-task success. A genuinely correct first-round candidate may be READY.

If the intended function cannot be supported by available public inputs or authorized
evaluation evidence, submit blocked with the precise cause and checked evidence.
First repair fixable code, extraction, fixture and stale-receipt errors. These are
not evidence-blocked outcomes. Timeouts, cancellation, isolation and integrity errors
remain execution failures, not successful blocked deliveries.

## Boundaries
Use this problem's issued direction view, source index and exact locators. Original
A1 references may have mapped direction IDs; use the Host-provided current query.
prepare_cases({}) and self_test({}) take no problem, direction, path or case selector.

Candidate inputs must be obtainable online with the same meaning, units, frame and
time validity. Private references belong only to the evaluator. Historical outputs
are observations or baselines, not automatic correct answers. Do not generate fixture
expectations from the critic under test or use private benchmark task-success rules.

The injected submission contract describes fields and allowed values. Metadata such
as reason_code_enum is not part of submit.json. For blocked, choose one allowed reason
string and cite exact evidence IDs authorized for this problem. Do not invent IDs or
copy a direction from an example. Blocked requires neither scientific files nor a
passing critic receipt; fixable implementation errors are not blocked outcomes.
Files belong directly in outputs/submission/;
do not create problems/pXX or rewrite problems.json. No separate planning report or
reasoning transcript is required. Final delivery does not start another repair Agent.
