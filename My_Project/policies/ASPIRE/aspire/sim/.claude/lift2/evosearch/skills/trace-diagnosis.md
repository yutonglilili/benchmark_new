# Recorded development evidence

Use the supplied trial evidence paths. The Environment response section of
trial_*/summary.txt records program output and completion. Source text in the
same file is not execution output.

trial_*/trace.json is a list of calls. Each entry identifies the function,
arguments, timestamp and duration_ms. Its result may be summarized.
agent_evidence/evidence-index.jsonl identifies operation manifests with
arguments, result, exception and recorded states. Array and image paths
are relative to agent_evidence/. Load NumPy arrays with allow_pickle=False.
Only fields recorded by the selected public tools are available.
