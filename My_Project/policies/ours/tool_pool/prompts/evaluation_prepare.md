# A2 — Define and prepare one useful tool evaluation

Your input is one A1 problem, its intended consumer, the direction execution
materials, and the published public/offline/reference capabilities. Your job is
to finalize a feasible tool contract and implement an independent functional
critic. A3 will implement candidate tools after you finish.

Work in this order:
1. Design: establish the useful capability, available inputs, independent
   evidence, functional score, and minimum useful READY threshold.
2. Prepare: implement the final input contract and extractor, run prepare_cases,
   and check that the actual prepared data support the intended measurements.
3. Implement and verify: write the critic and real-call effect rules, check a
   few meaningful examples through self_test, correct specific errors, submit.

The design guide and its format reference are supplied initially. At the next
steps, read the complete prepare or critic guide through its issued query unless
already available in context. Continue in the same A2 conversation.
Use already supplied facts; retrieve only a specific
missing fact that can change the contract, measurement, or implementation.
Batch related reads. Do not reconstruct the object store, codec, or evaluator.

Final files: submit.json, target.json, prepare_inputs.py, critic.json, critic.py,
and self_test_cases.json. Use the exact issued schemas and entry points.
A1's I/O is a proposal; your final target is authoritative, while preserving
the required capability and consumer. Do not weaken the goal to simplify scoring.

The score must measure useful function. Legal JSON, output existence, candidate
confidence and self-reported measurements do not independently prove function.
Implementation self-test is not candidate quality and never grants READY.
Host scores the full frozen case set and applies the frozen aggregate threshold.

Use at most five implementation examples. No additional calibration platform,
full-case fuzz campaign, candidate implementation, or candidate execution is
required. Do not implement or execute A3 candidate tools.
Final-delivery and runtime technical repairs share the existing two
continuations and the original A2 budget. Low candidate scores or ties are not
permission to change the frozen evaluation.

Use write_files({"files":[{"path":"outputs/submission/target.json","content":"..."},
{"path":"outputs/submission/prepare_inputs.py","content":"..."}]}) for coherent initial creation.
Create critic configuration, code and examples together when their design is settled.
Every target is checked before saving; inspect per-file saved and syntax results.
This is not a transaction or a functional test. Use edit_file for focused corrections.
Read the relevant public records, dependency contracts and reference availability in
one work batch; independent native reads may be issued together.
