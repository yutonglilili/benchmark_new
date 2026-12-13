"""Audit terminal usage against native children without exporting model content."""
from collections import Counter
from pathlib import Path
import json
import time
from collect_records import ROOT, write_json


def known(payload):
    usage = payload.get('usage') or {}
    fallback = payload.get('usage_known') or {}
    return {key: usage.get(key) if usage.get(key) is not None else fallback.get(key)
            for key in ('input_tokens', 'output_tokens')}


def audit():
    config = json.loads((ROOT / 'configuration/process.json').read_text())
    source = Path(config['execution']) / 'ours/tasks'
    result = {'at': time.time(), 'scope': 'Terminal aggregates versus native child usage; excludes live calls. No model content exported; no accounting values modified.', 'tasks': {}}
    for task in config['tasks']:
        refs, children, rows = [], [], []
        for terminal_path in sorted((source / task / 'stages').rglob('terminal.json')):
            terminal = json.loads(terminal_path.read_text())
            ref = terminal.get('response_ref')
            if not ref:
                rows.append({'stage': str(terminal_path.parent), 'error': 'missing_response_ref'})
                continue
            refs.append(ref)
            response = json.loads(Path(ref).read_text())
            payload = response.get('payload', response)
            native_refs = (payload.get('usage_accounting') or {}).get('native_responses', [])
            native = []
            for child_ref in native_refs:
                children.append(child_ref)
                child = json.loads(Path(child_ref).read_text())
                child = child.get('payload', child)
                native.append({'ref': child_ref, 'known': known(child),
                               'usage_unknown': child.get('usage_unknown'),
                               'terminal_reason': child.get('terminal_reason')})
            totals = {key: sum(v['known'][key] for v in native)
                      if native and all(isinstance(v['known'][key], (int, float)) for v in native)
                      else None for key in ('input_tokens', 'output_tokens')}
            aggregate = known(payload)
            rows.append({'stage': str(terminal_path.parent.relative_to(source / task / 'stages')),
                         'response_ref': ref, 'known': aggregate,
                         'usage_unknown': payload.get('usage_unknown'),
                         'terminal_reason': payload.get('terminal_reason'),
                         'native': native, 'native_known_sum': totals,
                         'matches_native_sum': bool(native) and aggregate == totals})
        result['tasks'][task] = {
            'terminal_responses': len(refs),
            'duplicate_terminal_refs': {k: v for k, v in Counter(refs).items() if v > 1},
            'duplicate_native_refs': {k: v for k, v in Counter(children).items() if v > 1},
            'unreferenced_top_responses': [str(p) for p in sorted((source / task / 'model/calls').glob('*/response.json')) if str(p) not in set(refs)],
            'unmatched_stages': [v['stage'] for v in rows if not v.get('matches_native_sum')],
            'unknown_usage_stages': [v['stage'] for v in rows if v.get('usage_unknown')],
            'rows': rows,
        }
    write_json(ROOT / 'results/usage_reference_audit.json', result)
    print(json.dumps({task: {k: v for k, v in entry.items() if k != 'rows'}
                      for task, entry in result['tasks'].items()}))


if __name__ == '__main__':
    audit()
