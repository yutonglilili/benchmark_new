"""Summarize public selection and recorded usage; never read model transcripts."""
from pathlib import Path
from collections import Counter, defaultdict
import json
import time
from collect_records import write_json

ROOT = Path(__file__).resolve().parent
config = json.loads((ROOT / 'configuration/process.json').read_text())
source = Path(config['execution']) / 'ours/tasks'
report = {'updated_at': time.time(), 'scope': 'Interim development results; not held-out evaluation. Usage covers archived terminal records only, including failed/cancelled calls where reported.', 'tasks': {}}
for task in config['tasks']:
    rounds = []
    for path in sorted((source / task).glob('outer_*/wave.json')):
        wave = json.loads(path.read_text())
        deployment = json.loads((path.parent / 'deployment_manifest.json').read_text())
        names = {row['program_id']: row['name'] for row in deployment['program_order']}
        scores = defaultdict(Counter)
        for row in wave['rows']:
            scores[row['program_id']][row['task_outcome']] += 1
        rounds.append({'outer': path.parent.name, 'best_before': wave['best_before'],
                       'best_after': wave['best_after'], 'round_best': wave['round_best'],
                       'scores': [{'program_id': pid, 'name': names.get(pid, 'incumbent'),
                                   'outcomes': dict(counts), 'samples': sum(counts.values())}
                                  for pid, counts in scores.items()]})
    usage_by_stage = defaultdict(Counter)
    missing = []
    index = ROOT / 'results' / task / 'stage_index.json'
    if index.exists():
        for row in json.loads(index.read_text()):
            stage = row['stage'].split('/attempts/')[0]
            usage = row.get('usage') or {}
            known = row.get('usage_known') or {}
            if any(usage.get(k) is None for k in ('input_tokens', 'output_tokens')):
                missing.append(row['stage'])
            for key in ('input_tokens', 'output_tokens'):
                value = usage.get(key)
                if value is None:
                    value = known.get(key)
                if isinstance(value, (int, float)):
                    usage_by_stage[stage][key] += value
    costs = {stage: dict(counts, total_tokens=counts['input_tokens'] + counts['output_tokens'])
             for stage, counts in usage_by_stage.items()}
    report['tasks'][task] = {'rounds': rounds, 'recorded_stage_usage': costs,
                             'known_total_tokens': sum(v['total_tokens'] for v in costs.values()),
                             'terminal_records_with_missing_usage': missing}
baseline_path = ROOT / 'results/aspire_baseline.json'
if baseline_path.exists():
    baseline = json.loads(baseline_path.read_text())
    for task, result in report['tasks'].items():
        reference = baseline['tasks'][task]
        fix = reference['actors']['fix']['known_total_tokens']
        evo = reference['actors']['evo']['known_total_tokens']
        ours = result['known_total_tokens']
        result['baseline_comparison'] = {
            'scope': 'Interim known usage only. Ours reuses ASPIRE Fix; adding Fix below attributes the shared starting cost, not a newly incurred call. Missing usage and live calls prevent final compliance claims.',
            'aspire_fix_tokens': fix, 'aspire_evo_tokens': evo,
            'ours_incremental_over_aspire_evo': ours / evo if evo else None,
            'ours_with_shared_fix_over_aspire_fix_plus_evo': (ours + fix) / (fix + evo) if fix + evo else None,
            'incremental_2_to_3x_reference_range': [2 * evo, 3 * evo],
        }
content = json.dumps(report, ensure_ascii=False, indent=2) + '\n'
assert len(content.encode()) < 100_000_000
path = ROOT / 'results' / 'rounds_and_usage.json'
path.parent.mkdir(parents=True, exist_ok=True)
path.write_text(content)
agent_usage = {'at': report['updated_at'],
               'scope': 'Known input plus output including recorded failed/cancelled attempts. Thinking is included in output. Live and unreported usage remain incomplete.',
               'tasks': {}}
for task, result in report['tasks'].items():
    totals = Counter()
    for stage, usage in result['recorded_stage_usage'].items():
        suffix = stage.rsplit('/', 1)[-1]
        kind = {'analysis': 'A1', 'target_critic': 'A2',
                'programs': 'A4', 'maintenance': 'A5'}.get(suffix)
        if kind is None:
            kind = 'A3' if suffix.startswith('inner_') else 'other'
        totals[kind] += usage['total_tokens']
    agent_usage['tasks'][task] = {
        'by_agent_stage': dict(sorted(totals.items())),
        'known_total': result['known_total_tokens'],
        'missing_usage_records': result['terminal_records_with_missing_usage'],
        'baseline_comparison': result.get('baseline_comparison'),
    }
write_json(ROOT / 'results/agent_stage_usage_latest.json', agent_usage)
print(json.dumps({task: {'completed_matrices': len(v['rounds']), 'known_total_tokens': v['known_total_tokens'], 'missing_usage_records': len(v['terminal_records_with_missing_usage'])} for task, v in report['tasks'].items()}))
