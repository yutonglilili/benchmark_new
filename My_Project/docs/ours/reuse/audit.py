"""Read the archived December 13 scripted campaign, without running policies."""
import csv
import json
import sys
from collections import Counter
from pathlib import Path

root, out = map(Path, sys.argv[1:3])
out.mkdir(exist_ok=True, parents=True)
lib = root / 'library'


def read(path):
    return json.loads(path.read_bytes())


def snapshot(key):
    return read(lib / 'snapshots' / (key + '.json'))['tools']


def save(name, rows):
    with (out / name).open('w', newline='', encoding='utf-8-sig') as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


rows, nodes, edges = [], {}, []
counts = Counter()
for batch in sorted((lib / 'batches').glob('batch_*')):
    merge = read(batch / 'merge.json')
    base = snapshot(merge['before'])
    inherited = {v for v, t in base.items() if not t['locked']}
    final = snapshot(merge['after'])
    print(batch.name, len(base), len(final))
    for v in base.keys() - inherited:
        nodes[v] = dict(task='public', wave='', capability='API', objective=base[v]['name'])
    for tid in sorted(merge['branches']):
        task = root / 'tasks' / tid
        assert read(task / 'pool_start.json')['pool_ref'] == merge['before']
        for outer in sorted(task.glob('outer_*')):
            stage = task / 'stages' / outer.name
            receipt = outer / 'maintenance_receipt.json'
            delta = (read(receipt).get('delta') if receipt.exists() else None) or {}
            for op in ('add', 'remove', 'replace'):
                counts[op] += len(delta.get(op, []))
            for v in delta.get('add', []):
                impl = read(lib / 'artifacts' / (v + '.json'))['implementation']
                c = impl['contract']
                nodes[v] = dict(task=tid, wave=outer.name, capability=c['primary_Q'], objective=c['objective'])
                for dep in impl['public_dependencies']:
                    edges.append(dict(source=dep, target=v, relation='dependency', task=tid, wave=outer.name))
            for pair in delta.get('replace', []):
                for old in pair['old']:
                    edges.append(dict(source=old, target=pair['new'], relation='replacement', task=tid, wave=outer.name))
            for path in [stage/'analysis', stage/'programs', *sorted(stage.glob('problems/*/target_critic')),
                         *sorted(stage.glob('problems/*/inner_*'))]:
                brief = path / 'workspace/inputs/brief.md'
                if not brief.exists():
                    continue
                doc = read(brief)
                aliases = {t['alias']: t['version'] for t in doc['tool_catalog'] if t['version'] not in base or t['version'] in inherited}
                prior = {a for a, v in aliases.items() if v in inherited}
                trial = {a for a in aliases if a.startswith('trial_w' + outer.name[-2:] + '_')}
                queries = set()
                for log in (path/'scripted/reads').glob('*.json'):
                    for r in read(log)['resources'].values():
                        q = r['query']
                        queries.update(q.get('tools', []))
                        if isinstance(q.get('source'), str):
                            queries.add(q['source'])
                programs = [set(read(p)['aliases']) for p in
                            path.glob('sealed_submission/*/tool_requirements.json')]
                deps = set()
                binding = outer/path.relative_to(stage)/'candidate_bindings.json'
                if binding.exists():
                    for item in read(binding)['summaries']:
                        counts['candidate'] += 1
                        impl = read(lib/'artifacts'/(item['version']+'.json'))['implementation']
                        deps.update(impl['public_dependencies'])
                        counts['with_dependencies'] += bool(impl['public_dependencies'])
                used = prior & queries
                rows.append(dict(task=tid, wave=outer.name, role=doc['role'], stage=str(path.relative_to(stage)),
                    prior=len(prior), queried=len(used), auto=len(prior & set(doc['relevant_tool_contracts'])),
                    local=len(aliases.keys()-prior-trial), query_local=len((aliases.keys()-prior-trial) & queries),
                    trial=len(trial), query_trial=len(trial & queries), programs=len(programs),
                    declare_all_prior=sum(bool(prior) and prior <= p for p in programs),
                    declare_prior=sum(bool(p & prior) for p in programs),
                    declare_trial=sum(bool(p & trial) for p in programs),
                    declare_local=sum(bool((p & aliases.keys()) - prior - trial) for p in programs),
                    deps_prior=len(deps & inherited), versions=' '.join(sorted(aliases[a] for a in used))))
save('stages.csv', rows)
save('nodes.csv', [dict(version=v, active=v in final, **d) for v,d in sorted(nodes.items())])
save('edges.csv', edges)
print(counts, len(nodes), Counter((e['relation'], nodes.get(e['source'],{}).get('task')=='public') for e in edges))
assert set(final) <= nodes.keys() and all(v in final for v,n in nodes.items() if n['task']=='public')
for role in ['A1','A2','A3','A4']:
    group = [r for r in rows if r['role']==role]
    print(role,len(group),{k:(sum(bool(r[k]) for r in group),sum(r[k] for r in group)) for k in list(rows[0])[4:-1]})
    print('programs with prior exposure',sum(r['programs'] for r in group if r['prior']))
    exposed = [r for r in group if r['prior']]
    print('stages with current trial query given exposure', sum(bool(r['query_trial']) for r in exposed))

problems = Counter(len(read(p)['problems']) for p in
                   root.glob('tasks/*/stages/outer_*/analysis/sealed_submission/problems.json'))
print('A1 problem counts', problems)
if len(sys.argv) > 3:
    calls = Counter()
    cross = Counter()
    with open(sys.argv[3], encoding='utf-8-sig') as f:
        for row in csv.DictReader(f):
            v = row['version']
            if v in final and not final[v]['locked']:
                calls[v] += 1
                if row['task'] != nodes[v]['task']:
                    cross[v] += 1
    print('final generated versions called, calls, cross-task calls', len(calls), sum(calls.values()), sum(cross.values()))
