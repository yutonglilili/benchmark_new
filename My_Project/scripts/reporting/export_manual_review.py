#!/usr/bin/env python3
"""Export each task's best complete fixed cohort for human seed review."""
import argparse
import csv
import json
from pathlib import Path


def export(summary_path):
    summary_path = Path(summary_path)
    summary = json.loads(summary_path.read_text())
    rows = []
    for task in summary['tasks']:
        complete = []
        for candidate in summary['candidates']:
            if not candidate['source_frozen_at_run_start']:
                continue
            for result in candidate['tasks']:
                if result['task'] == task['task'] and result['all_16_evaluated']:
                    complete.append((candidate, result))
        best = max(complete, key=lambda pair: (pair[1]['successes'],
                   Path(pair[0]['run']).stat().st_mtime)) if complete else None
        row = dict(task=task['task'], executed_seed_count=len(task['evaluated_seeds']),
                   witnessed_success_seed_count=len(task['witnessed_success_seeds']),
                   seeds_without_success_witness=task['seeds_without_success_witness'],
                   fixed_program_90_percent_proven=bool(task['fixed_candidates_proving_90_percent']))
        if best:
            candidate, result = best
            run = Path(candidate['run'])
            row.update(best_fixed_successes=result['successes'], fixed_seed_count=16,
                       best_fixed_success_rate=result['successes']/16,
                       best_fixed_failed_seeds=result['failed_seeds'],
                       manual_version=candidate['manual_version'],
                       source_dir=str(run/'manual_source'), run=str(run),
                       failed_reports=[str(run/f"{task['task']}_seed{seed:02d}/report.json")
                                       for seed in result['failed_seeds']])
        rows.append(row)
    completed = [row for row in rows if 'best_fixed_successes' in row]
    successes = sum(row['best_fixed_successes'] for row in completed)
    trials = 16*len(completed)
    result = dict(tasks=rows, aggregate_fixed_cohorts=dict(
        complete_task_count=len(completed), successes=successes, trials=trials,
        success_rate=successes/trials if trials else None,
        interpretation='One fixed program per task, all16seeds per task; different programs '
                       'may be selected for different tasks. This is not an assertion '
                       'that every task reaches90percent or one combined source was validated.'),
        interpretation=[
        'Select one complete frozen program per task; never pool successful seeds across programs.',
        'Successful oracle physical execution witnesses seed solvability, not an unprivileged agent success rate.',
        'A failed program, timeout, or missing witness does not prove a task or asset is impossible.',
        'Development and verification reused these frozen seeds; rates describe these 16 seeds, not unseen seeds.'
    ])
    out = summary_path.parent
    (out/'best_fixed_programs.json').write_text(json.dumps(result, indent=2, ensure_ascii=False)+'\n')
    columns = list(dict.fromkeys(key for row in rows for key in row))
    with (out/'best_fixed_programs.csv').open('w', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=columns)
        writer.writeheader()
        writer.writerows({key: json.dumps(value, ensure_ascii=False) if isinstance(value, list)
                         else value for key, value in row.items()} for row in rows)
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('summary', type=Path)
    args = parser.parse_args()
    result = export(args.summary)
    print(json.dumps(dict(tasks=len(result['tasks']))))
