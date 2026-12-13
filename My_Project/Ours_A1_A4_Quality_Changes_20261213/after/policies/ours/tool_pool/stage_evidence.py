"""Small descriptive views of issued evidence. Never used in scoring or selection."""
from collections import Counter, defaultdict
from fractions import Fraction

from .rebuffer import complete_calls
from .storage import identity


def preparation_evidence(preview):
    """Suggest a small cross-seed read without changing the sample or its labels."""
    seeds = {}
    for case in preview:
        seeds.setdefault(case['seed'], case['case_ref'])
    return dict(prepared_cases=len(preview), distinct_seeds=len(seeds),
                example_refs=list(seeds.values())[:3],
                scope='One example per seed, up to three. Preparation precedes classification. '
                      'Check missing regimes and shared assumptions before choosing the critic.')


def incumbent_evidence(reader, traces, program_id, catalog):
    """Use only authorized current-source traces, deduplicated by execution."""
    selected = [t for t in traces if program_id and t['source_program_hash'] == program_id]
    if not selected:
        return None
    binding, manifest, prefix = reader.record_manifest()
    aliases = {t['version']: t['alias'] for t in catalog if not t.get('locked')}
    outcomes = Counter()
    operations = defaultdict(Counter)
    tools = defaultdict(lambda: Counter(returned_calls=0, with_completed_scope=0, with_scope_operations=0))
    examples = {}
    labels = defaultdict(Counter)
    seen = set()
    for ref in selected:
        eid = ref['execution_id']
        if eid in seen:
            continue
        trace_id = ref['record_id']
        trace = reader.record_value(trace_id, binding, manifest, prefix)
        execution = trace['execution']
        if execution['execution_id'] != eid or execution['source_program_hash'] != program_id:
            raise ValueError('sampled trace source mismatch')
        seen.add(eid)
        outcome = execution['task_outcome']
        outcomes[outcome] += 1
        called, returned = set(), set()
        for event in trace['timeline']:
            version = event['version']
            called.add(version)
            if event['status'] == 'returned':
                returned.add(version)
            fragments = event.get('fragment_ids', [])
            if fragments:
                examples.setdefault((version, outcome), trace_id + ':' + fragments[0])
        for version in called:
            operations[version][outcome + '_called'] += 1
        for version in returned:
            operations[version][outcome + '_returned'] += 1

        for c in complete_calls(trace):
            if c['version'] not in aliases or c['status'] != 'returned':
                continue
            version = c['version']
            counts = tools[version]
            counts['returned_calls'] += 1
            checkpoints = [x for x in c.get('consumers', [])
                           if x.get('completed') and isinstance(x.get('operations'), list)]
            if checkpoints:
                counts['with_completed_scope'] += 1
                if any(x['operations'] for x in checkpoints):
                    counts['with_scope_operations'] += 1
            out = c.get('output')
            if isinstance(out, dict):
                for key in ('verdict', 'status', 'decision', 'action'):
                    label = out.get(key)
                    if isinstance(label, str) and len(label) <= 64:
                        labels[version][key + '=' + label] += 1
                        break

    def priority(v):
        counts = operations[v]
        gap = abs(counts['success_returned'] * outcomes['failure']
                  - counts['failure_returned'] * outcomes['success'])
        return (v not in tools, -gap, v)

    rows = []
    for v in sorted(operations, key=priority)[:16]:
        row = dict(operation=aliases.get(v, v), executions=dict(operations[v]),
                   examples={k: examples[v, k] for k in ('success', 'failure') if (v, k) in examples})
        if v in tools:
            row.update(version=v, calls=dict(tools[v]), frequent_labels=labels[v].most_common(3))
        rows.append(row)
    return dict(source_program_hash=program_id, sampled_executions=dict(outcomes),
                operations=rows, omitted_operations=len(operations)-len(rows),
                scope='Selected source traces only. Execution counts mean at least one call or return; '
                      'absent event counts are zero in this sample. Return does not imply physical success. '
                      'Tool counts use visible returned calls and completed consumer scopes only. '
                      'Scope operations do not prove adoption. Examples are lookup anchors, not causal evidence.')


def candidate_comparison(summaries, results, inner):
    """Compare the same inner round on shared, scored cases, never across epochs."""
    current = [s for s in summaries if s['inner'] == inner]
    if len(current) < 2:
        return None
    groups = [{r['case_id']: r for r in results[s['version']]
               if r['evaluation_status'] == 'scored'} for s in current]
    common = set.intersection(*(set(g) for g in groups))
    same_output = same_score = 0
    for key in common:
        same_output += len({identity(g[key]['output']) for g in groups}) == 1
        same_score += len({Fraction(str(g[key]['score'])) for g in groups}) == 1
    scores = [s['score_exact'] for s in current if s['score_exact'] is not None]
    return dict(inner=inner, candidates=len(current), valid_scores=len(scores),
                distinct_scores=len(set(scores)), shared_scored_cases=len(common),
                quality_seeds=len({groups[0][key]['seed'] for key in common}),
                identical_outputs=same_output, equal_case_scores=same_score,
                scope='Same inner, shared scored cases only. Exact JSON equality is not behavioral equivalence. '
                      'Ties are valid and do not establish real-world accuracy.')
