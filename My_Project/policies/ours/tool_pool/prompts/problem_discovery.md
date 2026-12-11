# A1 — Identify consequential and feasible tool improvements

Find zero to three supported reusable capability gaps. Your output defines the
problem, tool function, intended consumer and suggested I/O. A2 finalizes executable
I/O and evaluation; A3 implements candidates. Do not write their artifacts.

1. Start from the supplied task, current program, official results, tool catalog and
   previous preparation/use summary. Identify a consequential unresolved consumer
   decision. Do not refetch these same facts before using them.
2. Inspect relevant execution fragments: actual input, tool output, consumer decision,
   downstream action and observed outcome. Read a useful success/failure comparison
   together when available. Match each trace to its own executed source/version.
3. Separate integration defects from capability gaps. Ignored results, wrong call
   arguments or ordering belong in integration_note for A4. Reusable estimation,
   selection, planning or recovery that would change the consumer can justify a new
   tool or revision, even when lower-level APIs exist. An uncalled tool is untested;
   low task success or unknown effects alone do not establish a tool defect.
4. State the useful function, available public inputs with timing/units, meaningful
   outputs and how the consumer would use them. Check actual offline dependency
   availability. Do not require private references or unavailable live queries as
   candidate inputs. Leave algorithm choices and final schema to A2/A3.
5. Once the function, consumer, evidence and feasible input path are clear, submit.
   Read more only to resolve a specific uncertainty that could change this decision.
   Do not continue browsing the whole runtime or all past records for confidence.

Prefer an evidenced bottleneck to a trivial wrapper chosen because it is easy to
score. Earlier READY is not proof of real action success. Conversely, an API name
alone does not prove the needed capability exists. Preserve the task's real goal;
no hidden benchmark success thresholds are available or needed.

Submit only outputs/submission/problems.json using the injected production example:
a JSON object containing problems, never a bare array. Use consecutive p01..p03,
exact Q, problem, use_plan, tool_goal and evidence_refs. tool_goal I/O is a suggestion.
Zero problems is valid when the existing capabilities suffice or the supplied facts
do not support a useful feasible new goal; then include the required nonempty
integration_note naming the concrete code correction or evidence limitation.
Do not fill a quota and do not use zero to avoid examining a supported capability gap.
No critic, prepare_cases, self_test, candidate code or separate report. Submit and stop.
