# A2 — Design scores, implement the critic and deliver

Use prepared real inputs and independent evidence to distinguish necessary functional
quality. Declare references and verify their real-case resolution, then implement the
critic and a few examples. Pure mathematical functions may use independent relationships
in public inputs. The reference below gives exact interfaces; do not build another Host
framework or manually wrap ordinary output-quality events.

## Measurements, formulas and useful thresholds

For every necessary consumer result, identify independent truth/relationships and
unacceptable errors. Compare position/distance with appropriate absolute/Euclidean error,
orientation with angular error, classification with independent labels/costs, and planning
with necessary constraints and objective loss. Match entity, frame, unit and time. Geometry,
self-reported residual and prediction do not prove reachability or physical action success.

Use Python/NumPy and issued critic_math functions as code imports, not native tools.
Distances preserve input units, angles are radians, quaternion order follows the interface.
Examples of continuous single-error quality for nonnegative e:
- q=max(0,1-e/e_bad), e_bad>0: e_bad represents functionally unusable error.
- q=1/(1+(e/e_half)**p), e_half>0,p>0. e_half is half-score scale, not arbitrary
  passing tolerance. A normalized component threshold 0<tau<=1 corresponds to
  e_half*(1/tau-1)**(1/p), not an unrelated aggregate scale.
Scales come from consumer needs, reference precision or public function definitions;
do not fit them to current errors. Necessary numerical errors must affect final score.

When necessary functions cannot compensate for each other, min(q_required) is a simple
combination. Use a normalized nonnegative weighted sum only for real tradeoffs. Do not
weight by field count or give large credit for format. If necessary component i is q_bad
and all others perfect, weighted score is at most 1-w_i*(1-q_bad). If total failure still
passes the minimum useful quality, correct the combination; a deduction alone is insufficient.
Equivalent correct discrete answers can tie.

Explain formulas, scales, combination and ready_threshold in scoring.description;
parameters belong in parameters, accessed through api.parameters. No extra calibration
report, required margin or universal 0.9 threshold. Preserve direction/aggregation. Host
uses the fixed quality denominator, exact seed-balanced score and original READY eligibility;
there is no new per-case score gate.

## Fixed interfaces and effects

- classify_case(case,api): evaluation_status/reason based on applicability and necessary
  evidence only, never candidate performance. Only required:true references are available
  here; do not iterate optional references.
- evaluate(output,case,api): finite nonnegative score and measurements; no ready flag.
- check_effect(event,api): pass/fail/unknown, measurements and reason.

case.inputs/context are dicts. api.resolve(name) has available/value/semantic/frame/unit.
Declare references and check availability. event.subjects contains objects with
.inputs/.output/.subject_role, not event.output. checkpoint.operations is a list of
operation dicts whose output retains its actual return type. There is no api.scoring.
Host checks schemas, return protocols and numeric types and handles formal aggregation;
do not implement generic validators, object-store readers or READY machinery.

Use one pure functional measurement function for evaluate and synonymous output_quality.
Pure output effects use output_quality/subject_output_available. Action-dependent effects
use execution_effect with actual actions/post-state and downstream checkpoints; do not
force offline proxies to prove physical success. Necessary errors must affect the final
score/status rather than diagnostics only. Local effect is not whole-task success.
Missing necessary reference must not remove/reweight that component to perfect quality.
Missing optional diagnostics may remain unknown. Return required metrics in their legal
scopes; do not fill missing evidence with zero or mask all errors. Missing necessary
checkpoint/action evidence stays unknown; predictions/synthetic events prove no real action.

## A few independent examples

self_test_cases.json is the existing 1–5 item list. Prefer case_ref + output + independent
expected, without copying prepared inputs/context/refs. Check a normal output and a
plausible, schema-valid output with a necessary function wrong. Add evidence absence,
time boundary or refusal only as appropriate; do not mechanically fill all five slots.
Quality normal/error examples must check final score_min/score_max. For synonymous
output_quality, specify the same example's checker expected status too. Intermediate
measurements alone are insufficient. Other diagnostics may be omitted; defaults
atol=rtol=1e-6 may be adjusted. Expected values come from independent evidence/calculation,
not current critic output. Refusal/unscorable check status without artificial scores.

Host wraps ordinary event/checkpoint/roles/subject; do not call effect_sample manually.
Only action-dependent/joint effects need actual operations/post-state/ordered subjects.
Without action evidence do not expect pass. Use legal synthetic examples if necessary
normal/error/missing/boundary cases cannot conveniently obtain independent expectations
from real cases. Synthetic cases do not prove formal coverage; arbitrary real case_ref
must not be paired with teaching-example answers.

Call self_test({}); it runs selected examples, not preparer, candidates or all cases.
Repair exact reported differences; preserve independent expectations and valid preparation.
Small-example success proves neither exhaustive boundaries nor robot success.

## Delivery and freeze

Deliver target.json, prepare_inputs.py, critic.json, critic.py, self_test_cases.json;
preserve Host's fixed submit.json. The receipt must match final scientific bytes. Do not
add reports, rewrite fixed submit after passing, or rerun unchanged self-tests.
Before acceptance, independent counterexamples may correct scientific design. Only
changed target/preparer require prepare_cases. After acceptance, design, cases/classification,
parameters and threshold freeze. Only explicitly authorized technical repair may edit
critic.py/self_test_cases.json in the original session: add exact failing case_ref/output
and independent expectations, retaining expectations for examples still used. Delivery
and runtime repairs share at most two continuations and the original budget. Low/tied
scores or dissatisfaction never justify scientific retuning.
