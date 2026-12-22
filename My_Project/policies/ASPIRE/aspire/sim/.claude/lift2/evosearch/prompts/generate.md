# Current task: generate the requested Evo population

Read the complete current outputs/task_analysis.md, supplied parent code paths and relevant
inputs/skills files and inputs/api-reference.md. Write eight complete candidates as outputs/iter_NN/candidate_A/code.py through
candidate_H/code.py for the requested generation. In the first generation only, candidate_A
copies Fix verbatim, including its existing docstring and dependency context.
Eight is the target population. A partial population is accepted: keep candidate_A
and any other completed, distinct candidates, and state how many you saved.
Do not create placeholders or duplicate code to fill missing slots. Return the
completed population within this stage's budget; no extra stage is granted to fill it.
Use up to three parents from the preceding generation. Each new candidate
tests a distinct hypothesis. Document its hypothesis, difference from prior code
and expected failure if wrong. Only the first candidate_A is reserved for the
frozen Fix. The controller evaluates that original code and its dependencies.
Use only public observations and tools. Do not fit constants to individual seeds.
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

Use the documented Lift2 API signatures, units and return types. Import any
required libraries and execute the policy at top level.
