"""Read-only recomputation from the archive, using Python stdlib only."""
import csv
import json
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LATEST = 'ours_20261209_optimized'

def rows(name):
    with (ROOT / name).open(encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))

def main():
    summary = json.loads((ROOT/'results/summary.json').read_text())
    trials = rows('results/current_trials.csv')
    assert len(trials) == len({x['execution_id'] for x in trials}) == 804
    counts = Counter(x['phase'] for x in trials)
    assert counts == {'development':660,'validation':72,'heldout':72}
    assert sum(x['execution_success']=='False' for x in trials)==12
    assert all(x['trusted_terminal']=='True' and x['terminal_label'] in ('S','F') for x in trials)
    print('Physical executions:',dict(counts),'generated-program execution failures: 12')
    seeds=defaultdict(list)
    for x in rows('results/heldout_per_seed_all_methods.csv'):
        seeds[x['method'],x['task']].append(x)
    assert sum(map(len,seeds.values()))==432
    for method,task in sorted(seeds):
        group=seeds[method,task]
        assert len(group)==24 and sorted(int(x['seed']) for x in group)==list(range(25,49))
        n=sum(x['success']=='True' for x in group)
        if method==LATEST:assert n==summary['tasks'][task]['heldout']['success_count']
        print(method,task,f'{n}/24')
    for x in rows('results/success_rate_comparison.csv'):
        group=seeds[x['method'],x['task']]
        assert int(x['success_count'])==sum(y['success']=='True' for y in group)
    rounds=rows('results/current_rounds.csv')
    assert len(rounds)==15 and sum(int(x['new_program_count']) for x in rounds)==52
    assert 36+sum(int(x['fresh_physical_trials']) for x in rounds)==660
    assert sum(int(x['problem_count']) for x in rounds)==14
    assert sum(int(x['inner_rounds']) for x in rounds)==15
    assert sum(int(x['generated_tool_versions']) for x in rounds)==45
    tools=rows('results/generated_tool_versions.csv')
    assert len(tools)==len({x['tool_version'] for x in tools})==45
    stages=rows('tokens/ours_agent_stages.csv');assert len(stages)==382
    latest=[x for x in stages if x['version']==LATEST]
    assert len(latest)==60 and sum(x['usage_incomplete']=='True' for x in latest)==1
    tokens=sum(int(x['total_tokens']) for x in latest)
    assert tokens==284025366
    for x in stages:
        assert int(x['input_tokens'])+int(x['output_tokens'])==int(x['total_tokens'])
        assert int(x['cache_hit_input_tokens'])+int(x['cache_miss_input_tokens'])==int(x['input_tokens'])
        assert int(x['reasoning_output_tokens'])+int(x['other_output_tokens'])==int(x['output_tokens'])
    for name,keys in [('ours_task_totals',('version','task')),('ours_role_totals',('version','task','role')),
                      ('ours_outer_rounds',('version','task','outer')),('ours_version_totals',('version',))]:
        for x in rows('tokens/'+name+'.csv'):
            group=[y for y in stages if all(y[k]==x[k] for k in keys)]
            assert int(x['total_tokens'])==sum(int(y['total_tokens']) for y in group)
            assert int(x['incomplete_stages'])==sum(y['usage_incomplete']=='True' for y in group)
    for x in rounds:
        group=[y for y in latest if y['task']==x['task'] and y['outer']==x['outer']]
        assert int(x['recorded_total_tokens'])==sum(int(y['total_tokens']) for y in group)
    print('Latest agent usage >=',f'{tokens:,}','tokens; 60 stages; one partial usage stage.')
    print('Rounds: 15; problems: 14; inner rounds: 15; tool candidate versions: 45; new programs: 52.')
    print('Archive tables agree with the completed experiment.')

if __name__=='__main__':main()
