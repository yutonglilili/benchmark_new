"""Paired actual outcomes first; local diagnostics are bounded exploration."""
from ..registry import fingerprint


def paired(baseline, candidate, *, tool_id=None, tool_ids=None, executions=()):
    old = {t['instance_id']: t for t in baseline['trials']}
    new = {t['instance_id']: t for t in candidate['trials']}
    if not baseline['complete'] or not candidate['complete'] or old.keys() != new.keys():
        return {'status': 'unknown', 'reason': 'incomplete or different seed cohort'}
    result = {'status': 'measured', 'seeds': sorted(old), 'success_gain': sum(bool(new[s]['task_completed']) - bool(t['task_completed']) for s, t in old.items()),
            'regressed_seeds': [s for s, t in old.items() if t['task_completed'] and not new[s]['task_completed']],
            'reward_gain': sum(new[s].get('reward', 0) - t.get('reward', 0) for s, t in old.items()),
            'execution_success_gain': sum(bool(new[s].get('execution_success')) - bool(t.get('execution_success')) for s, t in old.items()),
            'scope': 'Same-seed reset and frozen scaffold intervention; not exact physical snapshot restoration'}
    result['scores'] = {side: [sum(bool(t['task_completed']) for t in row['trials']),
                              sum(t.get('reward', 0) for t in row['trials']),
                              sum(bool(t.get('execution_success')) for t in row['trials'])]
                        for side, row in (('baseline', baseline), ('candidate', candidate))}
    if tool_id is not None:
        target_tools = tool_ids or [tool_id]
        coverage, execution_ids = {}, {}
        for side, row in (('baseline', baseline), ('candidate', candidate)):
            coverage[side] = {}
            execution_ids[side] = {}
            for seed in old:
                matches = [e for e in executions if e['version'] == row['candidate'] and e['seed'] == seed]
                trial = next(t for t in row['trials'] if t['instance_id'] == seed)
                if trial.get('artifact_dir'):
                    matches = [e for e in matches if e['id'] == fingerprint(
                        [e['group'], row['candidate'], trial['artifact_dir']])]
                execution_ids[side][str(seed)] = matches[0]['id'] if len(matches) == 1 else None
                if len(matches) != 1:
                    coverage[side][str(seed)] = None
                    continue
                capture = matches[0].get('capture', {})
                counts = [capture.get('tools', {}).get(tid, {}).get('total') for tid in target_tools]
                if capture.get('complete') and not capture.get('recording_errors'):
                    counts = [0 if n is None else n for n in counts]
                total = sum(counts) if all(type(n) is int and n >= 0 for n in counts) else None
                coverage[side][str(seed)] = total if type(total) is int and total >= 0 else None
        result['execution_ids_by_seed'] = execution_ids
        called = [s for s in old if (coverage['candidate'][str(s)] or 0) > 0]
        gained = [s for s in old if not old[s]['task_completed'] and new[s]['task_completed']]
        result['target_execution'] = {
            'tool_id': tool_id, 'calls_by_seed': coverage, 'candidate_called_seeds': sorted(called),
            'unexercised_gained_seeds': sorted(s for s in gained if s not in called),
            'supported_success_gain': sum(bool(new[s]['task_completed']) - bool(old[s]['task_completed']) for s in called),
            'supported_reward_gain': sum(new[s].get('reward', 0) - old[s].get('reward', 0) for s in called),
            'scope': 'Invocation is necessary for attributing an outcome to this tool, but does not prove causality. '
                     'Uncalled or unknown executions cannot validate the modified algorithm.'}
        if tool_ids is not None:
            result['target_execution']['tool_ids'] = list(tool_ids)
    return result


def select(reports, *, incumbent=None, continue_latest=False):
    signatures = {fingerprint({k: r['identity'][k] for k in ('baseline_tool', 'data', 'checks', 'contexts')}) for r in reports.values()}
    if len(signatures) > 1: raise ValueError('candidate comparison context changed')
    eligible = {v: r for v, r in reports.items() if not r['tool_errors'] and not r['hard_errors']
                and (r['candidate_valid_count'] > 0 or
                     r.get('structurally_valid') and r.get('live_status') == 'complete')
                and all(row['baseline_reproducible'] for row in r['rows'])}
    eligible = {v: r for v, r in eligible.items() if r.get('live_status') != 'incomplete'
                and r.get('live_comparison', {}).get('status') != 'unknown'}
    if not eligible: return {'status': 'no_improvement', 'selected': None, 'evaluation_status': 'insufficient', 'risks': []}
    def key(r):
        live = r.get('live_comparison', {})
        measured = live.get('status') == 'measured'
        success_gain = live.get('success_gain', 0)
        reward_gain = live.get('reward_gain', 0)
        responsive = sum(any(v > 1e-9 for d in row['diagnostics'].values() for v in d['deltas'].values()) for row in r['rows'])
        regressed = sum(any(v < -1e-9 for d in row['diagnostics'].values() for v in d['deltas'].values()) for row in r['rows'])
        # Full-cohort task outcomes decide selection. Invocation coverage is
        # attribution evidence, never a substitute for aggregate performance.
        actual = live.get('scores', {}).get('candidate')
        if actual is None and r.get('live_trials'):
            trials = r['live_trials']
            actual = [sum(bool(t['task_completed']) for t in trials),
                      sum(t.get('reward', 0) for t in trials),
                      sum(bool(t.get('execution_success')) for t in trials)]
        if actual is None:
            actual = [success_gain, reward_gain, live.get('execution_success_gain', 0)]
        return (int(measured), *actual, responsive - regressed)
    best = max(key(r) for r in eligible.values())
    ties = [v for v, r in eligible.items() if key(r) == best]
    best_candidate = incumbent if incumbent in ties else min(ties)
    chosen = next(reversed(eligible)) if continue_latest else best_candidate
    row = eligible[chosen]
    measured = row.get('live_comparison', {}).get('status') == 'measured'
    target = row.get('live_comparison', {}).get('target_execution', {})
    exercised = measured and bool(target.get('candidate_called_seeds'))
    live = row.get('live_comparison', {})
    improved = live.get('success_gain', 0) > 0 or (live.get('success_gain', 0) == 0 and live.get('reward_gain', 0) > 1e-9)
    return {'status': 'provisional' if exercised and improved else 'exploration', 'selected': chosen,
            'evaluation_status': 'actual_development_execution' if exercised else
                                 'target_not_exercised' if measured else 'local_diagnostics_only',
            'risks': ([] if measured else ['not_yet_physically_validated']) +
                     (['target_execution_missing_or_unreached'] if measured and not exercised else []) +
                     (['some_success_gains_did_not_execute_target'] if target.get('unexercised_gained_seeds') else []) +
                     (['some_changes_have_no_historical_replay'] if row.get('unreplayed_changed_tools') else []) +
                     (['partial_or_unbound_factual_checks'] if any(r['unknowns'] for r in row['rows']) else []),
            'best_development_candidate': best_candidate,
            'continuation_rule': 'latest_valid_revision' if continue_latest else 'best_development_score',
            'reason': ('Latest valid offline candidate; inspect diagnostics and unknowns' 
                       if continue_latest else 'Full-cohort success, reward and execution success; per-seed losses and invocation coverage are diagnostics')}
