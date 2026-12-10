# a2_guide_prepare

Goal: faithfully extract online-reproducible inputs from this problem's source set.

1. Complete target.json and prepare_inputs.py using the published format. The default
   preparer receives one decoded public anchor context. Declared context_bindings may
   supply bounded earlier public captures from the same execution. Earlier availability
   does not establish current physical validity. Never use future outcomes or private
   references as tool inputs.
2. Return the input_schema dictionary directly. InputUnavailable is for genuinely
   missing required public inputs or a declared incompatible domain. Preserve difficult
   legal inputs, sparse observations, ambiguity and empty candidate sets when the tool
   is intended to process or reject them. Extraction must not solve the tool's decision
   or filter failures into an artificially easy dataset.
3. Call native prepare_cases({}). Host uses the bound direction source index and the
   existing deterministic ordering/quotas. A diagnostic preview or handpicked subset
   is not the formal case set. Do not run all cases through a duplicate local CLI first.
4. Inspect attempted/retained counts, seed coverage, exclusions and binding/reference
   availability before reading large values. Use exact returned case queries. Missing
   evaluation evidence is not a reason to fabricate a tool rejection. Preparation
   coverage does not establish score, READY or task success.
5. Correct extraction or input representation if necessary, prepare a new version,
   and use only the current matching version. An input change invalidates old check
   receipts. A stale bundle must not be presented as the current draft.

Use the same public_context projection offline and online. Host reference-binding
metadata is not a required business input. Respect real public observation fields,
units, frames and declared temporal bindings. Do not guess storage paths, substitute
invented values or decode already-decoded public data again.

Historical outputs are baseline evidence. A different candidate output cannot inherit
the historical old action's physical result as its counterfactual outcome. Synthetic
calibration data belongs in fixtures, not the formal real-case denominator.

If essential inputs or evaluation evidence truly do not exist, submit blocked after
documenting the concrete checked limitation. Otherwise continue to a2_guide_critic.
Final Host acceptance, not this preparation preview, freezes the evaluation.
