"""Execution-grounded feedback; task labels are never local correctness labels."""


def critic_revision_reason(report, evaluation_spec, training_ids, minimum_coverage, *, parent_report=None,
                           goal_coverage=None):
    """Detect evaluator blind spots on published training interventions only."""
    rows = [r for r in report['rows'] if r['case_id'] in training_ids
            and r['status'] == 'replayed' and not r.get('hard_errors')]
    if not rows:
        return None
    if any('error' in r.get('candidate', {}) for r in rows):
        return 'Critic execution failed on a valid training candidate output'
    coverage = sum(r.get('candidate', {}).get('status', 'unknown') != 'unknown' for r in rows) / len(rows)
    if coverage < minimum_coverage:
        return 'Critic diagnostic coverage is insufficient on training candidate outputs'
    if report['calibrated']:
        return None
    changed = [r for r in rows if r.get('output_changed') and r.get('baseline_reproducible')]
    if not changed:
        return None
    if goal_coverage:
        gaps = []
        for target in goal_coverage['targets']:
            if target.get('role') == 'preservation' and target['verified_metrics']:
                continue
            names = {n for n in target['verified_metrics']
                     if evaluation_spec['metrics'][n]['direction'] in {'min', 'max'}}
            if not names or not any(abs(value) > 1e-9 for r in changed
                                   for n, value in r.get('metric_deltas', {}).items() if n in names):
                gaps.append(target['target'])
        if gaps:
            return 'Changed training outputs have no responsive verified improvement metric for these evaluation targets: ' + repr(gaps)
    if parent_report is not None:
        # This is a Critic sensitivity diagnostic, never a replacement baseline.
        for key in ('baseline_tool', 'critic', 'data'):
            if report['identity'][key] != parent_report['identity'][key]:
                raise ValueError('parent sensitivity comparison requires the same fixed baseline, Critic epoch and replay data')
        previous = {r['case_id']: r for r in parent_report['rows']
                    if r['case_id'] in training_ids and r['status'] == 'replayed'
                    and not r.get('hard_errors') and r.get('baseline_reproducible')}
        intervened = [r for r in changed if r['case_id'] in previous
                      and 'candidate_output' in r and 'candidate_output' in previous[r['case_id']]
                      and r['candidate_output'] != previous[r['case_id']]['candidate_output']]
        directional_parent = {n for n, m in evaluation_spec['metrics'].items()
                              if m['direction'] in {'min', 'max'}}
        if intervened and not any(
                abs(value - previous[r['case_id']]['metric_deltas'][name]) > 1e-9
                for r in intervened for name, value in r.get('metric_deltas', {}).items()
                if name in directional_parent and name in previous[r['case_id']].get('metric_deltas', {})):
            return ('Changed training candidate outputs relative to the search parent have no responsive '
                    'independently verified improvement metric; the fixed original baseline remains unchanged')
    directional = {n for n, m in evaluation_spec['metrics'].items() if m['direction'] in {'min', 'max'}}
    if not any(abs(value) > 1e-9 for r in changed for n, value in r.get('metric_deltas', {}).items() if n in directional):
        return 'Changed training outputs have no responsive independently verified improvement metric; validity checks alone cannot rank this optimization'
    return None


def real_metrics(baseline, candidate):
    old = {t['instance_id']: t for t in baseline['trials']}
    new = {t['instance_id']: t for t in candidate['trials']}
    valid = baseline['complete'] and candidate['complete'] and old.keys() == new.keys()
    failure = [s for s, t in old.items() if not t['task_completed']]
    success = [s for s, t in old.items() if t['task_completed']]
    return {'ece_real': sum(bool(new[s]['task_completed']) for s in failure) / len(failure) if valid and failure else None,
            'cre_real': sum(not new[s]['task_completed'] for s in success) / len(success) if valid and success else None,
            'failure_count': len(failure), 'success_count': len(success), 'complete': valid}


def execution_feedback(baseline_id, scaffold_id, rows, sessions, retained, *, continuation=False):
    feedback = {'baseline': baseline_id, 'scaffold': scaffold_id, 'retained': retained, 'tools': {}}
    for tid, session in sessions.items():
        candidate = session.get('complete_candidate_bundle_id')
        if session.get('protocol') == 'privileged':
            from .inner.selection import paired
            feedback['tools'][tid] = {'tool_id': tid, 'candidate': candidate,
                'scaffold_effect': paired(rows[scaffold_id], rows[candidate]) if candidate in rows else None,
                'incumbent_effect': paired(rows[baseline_id], rows[candidate]) if candidate in rows else None,
                'local_selection_status': session.get('selection_status', session['status']),
                'evaluation_status': session.get('evaluation_status'), 'local_risks': session.get('risks', []),
                'boundary_status': session.get('boundary_status'), 'closure_status': session.get('closure_status'),
                'status': ('continued' if continuation and candidate in rows else
                           'accepted' if candidate == retained else 'rejected' if candidate in rows else session['status']),
                'continuation_head': retained if continuation else None,
                'reason': ('Observed outer execution feedback and offline tool findings'
                           if continuation else 'Actual paired policy outcomes; no local probability or per-call task label'),
                'unresolved_issues': session.get('unresolved_issues', [])}
            feedback['tools'][tid]['candidate_versions'] = session.get('complete_candidate_bundle_ids', [])
            continue
        metrics = real_metrics(rows[scaffold_id], rows[candidate]) if candidate in rows else None
        predicted = session.get('selected_report') or {}
        mismatch = bool(metrics and ((predicted.get('ece_pred') is not None and metrics['ece_real'] is not None
                          and predicted['ece_pred'] > 0 and metrics['ece_real'] <= 0)
                          or (predicted.get('cre_pred') == 0 and metrics['cre_real'] is not None and metrics['cre_real'] > 0)))
        feedback['tools'][tid] = {'tool_id': tid, 'candidate': candidate, 'scaffold_effect': metrics,
            'local_selection_status': session.get('selection_status', session['status']),
            'evaluation_status': session.get('evaluation_status'), 'local_risks': session.get('risks', []),
            'boundary_status': session.get('boundary_status'), 'closure_status': session.get('closure_status'),
            'incumbent_effect': real_metrics(rows[baseline_id], rows[candidate]) if candidate in rows else None,
            'prediction': {k: predicted.get(k) for k in ('ece_pred', 'cre_pred', 'prediction_coverage')},
            'critic': session.get('critic'), 'prediction_mismatch': mismatch,
            'status': 'accepted' if candidate == retained else ('rejected' if candidate in rows else session['status']),
            'reason': 'Task-level paired intervention; no per-call correctness label is inferred',
            'unresolved_issues': session.get('unresolved_issues', [])}
    return feedback
