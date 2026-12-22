# Programmatic Lift2 EvoSearch

Each task has one persistent Evo session. First-generation analysis and generation use `prompts/initial.md` plus `prompts/generate.md` in one invocation. Later generations use `prompts/iterate.md` plus `prompts/generate.md`; research continues within that invocation after feedback.

All selected tasks enter Evo for at most five generations. After evaluating a population, if any candidate completes every development seed, the Coordinator freezes a successful candidate and ends evolution early. Request eight code candidates; generation-zero A copies Fix verbatim. Later populations derive from the top three candidates of the immediately preceding generation. Candidate files and research docstrings are the Agent artifacts; program identity and results belong to execution. The evaluator discovers actual candidate files, errors on none and evaluates fewer than eight without a metadata repair loop.

After development-all-success or the fifth generation, finish diagnosis without generating another population. Rank composed-task candidates by whole-task success rate and then mean progress, preserving stable order on ties. The cross-generation check compares the best such score with the best historical candidate_A score; otherwise freeze Fix. Do not force later A to remain Fix or force it to change. Reports disclose this comparison baseline's actual provenance.

After freezing, finish development diagnosis and promote only development findings.
The shared Benchmark evaluates frozen Fix and Evo on the configured validation
partition, selecting by whole-task success rate then mean progress. Exact ties favor Evo.
Only the validation winner runs on the configured evaluation partition. Request
reporting-only findings afterward; the other policy's held-out outcome stays unknown.
Missing validation leaves the phase incomplete and cannot be replaced with held-out
scores. ASPIRE and Ours evolution have independent run identities and output roots;
reusing a completed Fix does not merge their model sessions, budgets or results.

Each free slot takes the next pending task. A task keeps its initial Evo skill snapshot across generations and resumes. After development diagnosis, the Coordinator may publish findings for subsequently dispatched tasks. The evidence schema and development replay interface are the only research references. Only observation probes and replays of already evaluated candidates are available during Evo research on one configured development seed per run.
