"""Recompute archive summaries from included CSVs; standard library, read-only."""

import csv
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TASKS = ("task_15", "task_12", "task_11")


def rows(relative_path):
    with (ROOT / relative_path).open(encoding="utf-8-sig", newline="") as source:
        return list(csv.DictReader(source))


def main():
    heldout = defaultdict(Counter)
    for row in rows("results/heldout_per_seed_all_methods.csv"):
        count = heldout[row["method"], row["task"]]
        count["trials"] += 1
        count["successes"] += row["success"] == "True"
    print("Heldout (task_15, task_12, task_11; total)")
    for method in ("ours_20261208", "ours_20261207", "ours_20261202", "aspire"):
        counts = [heldout[method, task] for task in TASKS]
        successes = sum(count["successes"] for count in counts)
        trials = sum(count["trials"] for count in counts)
        cells = [f'{count["successes"]}/{count["trials"]}' for count in counts]
        print(f"{method}: {', '.join(cells)}; {successes}/{trials} ({successes/trials:.2%})")

    print("\nOurs tokens from individual stages")
    stages = rows("tokens/ours_agent_stages.csv")
    for version in ("current", "previous", "older"):
        selected = [row for row in stages if row["version"] == version]
        tokens = sum(int(row["total_tokens"]) for row in selected)
        partial = sum(row["usage_incomplete"] == "True" for row in selected)
        prefix = ">=" if partial else ""
        print(f"{version}: {prefix}{tokens:,}; stages={len(selected)}, incomplete={partial}")

    aspire = rows("tokens/aspire_agent_stages.csv")
    evo_tokens = sum(int(row["total_tokens"]) for row in aspire if row["phase"] == "evo")
    print(f"ASPIRE Evo including coordinator: {evo_tokens:,}")

    trials = rows("results/current_trials.csv")
    print("\nCurrent executions:", dict(Counter(row["phase"] for row in trials)))
    print("Execution success:", sum(row["execution_success"] == "True" for row in trials))
    print("Policy timeouts (300s):", sum(row["policy_timeout_300s"] == "True" for row in trials))


if __name__ == "__main__":
    main()
