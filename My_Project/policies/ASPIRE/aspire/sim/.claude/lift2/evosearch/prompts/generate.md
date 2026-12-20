# Current task: generate the requested Evo population

Read the complete current outputs/task_analysis.md, supplied parent code paths and relevant
inputs/skills files and inputs/api-reference.md. Write eight complete candidates as outputs/iter_NN/candidate_A/code.py through
candidate_H/code.py for the requested generation. In the first generation only, candidate_A
copies Fix verbatim, including its existing docstring and dependency context.
Eight is the target population. A partial population is accepted: keep candidate_A
and any other completed, distinct candidates, and state how many you saved.
Do not create placeholders or duplicate code to fill missing slots. Return the
completed population within this stage's budget; no extra stage is granted to fill it.
Later generations derive from the top three performers across all evaluated generations
(user-confirmed parent scope). Do not add a rule that later A must remain unchanged or must
change. Use distinct hypotheses, not eight small variations of the same failed mechanism.
Each new candidate has a research docstring: Hypothesis / Differs from prior / Expected
failure if wrong. The first-generation candidate_A copy keeps the Fix docstring instead
of adding a new research docstring. This exception does not require later candidate_A
to copy Fix; later A follows the same parent and hypothesis rules as the other candidates.
Do not repeat a strategy eliminated by evidence. Distinguish eliminated ideas from blocked
ideas not yet tested with a new reconfiguration; cross-reference new techniques with such
open hypotheses. Include at least one candidate structurally different from all prior generations.
Use observation-based identity, localization and physically sound motion, not hardcoded
image regions/offsets fitted to the supplied development cohort. Optimize for unseen seeds.
Do not write candidate identity JSON, scores or scheduling records. Save the population
and return; the program evaluates actual candidate files and returns results to this session.
Do not launch or poll the population evaluation yourself. Return the candidate directory
and a short description of the hypotheses; the research docstrings carry candidate details.
New candidates first run in that scheduled population evaluation. Do not smoke-test
them individually through development diagnostics, including copies under /tmp. Their execution
results and any failures return in the next stage for diagnosis; no live candidate
validation is required before handing off this population.
If a supplied parent uses helpers, its adjacent .context.json identifies the saved working
and import directories. Read that saved version; put a new candidate's runtime helpers
beside its code, not in live /tmp. First-generation A retains the Fix dependency context.

Read inputs/research/motion-efficiency.md before writing. For non-prehensile contact tasks read inputs/research/push-contact-tasks.md; for arm obstruction read inputs/research/wrist-rotation-blocking.md.
Each distinct candidate should answer a different question: would its trace teach something different if it fails? Record its parent generation/candidate or “novel” in the research docstring.
Use the public Lift2 signatures and return types in inputs/api-reference.md and inputs/public-source; do not copy LIBERO camera keys or single-arm thresholds into this different robot. Explicitly import NumPy when used, keep depth dimensions and camera transforms consistent, check empty perception results, and call the program at top level.
