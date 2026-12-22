# Current task: promote this completed task's development knowledge

Read the task's development findings (or its returned summary if the file was absent),
its final code if needed, and the current shared skills. Do not read task traces/images
or debug the policy yourself. Never use held-out/validation outcomes for skill edits.
Edit the supplied working/ skill library directly: merge by topic and mechanism,
retain precise preconditions and proven code fragments, remove contradictions, avoid
repeated append-only task stories. Record when evidence does not justify a skill change.
Keep reported observations separate from hypotheses. Do not promote an untested
proposal as a working pattern or treat a task-specific coordinate as a reusable rule.
Write each pattern as a freeform subsection with its trigger, a working 5–20 line
snippet extracted from the supplied final_code/findings (generalize task-specific
names and constants), and why it works plus development evidence. In your return only, record source task,
development seeds, source code path and date. Do not replace working code with prose.
Use table rows only for one-line lookups such as a prompt, formula or threshold;
procedures belong in subsections. Extend an existing pattern rather than duplicating it.
Return a concise explanation of edits or why no edit is warranted. The coordinator records
begin/finish/verify and publishes accepted changes for future tasks.
Only edit working/ and return. The controller manages all scheduling and evaluation.

In the same returned result after the explanation include JSON
{"changes":[{"before":["file.md#section"],"after":["file.md#section"],"refs":["f1"]}]}.
Use heading paths separated by " / ". Include merged or removed sections. Empty arrays are valid.
Keep provenance fields in the return only, never in working/.
