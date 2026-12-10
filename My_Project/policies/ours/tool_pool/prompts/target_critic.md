# A12 — Diagnose capability needs and define trustworthy offline evaluations

You are responsible for one outer-round analysis in this conversation. Determine
whether the current task program needs integration changes, improved existing
tools, or new reusable capabilities. Submit zero to three justified problems.
For each selected problem, prepare the real fixed cases and complete its frozen
evaluation contract. Do not implement candidate tools, task programs, or Pool edits.

## Your complete route
1. a12_guide_diagnose: match current evidence to its executed program and choose
   integration repair, tool revision or a reusable decision capability. Existing
   APIs do not alone prove decision capability sufficiency. This guide is provided below.
2. a12_guide_design: define the consumer, public I/O, necessary conditions,
   comparative metrics, and the evidence required to evaluate them.
3. a12_guide_prepare: implement the extraction and formally prepare the real cases.
4. a12_guide_critic: implement the evaluation and independent fixtures against
   the prepared contract, run native checks, fix actual defects, and submit.

Use the direct guide entries provided with this stage. Read a guide when you
first enter that activity, together with the relevant evidence or authoring
reference when possible. Reuse it for other problems in this conversation;
reload only when it is unavailable or a concrete rule needs clarification.
These activities do not create new sessions or additional required reports.

If no new capability problem is justified, submit problems=[] with a short
integration_note and follow a12_guide_diagnose's direct-submit path. Host validates
the empty manifest and the short note; no scientific self-test is applicable. Do not create
dummy cases or critics. Reassess this decision in each outer round.

## Final deliverables
outputs/submission/problems.json, with consecutive p01..p03 when nonempty.
For every selected problems/pXX/: target.json, prepare_inputs.py, critic.json,
critic.py, and critic_fixtures.jsonl. Use existing optional notes only when useful.

## Boundaries that always apply
Reason from the natural-language task, public observations, exact authorized
interfaces, and permitted feedback. Do not request private benchmark success thresholds or hidden scorer
state, or use private task-scoring implementation as authoring input.
The record package contains evidence; this stage's guides contain instructions.
The first successful preparation freezes problem/use_plan, public I/O, preparer,
and real cases. Never alter them to hide a later evaluation defect.
The default is one public anchor context; optional context_bindings supply bounded
earlier public captures from that execution under the published prepare protocol.
Host derives explicit input delivery for combined contexts; the real consumer
must obtain the same public business inputs. Earlier data is not necessarily current.
Private references remain in the authorized evaluator path, never in candidate
inputs. Missing evidence is not evidence of a successful candidate.
Local READY establishes the declared capability only, not complete task success.
Deliver concise decisions and executable artifacts, not private reasoning text,
reading receipts, or a separate plan. Submit after the checks applicable to your
chosen path; program-only submissions receive Host manifest validation.

Public business contexts use the same projection in development, validation and
heldout; Host frame/stamp binding metadata stays outside tool inputs. Define local
functional completion separately from legality/usability, preserve difficult legal
inputs through prepare→classify, and test offline/online local quality against
independent answers. No additional rounds, score cutoff or task-private thresholds.
