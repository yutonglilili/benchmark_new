"""ECE/CRE selection, evidence-backed exploration and fixed-baseline promotion."""
from .registry import fingerprint


def retain_candidate(baseline, candidate, *, allow_tie=False):
    if not baseline['complete'] or not candidate['complete']:
        return False
    old = {t['instance_id']: t for t in baseline['trials']}
    new = {t['instance_id']: t for t in candidate['trials']}
    if old.keys() != new.keys():
        return False
    return score(candidate) >= score(baseline) if allow_tie else score(candidate) > score(baseline)


def score(row):
    return row['success_count'], row['reward_sum'], row['execution_success_count']


def promote(baseline_id, rows, *, scaffold_id=None, tool_candidates=()):
    branches = set(tool_candidates)
    if branches and scaffold_id not in rows:
        raise ValueError('tool promotion requires the actual paired scaffold result')
    eligible = [name for name, row in rows.items() if name != baseline_id
                and retain_candidate(rows[baseline_id], row)
                and (name not in branches or retain_candidate(rows[scaffold_id], row, allow_tie=True))]
    return sorted(eligible, key=lambda n: (*[-x for x in score(rows[n])], n))[0] if eligible else baseline_id


def exploration_key(report, common_diagnostics=None):
    if common_diagnostics is not None:
        deltas = [[value for name, value in row.get('metric_deltas', {}).items()
                   if (row['case_id'], name) in common_diagnostics] for row in report['rows']]
        improved = sum(any(v > 1e-9 for v in values) and not any(v < -1e-9 for v in values) for values in deltas)
        regressed = sum(any(v < -1e-9 for v in values) for values in deltas)
        return report.get('objective_repair_count', 0), -regressed, improved
    return (report.get('objective_repair_count', 0), -report.get('diagnostic_regression_count', 0),
            report.get('diagnostic_improvement_count', 0))


def exploration_risks(report):
    risks = ['ece_cre_not_trusted']
    if not report.get('verified_metrics', report['identity'].get('verified_metrics', [])):
        risks.append('no_verified_local_metric')
    if report.get('critic_errors'):
        risks.append('critic_execution_errors')
    if report.get('reproducible_count', 0) < report.get('case_count', 0):
        risks.append('baseline_not_fully_reproducible')
    if report.get('diagnostic_regression_count'):
        risks.append('measured_local_regressions')
    if not report.get('objective_repair_count') and not report.get('diagnostic_improvement_count'):
        risks.append('no_measured_local_gain')
    if report.get('unknown_metrics'):
        risks.append('partially_supported_metrics')
    return risks


def select_tool(reports, proposals, settings, *, incumbent=None):
    eligible = {v: r for v, r in reports.items() if r['readiness']['status'] == 'ok'
                and not r['tool_errors'] and not r['hard_errors']}
    if len({fingerprint([r['context_id'], r['calibrated'],
        {k: r['identity'].get(k) for k in ('critic', 'calibration_id', 'data', 'baseline_tool',
                                         'evaluation_spec', 'verified_metrics')}]) for r in eligible.values()}) > 1:
        raise ValueError('local selection requires one context and one frozen Critic epoch')
    trusted = {v: r for v, r in eligible.items() if r['calibrated']
               and r['prediction_coverage'] >= settings['local_prediction_min_coverage']
               and r['ece_pred'] is not None and r['cre_pred'] is not None
               and r['cre_pred'] <= settings['local_cre_max'] and r['ece_pred'] > 0}
    nondominated = {v: r for v, r in trusted.items() if not any(
        other['ece_pred'] >= r['ece_pred'] and other['cre_pred'] <= r['cre_pred']
        and (other['ece_pred'] > r['ece_pred'] or other['cre_pred'] < r['cre_pred'])
        for w, other in trusted.items() if w != v)}
    if nondominated:
        best = max((r['ece_pred'], -r['cre_pred']) for r in nondominated.values())
        ties = [v for v, r in nondominated.items() if (r['ece_pred'], -r['cre_pred']) == best]
        chosen = incumbent if incumbent in ties else min(ties, key=lambda v: eligible[v]['identity']['tool'])
        return {'status': 'provisional', 'selected': chosen,
                'reason': 'calibrated non-dominated ECE gain within CRE bound', 'ordering': 'ece_cre',
                'evaluation_status': 'trusted_prediction', 'risks': []}
    exploration = [v for v, r in eligible.items() if proposals[v].get('evidence_refs')
                   and proposals[v].get('hypothesis') and r.get('candidate_valid_count', r['reproducible_count']) > 0
                   and (r['cre_pred'] is None or r['cre_pred'] <= settings['local_cre_max'])
                   and (not r['calibrated'] or r['ece_pred'] is None or r['cre_pred'] is None)]
    if exploration:
        measured = [v for v in exploration if 'rows' in eligible[v]]
        common = None
        if measured:
            if len(measured) != len(exploration):
                raise ValueError('exploration comparisons cannot mix missing and available row evidence')
            common = set.intersection(*[{(row['case_id'], name) for row in eligible[v]['rows']
                                        for name in row.get('metric_deltas', {})} for v in measured])
        best = max(exploration_key(eligible[v], common) for v in exploration)
        ties = [v for v in exploration if exploration_key(eligible[v], common) == best]
        chosen = incumbent if incumbent in ties else min(ties, key=lambda v: eligible[v]['identity'].get('tool', v))
        return {'status': 'exploration', 'selected': chosen, 'ordering': 'local_evidence_only',
                'evaluation_status': 'untrusted_exploration', 'risks': exploration_risks(eligible[chosen]),
                'equally_supported': len(ties) > 1, 'evidence_key': list(best),
                'common_diagnostic_measurements': len(common) if common is not None else None,
                'reason': 'best available evidence-grounded exploration; local regressions or unknown evaluation do not certify improvement'}
    return {'status': 'no_improvement', 'selected': None, 'reason': 'no justified candidate passed selection', 'ordering': None}
