Design the evaluation for the issued tool goal.
1. Identify what the consumer needs the tool to compute or decide. Inspect a few
   relevant real input/output records and the available reference capabilities.
   Historical outputs are observations, not automatically correct target answers.
2. Separate public tool inputs from evaluator-only evidence. For each important
   functional property, identify an independently measurable quantity and its source.
   A field copied from the candidate is not independent verification of its truth.
3. Define a higher-is-better score with a clear formula, units/scale and meaningful
   penalties for functional defects. Use the supplied numerical primitives where
   applicable. Do not replace the tool goal with schema compliance or self-reports.
4. Set and justify ready_threshold for the seed-balanced aggregate score. This is
   a tool-function standard, not the benchmark's hidden task-success threshold.
   Put the explanation in critic.json.scoring.description and existing declarations.
5. Identify representative functionally adequate and inadequate normal outputs
   with independent expected measurements/scores for later paired self-tests.

Use only evaluation claims supported by the available evidence. If source inspection
exposes a gap, correct the extraction or evaluation design within the same goal.
Do not bulk-prepare unrelated material or add a separate design document.
