"""Export completed Ours batches. No model calls, robot trials or writes to the pool."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re


def read(path):
    return json.loads(path.read_bytes())


def replacements(delta):
    """Recover branch operations from the committed before/after delta."""
    children = Counter(v for row in delta['replace'] for v in row['old'])
    for row in delta['replace']:
        for parent in row['old']:
            kind = 'merge' if len(row['old']) > 1 else 'replace'
            if children[parent] > 1:
                kind = 'split' if kind == 'replace' else 'restructure'
            yield parent, row['new'], kind


def export(root):
    lib = root / 'library'

    def snapshot(key):
        return read(lib / 'snapshots' / (key + '.json'))['tools']

    nodes, edges, batches = {}, [], []
    for file in sorted(lib.glob('batches/batch_*/merge.json')):
        merge = read(file)
        base, after = snapshot(merge['before']), snapshot(merge['after'])
        # A still-active composite can call an older, retired dependency.
        # Include versions published in previous batches, never sibling branches.
        inherited = {v for v, node in nodes.items() if node['task'] != 'public'}
        inherited.update(v for v, item in base.items() if not item['locked'])
        for version, item in base.items():
            if item['locked']:
                nodes[version] = dict(task='public', name=item['name'])
        batch = file.parent.name
        published = after.keys() - base.keys()
        batches.append(dict(batch=batch, added=len(published), removed=len(base.keys() - after.keys()),
                            size=len(after), generated=sum(not item['locked'] for item in after.values())))
        for task in sorted(merge['branches']):
            for outer in sorted((root / 'tasks' / task).glob('outer_*')):
                scope = dict(batch=batch, task=task, wave=outer.name)
                receipt = outer / 'maintenance_receipt.json'
                update = read(receipt) if receipt.exists() else {}
                delta = update.get('delta')
                if delta:
                    local = snapshot(update['after'])
                    for v in delta['add']:
                        impl = read(lib / 'artifacts' / (v + '.json'))['implementation']
                        nodes.setdefault(v, dict(**scope, name=impl['contract']['objective']))
                        for kind, parents in [('depends', impl['public_dependencies']),
                                              ('reference', local[v]['card'].get('reference_versions', []))]:
                            for parent in parents:
                                edges.append(dict(**scope, source=parent, target=v, kind=kind))
                    for parent, child, kind in replacements(delta):
                        edges.append(dict(**scope, source=parent, target=child, kind=kind,
                                          retired_in_merge=parent not in after))
                wave = outer / 'wave.json'
                if wave.exists():
                    calls = Counter((c['version'], c['status'], bool(c['parent_invocation']))
                                    for row in read(wave)['fresh'] for c in row['calls']
                                    if c['version'] in inherited)
                    for (v, status, nested), count in sorted(calls.items()):
                        edges.append(dict(**scope, source=v, target=task, kind='cross_task_call',
                                          status=status, nested=nested, count=count))
    if not batches:
        raise ValueError('No completed batch in ' + str(lib))
    for version, node in nodes.items():
        node['active'] = version in after
        group = after.get(version, {}).get('card', {}).get('group')
        if isinstance(group, str) and group:
            node['group'] = group
    return dict(nodes=nodes, edges=edges, batches=batches)


def diagram(data):
    """Keep isolated tools in JSON. Only draw observed relations, with branch scope."""
    lines = ['flowchart LR']
    labels = {}
    # Only show shared groups. A common label is an A5 judgment, not ancestry.
    groups = {}
    for v, node in data['nodes'].items():
        if node.get('group'):
            groups.setdefault(node['group'], []).append(v)
    for i, (group, members) in enumerate(sorted(groups.items())):
        if len(members) < 2:
            continue
        label = re.sub(r'[^\w .-]', ' ', group)[:64]
        lines.append(f'  subgraph g{i}["{label}"]')
        for key in members:
            labels[key] = 'n' + str(len(labels))
            lines.append(f'    {labels[key]}["{data["nodes"][key]["task"]} {key[:10]}"]')
        lines.append('  end')
    for edge in data['edges']:
        kind = edge['kind']
        for key in (edge['source'], edge['target']):
            if key not in labels:
                node = data['nodes'].get(key)
                label = key[:12] if not node else node['task'] + ' ' + key[:10]
                if node and node['task'] == 'public':
                    label = node['name']
                labels[key] = 'n' + str(len(labels))
                lines.append(f'  {labels[key]}["{label}"]')
        if kind == 'cross_task_call':
            kind = f"{edge['status']} x{edge['count']}" + (' nested' if edge['nested'] else '')
        if edge.get('retired_in_merge') is False:
            kind += ' branch only'
        arrow = '-.->' if kind == 'reference' else '-->'
        lines.append(f"  {labels[edge['source']]} {arrow}|{kind}| {labels[edge['target']]}")
    return '\n'.join(lines) + '\n'


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('ours', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    data = export(args.ours)
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / 'evolution.json').write_text(json.dumps(data, ensure_ascii=False, indent=2))
    (args.output / 'evolution.mmd').write_text(diagram(data))
    print(data['batches'], Counter(edge['kind'] for edge in data['edges']))
