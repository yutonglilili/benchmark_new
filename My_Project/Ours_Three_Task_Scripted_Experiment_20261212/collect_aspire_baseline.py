"""Extract public baseline results and usage counters, excluding model text."""
from pathlib import Path
from collections import Counter
import json
import time

ROOT = Path(__file__).resolve().parent
SOURCE = Path('/data-training/lyt/outputs/aspire_single_skill24_deepseek_v4_1_flash_20261110_node1_4gpu_6workers_full')
report = {'updated_at': time.time(), 'source': str(SOURCE),
          'scope': 'Per-task Fix and Evo actor turns. Each aggregate turn counted once; native child calls are not added again. Input plus output tokens, without adding thinking tokens a second time. Shared/global service overhead excluded. Historical held-out results are not a fresh rerun.', 'tasks': {}}
for task in ('task_11', 'task_12', 'task_15'):
    base = SOURCE / 'aspire/tasks' / task
    actors = {}
    seen_native = set()
    for actor in sorted((base / 'actors').iterdir()):
        totals = Counter()
        turns = []
        for path in sorted(actor.glob('turn_*/response.json')):
            payload = json.loads(path.read_text())
            usage = payload.get('usage') or {}
            known = payload.get('usage_known') or {}
            accounting = payload.get('usage_accounting') or {}
            refs = accounting.get('native_responses', [])
            duplicate = seen_native.intersection(refs)
            if duplicate:
                raise ValueError('Duplicate native response in baseline turn accounting')
            seen_native.update(refs)
            counters = {}
            for key in ('input_tokens', 'output_tokens'):
                value = usage.get(key)
                if value is None:
                    value = known.get(key)
                counters[key] = value
                if isinstance(value, (int, float)):
                    totals[key] += value
            turns.append({'source': str(path), 'usage': counters,
                          'usage_complete': accounting.get('complete', not payload.get('usage_unknown', True)),
                          'native_response_count': len(refs),
                          'terminal_reason': payload.get('terminal_reason')})
        actors[actor.name] = {'turns': turns, 'totals': dict(totals),
                              'known_total_tokens': totals['input_tokens'] + totals['output_tokens'],
                              'incomplete_turns': sum(not t['usage_complete'] for t in turns)}
    result = json.loads((base / 'report.json').read_text())['selected_result']
    report['tasks'][task] = {'actors': actors,
                             'known_total_tokens': sum(v['known_total_tokens'] for v in actors.values()),
                             'selected_heldout': {key: result.get(key) for key in (
                                 'candidate', 'trial_count', 'complete', 'success_count',
                                 'success_rate', 'requested_instance_ids', 'code_sha256')}}
path = ROOT / 'results/aspire_baseline.json'
path.parent.mkdir(parents=True, exist_ok=True)
content = json.dumps(report, ensure_ascii=False, indent=2) + '\n'
assert len(content.encode()) < 100_000_000
path.write_text(content)
print(json.dumps({task: {'known_total_tokens': v['known_total_tokens'],
                         'actor_tokens': {k: a['known_total_tokens'] for k, a in v['actors'].items()},
                         'incomplete_turns': sum(a['incomplete_turns'] for a in v['actors'].values())}
                  for task, v in report['tasks'].items()}))
