"""Read-only recomputation using archive CSV/JSON files and Python stdlib only."""

import csv
import json
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LATEST = 'ours_20261208_latest'
TASKS = ('task_15', 'task_12', 'task_11')
VERSIONS = (LATEST, 'ours_20261208_early', 'ours_20261207', 'ours_20261202')


def rows(relative):
    with (ROOT / relative).open(encoding='utf-8-sig', newline='') as source:
        return list(csv.DictReader(source))


def main():
    summary = json.loads((ROOT / 'results/summary.json').read_text())
    task_summary = {r['task_id']: r for r in summary['tasks']}
    seed_rows = rows('results/heldout_per_seed_all_methods.csv')
    heldout = defaultdict(list)
    for row in seed_rows:
        heldout[row['method'], row['task']].append(row)
    assert len(seed_rows) == 360
    print('Heldout: task_15, task_12, task_11; total')
    for method in (*VERSIONS, 'aspire'):
        cells, successes = [], 0
        for task in TASKS:
            group = heldout[method, task]
            assert len(group) == 24 and {int(r['seed']) for r in group} == set(range(25, 49))
            count = sum(r['success'] == 'True' for r in group)
            successes += count
            cells.append(f'{count}/24')
            if method == LATEST:
                assert count == task_summary[task]['heldout']['success_count']
                assert {r['program'] for r in group} == {task_summary[task]['selected_candidate']}
        print(f'{method}: {", ".join(cells)}; {successes}/72 ({successes / 72:.2%})')
    for row in rows('results/success_rate_comparison.csv'):
        group = heldout[row['method'], row['task']]
        assert int(row['success_count']) == sum(r['success'] == 'True' for r in group)
        assert int(row['trial_count']) == len(group)

    stages = rows('tokens/ours_agent_stages.csv')
    assert len(stages) == 322
    print('\nOurs native token usage:')
    for version in VERSIONS:
        selected = [r for r in stages if r['version'] == version]
        tokens = sum(int(r['total_tokens']) for r in selected)
        partial = sum(r['usage_incomplete'] == 'True' for r in selected)
        for row in selected:
            assert int(row['input_tokens']) + int(row['output_tokens']) == int(row['total_tokens'])
            assert int(row['cache_hit_input_tokens']) + int(row['cache_miss_input_tokens']) == int(row['input_tokens'])
            assert int(row['reasoning_output_tokens']) + int(row['other_output_tokens']) == int(row['output_tokens'])
        prefix = '>=' if partial else ''
        print(f'{version}: {prefix}{tokens:,}, stages={len(selected)}, incomplete={partial}')
        if version == LATEST:
            assert len(selected) == 37 and partial == 0
            assert tokens == summary['token_totals']['total_tokens'] == 114643281
            assert sum(int(r['responses']) for r in selected) == 1795
    for row in rows('tokens/ours_role_totals.csv'):
        group = [r for r in stages if all(r[k] == row[k] for k in ('version', 'task', 'role'))]
        assert int(row['total_tokens']) == sum(int(r['total_tokens']) for r in group)
    aspire = rows('tokens/aspire_agent_stages.csv')
    evo_tokens = sum(int(r['total_tokens']) for r in aspire if r['phase'] == 'evo')
    assert len(aspire) == 42 and evo_tokens == 111180716
    print(f'ASPIRE Evo actor + coordinator: {evo_tokens:,}')

    trials = rows('results/current_trials.csv')
    counts = Counter(r['phase'] for r in trials)
    assert counts == {'development': 528, 'validation': 72, 'heldout': 72}
    assert len(trials) == len({r['execution_id'] for r in trials}) == 672
    assert all(r['execution_success'] == 'True' and r['trusted_terminal'] == 'True' for r in trials)
    for task in TASKS:
        selected = [r for r in trials if r['task'] == task and r['phase'] == 'heldout']
        assert sum(r['success'] == 'True' for r in selected) == task_summary[task]['heldout']['success_count']
    rounds = rows('results/current_rounds.csv')
    assert len(rounds) == 11 and sum(int(r['new_program_count']) for r in rounds) == 41
    assert 36 + sum(int(r['fresh_physical_trials']) for r in rounds) == counts['development']
    validation = rows('results/current_validation_selection.csv')
    assert len(validation) == 6
    for task in TASKS:
        winner = [r for r in validation if r['task'] == task and r['selected'] == 'True']
        assert len(winner) == 1 and winner[0]['program'] == task_summary[task]['selected_candidate']
    print('\nCompleted physical executions:', dict(counts))
    print('Outer rounds: 11; new complete programs: 41; task_15 selected Fix.')
    print('Archive tables agree with the final experiment summary.')


if __name__ == '__main__':
    main()
