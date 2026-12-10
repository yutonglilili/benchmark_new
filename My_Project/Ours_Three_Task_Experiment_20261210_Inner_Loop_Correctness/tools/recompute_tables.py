"""Read-only archive recomputation. Python standard library; no original paths or services."""
import csv
import json
from collections import Counter,defaultdict
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
LATEST='ours_20261210_inner_correctness'

def rows(name):
    with (ROOT/name).open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))

def load(name):return json.loads((ROOT/name).read_text())

def main():
    summary=load('results/summary.json');trials=rows('results/current_trials.csv')
    assert len(trials)==len({x['execution_id'] for x in trials})==summary['real_execution_total']==816
    assert Counter(x['phase'] for x in trials)=={'development':672,'validation':72,'heldout':72}
    assert sum(x['execution_success']=='False' for x in trials)==len(summary['execution_failures'])==5
    assert all(x['trusted_terminal']=='True' and x['terminal_label'] in ('S','F') for x in trials)
    groups=defaultdict(list)
    for x in trials:groups[x['task'],x['phase'],x['program']].append(int(x['seed']))
    for (task,phase,program),seeds in groups.items():
        expected=range(1,13) if phase=='development' else range(13,25) if phase=='validation' else range(25,49)
        assert sorted(seeds)==list(expected)
    historical=defaultdict(list)
    for x in rows('results/heldout_per_seed_all_methods.csv'):historical[x['method'],x['task']].append(x)
    assert sum(map(len,historical.values()))==504
    for (method,task),rs in sorted(historical.items()):
        assert sorted(int(x['seed']) for x in rs)==list(range(25,49))
        n=sum(x['success']=='True' for x in rs)
        if method==LATEST:assert n==summary['tasks'][task]['phases']['heldout']['candidates'][0]['success_count']
        print(method,task,f'{n}/24')
    for x in rows('results/success_rate_comparison.csv'):
        assert int(x['success_count'])==sum(y['success']=='True' for y in historical[x['method'],x['task']])
    rounds=rows('results/current_rounds.csv');assert len(rounds)==15
    for task in summary['tasks']:assert sorted(int(x['outer']) for x in rounds if x['task']==task)==list(range(1,6))
    assert sum(int(x['A4_submitted_programs']) for x in rounds)==54
    assert sum(int(x['new_program_count']) for x in rounds)==53
    assert 36+sum(int(x['fresh_physical_trials']) for x in rounds)==672
    assert sum(int(x['problem_count']) for x in rounds)==2
    assert sum(int(x['inner_rounds']) for x in rounds)==2
    assert sum(int(x['generated_tool_versions']) for x in rounds)==6
    tools=rows('results/generated_tool_versions.csv');assert len(tools)==len({x['tool_version'] for x in tools})==6
    stages=rows('tokens/ours_agent_stages.csv');latest=[x for x in stages if x['version']==LATEST]
    assert len(stages)==429 and len(latest)==47 and all(x['usage_incomplete']=='False' for x in latest)
    tokens=sum(int(x['total_tokens']) for x in latest);assert tokens==load('tokens/native_usage_latest.json')['totals']['total_tokens']==123683504
    for x in stages:
        assert int(x['input_tokens'])+int(x['output_tokens'])==int(x['total_tokens'])
        assert int(x['cache_hit_input_tokens'])+int(x['cache_miss_input_tokens'])==int(x['input_tokens'])
        assert int(x['reasoning_output_tokens'])+int(x['other_output_tokens'])==int(x['output_tokens'])
    for name,keys in [('ours_task_totals',('version','task')),('ours_role_totals',('version','task','role')),('ours_outer_rounds',('version','task','outer')),('ours_version_totals',('version',))]:
        for x in rows('tokens/'+name+'.csv'):
            group=[y for y in stages if all(y[k]==x[k] for k in keys)]
            assert int(x['total_tokens'])==sum(int(y['total_tokens']) for y in group)
            assert int(x['incomplete_stages'])==sum(y['usage_incomplete']=='True' for y in group)
    for x in rounds:assert int(x['recorded_total_tokens'])==sum(int(y['total_tokens']) for y in latest if y['task']==x['task'] and y['outer']==x['outer'])
    interrupted=sum(int(x['total_tokens']) for x in rows('tokens/interrupted_attempt/agent_stages.csv'))
    assert interrupted==load('tokens/interrupted_attempt/native_usage.json')['totals']['total_tokens']==39716163
    inventory=load('programs/inventory.json')
    for x in inventory['latest']+inventory['history']:
        for k in ('policy','path'):
            if k in x:assert not Path(x[k]).is_absolute() and (ROOT/x[k]).is_file(),x[k]
    files=[p for p in ROOT.rglob('*') if p.is_file()];assert all(p.stat().st_size<100000000 for p in files)
    print('Physical trials: 816; development/validation/heldout: 672/72/72; execution failures: 5.')
    print('Outers: 15; problems: 2; inner rounds: 2; tool candidates: 6; A4 submissions: 54; new programs: 53.')
    print('Effective run tokens:',f'{tokens:,}','(47 stages, no partial usage). Interrupted predecessor separately >=',f'{interrupted:,}')
    print('Archive tables, policy paths and file-size limit agree. No original run files were read.')

if __name__=='__main__':main()
