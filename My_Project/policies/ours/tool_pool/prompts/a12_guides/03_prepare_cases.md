# a12_guide_prepare

Goal: prepare the real cases from the authorized source set without changing
the scientific question to fit convenient data.

1. Complete problems.json, target.json, and prepare_inputs.py consistently.
   The default preparer receives one decoded anchor public context. A target with
   context_bindings additionally receives public_bindings selected by Host from
   earlier public captures in the same execution. Each binding has an explicit
   availability status and ordering evidence. Earlier availability does not prove
   current physical validity. Do not invent captures, use future results, cross
   executions or replace missing values with fabricated defaults.

   Return the input_schema dictionary directly. Use the declared binding validity
   conditions and report unusable evidence through InputUnavailable. The online
   consumer of an explicit-input tool must obtain the same business fields and call
   scope.call(alias, inputs=...). Automatic single-context preparation does not
   assemble these historical bindings at runtime. Do not implement a candidate
   algorithm in the preparer or leak private references.
2. Use the complete originally authorized preparation sources. The sampled
   execution-record package is for diagnosis, not a replacement formal case set.
   InputUnavailable means required evidence is genuinely absent or unusable;
   it must not discard difficult but valid cases.
3. Before invoking preparation, check that the declared inputs can support the
   planned output semantics and evaluation evidence. This is the last editable
   contract check, not a new approval or report.
4. Call native prepare_cases for the completed problem. Inspect coverage,
   exclusions, and the actual frozen status. An ok flag alone does not establish
   a freeze. Only after a verified freeze, read a relevant frozen case preview
   through its issued query. Coverage is neither a quality score nor READY.
5. After the first successful preparation, keep the problem/use_plan, public I/O,
   preparer, and case identity unchanged. Use the frozen case loader/codec;
   do not reconstruct private storage references or silently invent defaults.

If preparation fails before freezing, inspect the actual extraction/contract
defect or missing evidence. Repair a supported defect and retry, or revisit
diagnosis/design while still unfrozen. Do not query nonexistent frozen cases.
If a frozen design later proves
scientifically unsupported, report the limitation through the existing failure
path instead of silently changing inputs or filtering cases.
Next: a12_guide_critic only after this problem has a verified freeze. Reuse this guide for later
problems; do not reread it merely because the problem ID changes.
