"""Continuous development lineage, separate from best observed performance."""
from .selection import score


def skeleton_selection(plan, available, default_version):
    """Agent selects an earned source; scores never impose a skeleton parent.

    base_version is the package staging origin, not a constraint on policy text.
    reference_versions records additional generations used for merge/rewrite.
    """
    selection = plan.get('skeleton_selection')
    if selection is None:
        return {'base_version': default_version, 'strategy': 'inherit',
                'reference_versions': [], 'reason': 'Use the supplied default package.'}
    if not isinstance(selection, dict):
        raise ValueError('skeleton_selection must be an object')
    version = selection.get('base_version')
    if not isinstance(version, str) or version not in available:
        raise ValueError('skeleton base_version must be an earned published package')
    if selection.get('strategy') not in {'inherit', 'merge', 'rewrite'}:
        raise ValueError('skeleton strategy must be inherit, merge or rewrite')
    refs = selection.get('reference_versions', [])
    if not isinstance(refs, list) or any(not isinstance(v, str) or v not in available for v in refs):
        raise ValueError('skeleton references must be earned published packages')
    if not isinstance(selection.get('reason'), str) or not selection['reason'].strip():
        raise ValueError('skeleton selection requires a trace-grounded reason')
    return {**selection, 'reference_versions': list(dict.fromkeys(refs))}


def continuation_head(baseline_id, scaffold_id, sessions, rows, *, integrated_id=None):
    """Deliver this round's integrated program even when task scores regress.

    Invalid drafts are not deliveries. Missing physical results are an
    infrastructure/incomplete-evidence condition, never a silent rollback.
    This does not choose the next round's skeleton source: the agent does that.
    Sessions are in execution order and integrate changes into the chosen scaffold.
    """
    head = scaffold_id
    for session in sessions.values():
        if session.get('complete_candidate_bundle_id'):
            head = session['complete_candidate_bundle_id']
    if integrated_id is not None:
        head = integrated_id
    if head not in rows or not rows[head]['complete']:
        raise ValueError('continuation head requires a complete development cohort; no automatic rollback')
    if baseline_id not in rows:
        raise ValueError('continuation comparison is missing its parent')
    return head


def best_observed(previous, rows, stage):
    """Audit record only; it never chooses the next generation's parent."""
    best = previous
    for name, row in rows.items():
        if row['complete'] and (best is None or tuple(score(row)) > tuple(best['score'])):
            best = {'version': name, 'score': list(score(row)), 'stage': stage}
    return best
