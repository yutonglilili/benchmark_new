# Programmatic Lift2 EvoSearch

Each task has one persistent Evo session. First-generation analysis and generation use `prompts/initial.md` plus `prompts/generate.md` in one invocation. Later generations use `prompts/iterate.md` plus `prompts/generate.md`; research continues within that invocation after feedback.

All selected tasks enter Evo for at most five generations. After evaluating a population, if any candidate completes every development seed, the Coordinator freezes a successful candidate and ends evolution early. Request eight code candidates; generation-zero A copies Fix verbatim. Later populations derive from historical top three. Candidate files and research docstrings are the Agent artifacts; program identity and results belong to execution. The evaluator discovers actual candidate files, errors on none and evaluates fewer than eight without a metadata repair loop.

After development-all-success or the fifth generation, finish diagnosis without generating another population. Rank composed-task candidates by mean progress and then whole-task success rate, preserving stable order on ties. The cross-generation check compares the best such score with the best historical candidate_A score; otherwise freeze Fix. Do not force later A to remain Fix or force it to change. Reports disclose this comparison baseline's actual provenance.

Run frozen Evo on evaluation seeds 9–16 even when development success is zero, then request findings using the frozen selection and Stage 2 summary. Separately compare Fix/Evo on validation seeds 5–8 by mean progress, then whole-task success rate; ties favor Evo. Both already have held-out results. Missing validation leaves the phase incomplete; never select using held-out outcomes.

Technical companion files provide diagnosis and generation techniques, not scheduling rules. Agent replay/REPL access is restricted to development seeds 1–4, with no fixed one-batch/four-request diagnosis interface.
