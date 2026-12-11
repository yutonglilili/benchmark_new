# A2 — Prepare real inputs

Understand the consumer's necessary function and independent evidence, then transform
public records into tool inputs. Use the problem, consumer, authorized contracts and
direction work package. The reference below specifies target, bindings and preparer.
No critic.json or design report is needed before preparation.

1. Identify what changes the consumer's next action and which errors make the result
   unusable. Find independent public inputs, mathematical relationships or authorized
   references. Confidence/residual, complete fields and a reason do not prove function;
   predicted poses do not prove an action occurred. Full formulas follow real preparation.
2. Read a few relevant records to verify paths, types, entities, units, frames and times.
   material_fields selects decoded context keys: returns are in observation, arguments
   in args/kwargs. entry_id/seed/outcome/program are separate metadata. input_schema is
   the complete contract; a structure preview is not that contract. Normal/rejection
   schemas are disjoint; unsupported rejection and its handling are null.
3. Write target/preparer. prepare_inputs(context) receives decoded public values and
   returns the schema's dict. Private evaluation references must not enter tool inputs.
   Raise InputUnavailable only for missing necessary public data or actual inapplicability,
   never hard inputs, historical failures or expected low scores. Do not hide code errors.
4. Call prepare_cases({}). Use returned current facts; if insufficient, query
   packet_read({"sections":["prepared"],"fields":["version","summary","preview","preparation_contract"]}),
   then batch exact case_ref reads for necessary inputs/context. Public cases are readable
   without critic.json. Check counts, exclusions and independent evidence sources. Verify
   declared references later with authorized diagnostics: catalog support does not prove
   case availability; not_configured does not mean evidence is absent.
5. Correct extraction, bindings or evidence design before freezing. Only target/preparer
   changes require new preparation; critic/example edits reuse valid inputs. Do not
   fabricate gold or let synthetic examples conceal absent formal evidence.

## Public history and time

Declare context_bindings only when the function needs history; specify exact operations,
required, freshness and invalidation. Host selects the nearest strictly earlier returned
public capture in the same execution, without falling back past invalidating actions.
public_call_gap counts public calls after binding until the current anchor completes.
**For the same anchor, a larger gap is earlier.** Do not compare gaps across anchors.
Equal gaps prove neither equal capture identity nor strict time order. Different roles
with the same selector can resolve to the same capture; check actual identity when two
observations are necessary. Online consumers must explicitly provide business inputs;
Host paths and acquisition counters are not automatically public inputs. scope.call(alias,
inputs=...) does not automatically collect history. Do not declare Host-derived input_delivery.

## Classification and next activity

In-domain inputs with necessary independent evidence are quality, including difficult
and historical failures. Public applicability requiring refusal is expected_rejection.
Missing necessary evaluation evidence is unscorable, not refusal. Host classifies all
formal cases; do not use self-test to sweep the preview or filter by candidate performance.

Leave target/preparer consistent with the prepared version and read the critic guide.
No intermediate report or fixed call count. If evidence cannot support the function,
preserve the limitation and correct the design; blocked work is not a prepared delivery.
