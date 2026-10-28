# Current task: repair the initial program's actual runtime crash

Read the current initial code, exact execution error and corresponding trace/summary.
Correct the actual API/runtime failure in outputs/initial_code.py. Consult the public API
and source as necessary. A valid execution with task failure is not a crash and does not
belong to this step. Update outputs/task_analysis.md with the observed crash and
repair, keeping the analysis consistent with the evidence.
Save the corrected file and return a brief explanation of the actual crash and change.
The program will rerun the smoke-test after you return. Do not run a duplicate smoke
test or a seed sweep. This is before shared development repair rounds; do not turn a
runtime repair into a search for a higher task success rate.
