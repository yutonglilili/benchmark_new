# Lift2 Evo development replay and live REPL

This interface is available to the Evo Actor only. Use it for the current stage's
diagnosis, not to duplicate scheduled population evaluations. Write scratch code in the bound
scratch_directory (this task's private /tmp); the same directory is Bash's TMPDIR.
Set DEV_SEED to an ID from the current stage's development_seeds in each Bash call;
shell exports do not persist between calls. The examples below use that variable:

```bash
python inputs/replay.py --code "$TMPDIR/probe.py" --seed "$DEV_SEED"
```

During initial exploration, use this for the required perception/prompt checks.
After population evaluation, use it to inspect evaluated policies or observations
that the recorded evidence cannot resolve. A new candidate's first test belongs
to the scheduled population evaluation; copying it to /tmp for a smoke run does
not make it a post-evaluation diagnostic. Finish writing candidates and return
the population before investigating their results.

Use the normal foreground Bash call for a diagnostic result needed by your next step.
The foreground wait defaults to 120 seconds and can be set up to 600 seconds.
If the command is still running, Bash returns its background job and output paths;
use those paths to collect this same replay's completion instead of launching it again.
An automatically backgrounded command has 1800 seconds from that handoff to finish.
The JSON reply gives summaries and the published evidence path. If Bash reports
truncated output, read its stdout_file before parsing it as a complete JSON document.
The diagnostic seed must belong to the bound development_seeds list. Never infer
permission from a historical numeric range or use an independent evaluation seed.

For live inspection, pipe Python to `python inputs/replay.py --seed "$DEV_SEED" --interactive`.
Continue with `--interactive --session ID --seed "$DEV_SEED"` and the next snippet on stdin;
variables and scene persist. Use `--close --session ID --seed "$DEV_SEED"` when finished.
A new REPL or full replay starts a fresh scene. Print the values needed to diagnose it.
