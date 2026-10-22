# Analyze the completed offline tests and retain useful tool candidates

Read the indexed report files for every candidate's actual output, errors,
diagnostics, source and unknowns. Summaries locate evidence; full arrays remain in
those files for numerical analysis. Compare with the baseline and retained versions on the
same public inputs. Use supplied SnapshotScene facts, your knowledge and the
recorded history to judge this direction's goal. You may run numerical analysis
and save analysis.py/analysis.json; do not start a simulator or a robot policy.

Select at most maximum_retained eligible candidates from the complete pool,
including prior retained candidates when still useful. Keep the best-supported
versions and meaningful alternatives with distinct tradeoffs. Do not select the
latest merely because it is latest, or fill three slots without evidence.
Executable/schema-valid is not a quality improvement. Unknown measurements stay
unknown; new physical outcomes cannot be inferred from an old terminal snapshot.

Write selection.json:
{"selected":[{"version":"supplied evaluated version",
 "reason":"goal-relevant offline evidence and comparative advantage",
 "limitations":"untested effects or remaining risks",
 "evidence_refs":["exact supplied case/execution ID"]}],
 "action":"continue|deliver|return_to_outer","reason":"why this decision",
 "remaining_problem":"specific local deficit",
 "next_change":"concrete new change unlike already tested attempts",
 "offline_test":"how existing inputs/facts can distinguish that hypothesis"}
Use an empty selected list if no eligible candidate is worth delivering.
If all submissions failed syntax or metadata checks, inspect the supplied errors
and decide whether a concrete correction is worth the remaining offline rounds;
an empty pool does not by itself require abandoning the direction.
Reasons and limitations also inform the outer developer: describe mechanisms,
relative findings and public evidence references without copying private instance
coordinates, identifiers or raw snapshot values into those explanations.

Continue only with a concrete remaining problem and new testable change, within
rounds_remaining. A round without improvement may continue with such a hypothesis;
having three candidates is not a reason to stop. Deliver when local results are
sufficient or no worthwhile new change remains. The controller enforces the round
limit. Return to the outer developer when new public observations or caller/output
capabilities are necessary; include handoff with the boundary_repair schema from
the generation stage. Retain any useful candidates alongside that request.
