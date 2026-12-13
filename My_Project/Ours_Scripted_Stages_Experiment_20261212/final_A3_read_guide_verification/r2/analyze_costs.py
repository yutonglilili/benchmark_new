"""Attribute numeric usage to public actions; never export private model text."""
from bisect import bisect_left
from collections import Counter, defaultdict
import hashlib
import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def read(path):
    return json.loads(Path(path).read_text())


def category(name, args):
    if name == 'stage_deliver':
        return 'structured_' + str(args.get('phase','unknown')) + '_delivery'
    if name == 'prepare_cases':
        return 'prepare_inputs'
    if name == 'self_test':
        return 'official_self_test'
    if name in ('write_file', 'write_files', 'edit_file'):
        return 'implementation'
    text = json.dumps(args, ensure_ascii=False)
    if name in ('packet_read','stage_read'):
        if any(x in text for x in ('guide', 'submission_contract', 'helper:')):
            return 'interface_lookup'
        return 'evidence_query'
    if any(x in text for x in ('self_test', 'py_compile', 'compileall', 'check_effect(', 'evaluate(', 'classify_case(')):
        return 'local_validation_or_critic_inspection'
    if any(x in text for x in ('validation.py', 'call_core.py', 'packet_reader.py', 'ours_delivery.py', 'authoring.py')):
        return 'interface_lookup'
    if any(x in text for x in ('write_text(', 'write_bytes(', "'w'", '"w"', 'cat >', 'cp ')):
        return 'implementation_or_file_copy'
    if any(x in text for x in ('records', 'trace', 'fragments', 'invocations', 'executions', 'statistics')):
        return 'evidence_processing'
    if any(x in text for x in ('submission/', 'policy.py', 'tool.py', 'critic.py', 'prepare_inputs.py', 'target.json')):
        return 'source_or_contract_inspection'
    return 'other_public_action'


def action_categories(data):
    calls = {}
    for file in data['raw_usage_sources']:
        with Path(file).open() as stream:
            for line in stream:
                try:
                    event = json.loads(line)
                except ValueError:
                    continue
                if event.get('type') != 'response_item':
                    continue
                p = event.get('payload', {})
                if p.get('type') != 'function_call':
                    continue
                try:
                    args = json.loads(p.get('arguments') or '{}')
                except ValueError:
                    args = {}
                calls[p['call_id']] = dict(timestamp=event['timestamp'], category=category(p.get('name'), args),
                    request_hash=hashlib.sha256(json.dumps(args,sort_keys=True).encode()).hexdigest())
    return calls


def main():
    summary = read(ROOT / 'usage_summary.json')
    manifest = read(ROOT / 'manifest.json')
    rows = []
    for row in summary['rows']:
        data = read(ROOT / row['details'])
        receipts = data['receipts']
        if not receipts:
            continue  # No measurement yet; still present as unknown in usage_summary.
        calls = action_categories(data)
        timestamps = [r['timestamp'] for r in receipts]
        associated = defaultdict(set)
        for c in calls.values():
            # Streaming function calls precede their usage event in this runtime.
            index = bisect_left(timestamps, c['timestamp'])
            if index < len(receipts):
                associated[index].add(c['category'])
        buckets = defaultdict(lambda: dict(responses=0, input_tokens=0, output_tokens=0))
        for i, r in enumerate(receipts):
            cats = associated[i]
            key = 'compaction' if r['is_compaction'] else next(iter(cats)) if len(cats) == 1 else 'mixed_public_actions' if cats else 'no_associated_public_action'
            b = buckets[key]
            b['responses'] += 1
            b['input_tokens'] += r['usage']['input_tokens']
            b['output_tokens'] += r['usage']['output_tokens']
        cumulative = []
        previous = dict(responses=0, input_tokens=0, output_tokens=0)
        for name, ts in sorted(data['milestones'].items(), key=lambda x: x[1]):
            current = data['phases'][name]
            cumulative.append(dict(until=name, **{k:(current[k] or 0) - (previous[k] or 0) for k in previous}))
            previous = current
        cumulative.append(dict(until='stage_end_or_current_snapshot', **{k:data['metrics'][k] - (previous[k] or 0) for k in previous}))
        config = manifest['arms'][row['arm']]['model_overrides']
        cap = config['context_window']
        business = [r for r in receipts if not r['is_compaction']]
        item = dict(arm=row['arm'], role=row['role'], stage=row['stage'], repeat=row['repeat'],
            complete=row['usage_complete'], delivery=row['delivery'], total_tokens=row['total_tokens'],
            responses=row['responses'], mean_input=row['mean_input'], max_input=row['max_input'],
            declared_capacity=cap, auto_compact_token_limit=config['auto_compact_token_limit'],
            first_request_input=receipts[0]['usage']['input_tokens'] if receipts else None,
            business_requests_above_declared_capacity=sum(r['usage']['input_tokens'] > cap for r in business),
            compaction_requests_above_declared_capacity=sum(r['usage']['input_tokens'] > cap for r in receipts if r['is_compaction']),
            business_requests_above_compact_threshold=sum(r['usage']['input_tokens'] > config['auto_compact_token_limit'] for r in business),
            input_fraction=row['input_tokens'] / row['total_tokens'] if row['total_tokens'] else None,
            public_action_counts=dict(Counter(c['category'] for c in calls.values())),
            repeated_interface_requests=sum(n-1 for n in Counter(c['request_hash'] for c in calls.values() if c['category']=='interface_lookup').values()),
            approximate_response_action_attribution=dict(buckets), milestone_intervals=cumulative)
        assert sum(x['input_tokens'] + x['output_tokens'] for x in buckets.values()) == row['total_tokens']
        rows.append(item)
    report = dict(rows=rows, interpretation=[
        'All provider input/output including failed work, repairs and compaction. Cached input and reasoning output are subsets, not extra tokens.',
        'Action labels classify public tool arguments heuristically. Usage is associated by event order, not a causal measurement of internal reasoning.',
        'Milestone intervals use receipt timestamps; a streaming milestone may occur before its own usage receipt.',
        'Declared CLI capacity and compaction threshold are configurations, not proof of server physical capacity. Report actual business input overruns.',
        'In-progress rows are snapshots, never final cost or quality results.'])
    (ROOT / 'cost_breakdown.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
    flat_keys = ['arm','role','stage','repeat','complete','delivery','total_tokens','responses','mean_input','max_input','declared_capacity','auto_compact_token_limit','first_request_input','business_requests_above_declared_capacity','compaction_requests_above_declared_capacity','business_requests_above_compact_threshold','input_fraction']
    with (ROOT / 'context_comparison.csv').open('w') as stream:
        writer = csv.DictWriter(stream, fieldnames=flat_keys, lineterminator='\n')
        writer.writeheader()
        writer.writerows({k:r[k] for k in flat_keys} for r in rows)
    print(json.dumps([dict(arm=r['arm'],role=r['role'],tokens=r['total_tokens'],complete=r['complete'],over_capacity=r['business_requests_above_declared_capacity']) for r in rows]))


if __name__ == '__main__':
    main()
