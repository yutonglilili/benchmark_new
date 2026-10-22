"""Training-only target bindings; mathematical support is not task correctness."""


def validate_target_bindings(spec, targets=None):
    bindings = spec.get('target_coverage', [])
    if not isinstance(bindings, list):
        raise ValueError('target_coverage must be a list')
    seen = set()
    for binding in bindings:
        if not isinstance(binding, dict):
            raise ValueError('target coverage entries must be objects')
        target, metrics = binding.get('target'), binding.get('metrics')
        if not isinstance(target, str) or not target.strip() or target in seen:
            raise ValueError('target coverage requires unique nonempty target strings')
        seen.add(target)
        if targets is not None and target not in targets:
            raise ValueError('target coverage must name an exact supplied evaluation target')
        if (not isinstance(metrics, list)
                or any(not isinstance(m, str) or m not in spec['metrics'] for m in metrics)
                or len(set(metrics)) != len(metrics)):
            raise ValueError('target coverage must bind distinct declared metrics')
        if not isinstance(binding.get('reason'), str) or not binding['reason'].strip():
            raise ValueError('target coverage requires a reason, including unsupported targets')
        if binding.get('role', 'improvement') not in {'improvement', 'preservation'}:
            raise ValueError('target coverage role must be improvement or preservation')


def target_coverage(spec, checks, optimization, training, revisions, runner, source):
    targets = (optimization or {}).get('evaluation_targets', [])
    bindings = {b['target']: b for b in spec.get('target_coverage', [])}
    verified = set(checks['verified_metrics'])
    cases = {c['id']: c for c in training['cases']}
    responsive = set()
    for row in revisions:
        case = cases.get(row['case_id'])
        if (case is None or 'baseline_output' not in row or 'candidate_output' not in row
                or row['baseline_output'] == row['candidate_output']):
            continue
        before = runner.assess(source, case, row['baseline_output'], evaluation_spec=spec)
        after = runner.assess(source, case, row['candidate_output'], evaluation_spec=spec)
        for metric in verified:
            a, b = before.get('metrics', {}).get(metric), after.get('metrics', {}).get(metric)
            if (spec['metrics'][metric]['direction'] in {'min', 'max'}
                    and a is not None and b is not None and abs(a - b) > 1e-9):
                responsive.add(metric)
    rows = []
    for target in targets:
        binding = bindings.get(target)
        supported = sorted(verified & set(binding['metrics'])) if binding else []
        rows.append({'target': target, 'verified_metrics': supported,
                     'role': binding.get('role', 'improvement') if binding else 'improvement',
                     'responsive_metrics': sorted(set(supported) & responsive),
                     'status': 'mathematically_supported' if supported else 'unknown',
                     'reason': binding['reason'] if binding else 'Critic supplied no target-to-metric binding'})
    return {'targets': rows, 'supported_target_count': sum(bool(r['verified_metrics']) for r in rows),
            'responsive_target_count': sum(bool(r['responsive_metrics']) for r in rows),
            'unknown_targets': [r['target'] for r in rows if not r['verified_metrics']],
            'scope': 'Agent-declared relevance, independently verified mathematics and training-only response; not task truth'}


def diagnostic_quality(checks, coverage, retained_metrics):
    verified = set(checks['verified_metrics'])
    return (checks.get('diagnostic_usable', checks['usable']), coverage['responsive_target_count'],
            coverage['supported_target_count'], len(verified & set(retained_metrics)),
            len(verified), checks['check_pass_count'], -len(checks['errors']), checks['assessment_coverage'])
