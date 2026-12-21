"""Rank only the generated tools already issued to this stage."""
from collections import Counter
from itertools import zip_longest
import math
import re


def _terms(text):
    return {word.rstrip('s') for word in re.findall('[a-z]{3,}', str(text).lower())
            if word not in {'the', 'and', 'from', 'for', 'with', 'that', 'this', 'one', 'public',
                            'return', 'returns', 'tool', 'given', 'when', 'are', 'not', 'into'}}


def _fields(schema):
    if not isinstance(schema, dict):
        return []
    return list(schema.get('properties') or {})


def _profile(definition):
    contract = definition.get('contract') or {}
    card = definition.get('card_judgment') or {}
    goal = contract.get('objective') or contract.get('description') or card.get('method') or ''
    outputs = contract.get('output_schema') or {}
    return (' '.join(str(goal).split()), _fields(contract.get('input_schema')),
            _fields(outputs.get('normal', outputs)) if isinstance(outputs, dict) else [])


def shortlist(packet, facts, catalog, limit=8):
    """Round-robin across decisions so a long problem cannot crowd out another."""
    definitions = packet.get('tool_definitions', {})
    pool = {r['alias']: definitions[r['alias']] for r in catalog
            if r['alias'].startswith('pool_tool_') and not r.get('locked') and r['alias'] in definitions}
    if not pool:
        return []
    objective = facts.get('objective') or {}
    summary = facts.get('analysis_summary') or facts.get('previous_analysis') or {}
    problems = [objective['problem']] if objective.get('problem') else summary.get('problems', [])
    if not problems:
        issued = packet['facts']
        previous = issued.get('previous_preparation', {}).get('value') or {}
        records = issued.get('problem_summaries', {}).get('value') or previous.get('problems', [])
        problems = [r['problem'] for r in records if isinstance(r, dict) and r.get('problem')]
    queries = [str(p.get('tool_goal') or p) for p in problems if isinstance(p, dict)]
    target = facts.get('contract') or {}
    if target.get('objective'):
        queries = [target['objective']]
    if not queries:
        queries = [str(objective.get('task', '')) + ' ' + str((facts.get('program') or {}).get('functions', []))]
    profiles = {a: _profile(d) for a, d in pool.items()}
    docs = {a: _terms([goal, inputs, outputs]) for a, (goal, inputs, outputs) in profiles.items()}
    df = Counter(term for terms in docs.values() for term in terms)
    weights = {term: math.log(1 + len(pool) / n) for term, n in df.items()}
    # A4 preserves incumbent aliases, which may differ from A1. Match the version.
    mentions = set(re.findall(r'@([0-9a-f]{12})\b', str([summary, objective, problems])))
    required = set(_fields(target.get('input_schema')))
    wanted = set(_fields((target.get('output_schema') or {}).get('normal')))
    ranked = []
    for query in queries:
        terms = _terms(query)
        def score(alias):
            doc = docs[alias]
            overlap = math.fsum(weights[t] for t in doc & terms)
            _, inputs, outputs = profiles[alias]
            overlap += 2 * len(required.intersection(inputs)) + 3 * len(wanted.intersection(outputs))
            return (pool[alias]['version'][:12] in mentions, overlap / math.sqrt(15 + len(doc)))
        # A weak lexical match is a lead, but a zero match should not displace
        # an actual implementation or trigger an irrelevant contract read.
        scores = {a: score(a) for a in sorted(pool)}
        matches = [a for a, value in scores.items() if any(value)]
        if matches:
            ranked.append(sorted(matches, key=scores.get, reverse=True))
    order = list(dict.fromkeys(a for group in zip_longest(*ranked) for a in group if a))[:limit]
    rows = []
    for alias in order:
        goal, inputs, outputs = profiles[alias]
        entry = dict(alias=alias, ref='@' + pool[alias]['version'][:12], purpose=goal[:170])
        if inputs:
            entry['in'] = ','.join(inputs[:5])[:85]
        if outputs:
            entry['out'] = ','.join(outputs[:5])[:85]
        rows.append(entry)
    return rows
