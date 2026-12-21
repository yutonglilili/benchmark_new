"""Replay pure A3 candidates and trace actual nested calls on their measured inputs.

Run on an isolated stage or a campaign's ours/ directory. This is a diagnostic,
not a new evaluation: it neither edits the pool nor changes any original score.
"""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from policies.ours.runtime import encode, restore_public
from policies.ours.tool_pool.dependency_core import dependency_closure
from policies.ours.tool_pool.sandbox import IsolatedCalls
from policies.ours.tool_pool.storage import identity, read_json
from policies.ours.tool_pool.validation import io_contract

# Keep submitted code and all its imports inside the normal isolated worker.
TRACE = """
from tool_runtime import dispatch

def run(inputs):
    events = []
    def trace(event, key, value):
        row = dict(event=event, version=key)
        if event == 'return' and isinstance(value, dict):
            row['non_null'] = sorted(k for k, v in value.items() if v is not None)
        events.append(row)
        return key
    try:
        value = dispatch(inputs['site'], None, inputs['x'], inputs['registry'], trace)
        return dict(events=events, ok=True, value=value)
    except Exception as exc:
        return dict(events=events, ok=False, error=str(exc)[:200])
"""


def probe(root, output, version):
    lib = root / 'library'

    def artifact(key):
        if len(key) != 64 or not all(c in '0123456789abcdef' for c in key):
            raise ValueError('Use a full version hash. Native API dependencies require live context.')
        impl = read_json(lib / 'artifacts' / (key + '.json'))['implementation']
        if identity(impl) != key:
            raise ValueError('Implementation differs from version ' + key)
        return impl

    nodes = dependency_closure([version], {}, artifact)
    tools = {v: dict(module='tool_' + v, dependencies=impl['public_dependencies'],
                     contract=io_contract(impl['contract'])) for v, impl in nodes.items()}
    files = {'tool_' + v + '.py': impl['code'] for v, impl in nodes.items()}
    calls = IsolatedCalls(output, python=sys.executable)
    rows = []
    for path in sorted(root.glob('tasks/*/outer_*/problems/*/measurements/*/*.json')):
        row = read_json(path)
        if row['version'] != version:
            continue
        values = read_json(lib / 'objects' / row['inputs_ref']['sha256'])
        if identity(values) != row['inputs_ref']['sha256']:
            raise ValueError('Measurement input changed')
        req = dict(site=dict(version=version), x=restore_public(values), registry=dict(tools=tools, api={}))
        result = calls.execute('tool', TRACE, dict(inputs=encode(req)), files)
        if result['status'] != 'ok':
            raise RuntimeError(result)
        record = restore_public(result['output'])
        if record['ok']:
            ref = row.get('output_ref') or {}
            record['same_output'] = identity(encode(record.pop('value'))) == ref.get('sha256')
        rows.append(dict(case=row['case_id'], task=path.relative_to(root).parts[1],
                         score=row['score'], **record))
    if not rows:
        raise ValueError('No measured cases for this version')
    return dict(version=version, dependencies=nodes[version]['public_dependencies'], cases=rows)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('ours', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('version')
    args = parser.parse_args()
    data = probe(args.ours, args.output, args.version)
    rows = data['cases']
    (args.output / (args.version + '.json')).write_text(json.dumps(data, indent=2))
    print(len(rows), 'cases;', sum(bool(r.get('same_output')) for r in rows), 'identical results;',
          Counter(e['event'] for r in rows for e in r['events']))
