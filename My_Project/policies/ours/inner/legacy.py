"""Offline tool development over recorded public inputs and privileged snapshots."""
from pathlib import Path

from ..artifacts import read_json, verify_bundle, verify_tool_diff, write_json
from ..registry import tool_view, fingerprint
from ..evidence import scoped_archive, all_development_succeeded, recorded_development_success
from ..discovery import evidence_ids
from ..caller_context import caller_context
from ..scheduler import ToolSession
from .evidence import publish_cases, validate_queries, has_training_facts
from .evaluate import validate_checks
from .package import PackageEvaluator, package_cases, package_signature, candidate_catalog
from .selection import select, paired


def development_completion(reports, scaffold_version, seeds, root=None, *, prior_inner=False, head_version=None):
    """A completed inner comparison may succeed on either public-policy side."""
    for version, report in reports.items():
        if (head_version is None or version == head_version) and all_development_succeeded(report.get('live_trials', []), seeds):
            return {'version': version, 'report_candidate': version, 'side': 'candidate'}
        if (head_version is None or scaffold_version == head_version) and all_development_succeeded(report.get('live_baseline_trials', []), seeds):
            return {'version': scaffold_version, 'report_candidate': version, 'side': 'baseline'}
    if root is not None and (prior_inner or any(r.get('live_status') == 'complete' for r in reports.values())):
        observed = recorded_development_success(root, {head_version} if head_version else {scaffold_version, *reports}, seeds)
        if observed:
            return observed | {'report_candidate': None if observed['version'] == scaffold_version else observed['version'],
                               'side': 'baseline' if observed['version'] == scaffold_version else 'candidate'}
    return None


def candidate_interventions(archive, base, versions, training_seeds, *, execution_ids=None, whole_package=False):
    """Include exact paired runs, even when they never reach this tool."""
    data = archive if whole_package else scoped_archive(archive, base)
    executions = [e for e in data['executions'] if e['version'] in versions and e['seed'] in training_seeds
                  and (execution_ids is None or e['id'] in execution_ids)]
    ids = {i for e in executions for i in e['case_ids']}
    return {'cases': [c for c in data['cases'] if c['id'] in ids], 'executions': executions}


class LegacyOfflineLoop:
    def __init__(self, campaign):
        self.campaign = campaign

    def run(self, ctx, number, scaffold, target, budget):
        owner = self.campaign
        tid = target['tool_id']
        ctx['scaffold_id'] = scaffold['version']
        base = tool_view(scaffold, ctx['task']['task_id'], tid)
        name = f'outer_{number:03d}_{tid}'
        session = ToolSession(ctx['root'] / 'sessions' / f'{number:03d}', tid, scaffold, base['contexts'], target)
        final = ctx['root'] / 'sessions' / f'{number:03d}' / (tid + '_result.json')
        if final.exists():
            saved = read_json(final)
            if saved['scaffold_id'] != scaffold['version']: raise ValueError('session scaffold changed')
            ctx['archive'] = read_json(ctx['root'] / saved['archive_file'])
            if saved.get('complete_candidate_bundle_id'):
                verify_bundle(read_json(ctx['root'] / 'bundles' / saved['complete_candidate_bundle_id'] / 'bundle.json'))
            return saved
        # Keep compatible calls from this frozen scaffold: a fresh rollout may
        # fail upstream and never reach an otherwise replayable tool.
        capture_scaffold = ctx.get('offline_capture_scaffold', scaffold)
        data = package_cases(ctx['archive'], capture_scaffold, ctx['task']['task_id'], owner.settings['max_cases'])
        reference = ctx.get('reference_validation', {}).get(tid)
        if reference and reference['status'] not in {'verified', 'missing_inputs', 'non_replayable_output'}:
            session.state.update(status='deferred', reason=reference['status'])
            return owner._finish_session(ctx, number, session, final)
        if not base['spec']['replayable'] or not data['cases']:
            session.state.update(status='deferred', reason='no compatible replayable calls')
            return owner._finish_session(ctx, number, session, final)
        # Missing facts are an explicit mechanism blocker, never a fallback critic.
        training_seeds = set(owner._developer_seeds())
        if not has_training_facts(data, training_seeds):
            session.state.update(status='deferred', reason='no matched training-side same-call privileged evidence')
            return owner._finish_session(ctx, number, session, final)
        workspace = owner.workspace(ctx['task'], 'tool_' + tid)
        actor = ctx.setdefault('tool_agents', {}).get(tid)
        if actor is None:
            actor = owner.agent_type(owner.config, ctx['root'] / 'actors' / ('tool_' + tid), workspace,
                                     'tool_' + tid, cancelled=owner.cancelled)
            ctx['tool_agents'][tid] = actor
        tool_ctx = ctx | {'workspace': workspace, 'actor': actor, 'optimization': target['optimization'],
                          'tool_template': 'tool_privileged.md'}
        tool_ctx['tool_context'] = owner.publish(workspace, name + '_tool_context.json', {
            'task_id': ctx['task']['task_id'], 'tool_id': tid, 'scaffold_id': scaffold['version'],
            'recorded_input_program': capture_scaffold['version'],
            'contract': base['spec'], 'call_contexts': base['contexts'], 'optimization': target['optimization'],
            'caller_context': caller_context(Path(scaffold['files']['policy.py']).read_text(), tid),
            'optimizable_tool_ids': sorted(scaffold['registry']['tools']),
            'public_interfaces': scaffold['contracts'],
            'human_policy': {'enabled': bool(owner.settings.get('human_policy_enabled', False)),
                             'module': 'inputs/human_policy.py' if owner.settings.get('human_policy_enabled') else None,
                             'rules': 'inputs/human_policy_rules.json' if owner.settings.get('human_policy_enabled') else None},
            'candidate_capability': 'public captured inputs only; no privileged API or developer evidence files'})
        task_doc = ctx['workspace'] / 'inputs/task.md'
        if task_doc.exists(): owner.publish(workspace, 'task.md', task_doc.read_text(), text=True)
        checks = validate_checks(target['optimization'].get('privileged_checks', []))
        evaluator = PackageEvaluator(ctx['runner'], capture_scaffold, ctx['task']['task_id'], tid)
        reports, bundles = {}, {}
        parent = scaffold
        completed_version = None
        completion = None
        search = {'selected': None}
        root = ctx['root'] / 'offline' / name
        session.state.update(protocol='privileged', submissions=[], search_history=[], duplicate_candidates=[], unresolved_issues=[])
        # The recorded input/check set stays fixed through the offline iterations.
        training = owner._developer_archive(data)
        visible_ids = {c['id'] for c in training['cases']}
        case_file = publish_cases(owner, workspace, name, training, public_workspace=ctx['workspace'])
        additional = []
        additional_ids = set()
        def visible_report(r):
            return {k: r[k] for k in ('protocol', 'tool_id', 'scope', 'changed_tools',
                'unreplayed_changed_tools', 'rows', 'candidate_valid_count',
                'hard_errors', 'tool_errors') if k in r}
        for slot in range(owner.settings['actor_submissions_per_tool']):
            stage = name + f'_actor_{slot + 1:03d}'
            context = {'target': target, 'tool_context': tool_ctx['tool_context'], 'public_task': 'inputs/task.md',
                'search_parent': parent['version'],
                'search_decision': {k:search[k] for k in ('selected','evaluation_status','risks') if k in search},
                'case_data': case_file, 'privileged_api': 'inputs/privileged_api.py',
                'human_policy': ('inputs/human_policy.py' if owner.settings.get('human_policy_enabled') else None),
                'factual_checks': checks,
                'additional_evidence': additional,
                'related_candidates': candidate_catalog(owner, ctx, workspace, number, stage),
                'cases': {'cases': [{k: c[k] for k in ('id', 'seed', 'call_site_id', 'privileged_status') if k in c}
                                    for c in training['cases'][:12]]},
                'allowed_evidence_refs': sorted(evidence_ids(training) | additional_ids),
                'candidate_evaluations': {v: owner.publish(workspace, stage + '_' + v + '_report.json', visible_report(r)) for v, r in reports.items()},
                'submission_history': [{k: s[k] for k in ('stage', 'status', 'error', 'proposal', 'handoff') if k in s}
                    for s in session.state['submissions']],
                'unresolved_issues': session.state['unresolved_issues'], 'search_history': session.state['search_history'],
                'remaining_submissions_including_this': owner.settings['actor_submissions_per_tool'] - slot,
                'scope': 'Recorded public inputs and matching read-only snapshots. Candidate feedback is offline replay and factual diagnostics only.'}
            feedback = owner.publish(workspace, stage + '_context.json', context)
            submission = owner._submit(tool_ctx, stage, budget, 'actor', parent=parent, tool_id=tid, feedback=feedback)
            tool_ctx.pop('repair_draft', None)
            session.state['submissions'].append(submission)
            session.state['status'] = 'searching'; session.save()
            ctx['ledger'].record(stage, {'tool_id': tid, 'outer': number, 'status': submission['status'],
                'parent_tool_version': parent['hashes'][f'tools/{tid}.py'], 'submission': submission})
            if submission.get('handoff'):
                action = submission['handoff']['action']
                if action == 'collect_evidence':
                    raise ValueError('legacy evidence request requires an explicit outer boundary repair')
                session.state['unresolved_issues'].append(submission['handoff'])
                if action in ('policy_repair', 'boundary_repair'):
                    session.state['status'] = 'boundary_failed'; break
                if action == 'stop' and reports: break
                continue
            if not submission.get('bundle'):
                if submission.get('repair_draft'): tool_ctx['repair_draft'] = submission['repair_draft']
                continue
            bundle = submission['bundle']
            verify_tool_diff(Path(bundle['files']['policy.py']).parent, scaffold, sorted(scaffold['registry']['tools']))
            signature = package_signature(bundle)
            if signature == package_signature(scaffold) or signature in {package_signature(b) for b in bundles.values()}:
                session.state['duplicate_candidates'].append({'stage': stage, 'reason': 'unchanged or duplicate algorithm'})
                continue
            version = bundle['version']; bundles[version] = bundle
            path = root / (version + '.json')
            report = evaluator.evaluate(bundle, data, checks, path)
            reports[version] = report
            search = select(reports, incumbent=search.get('selected'), continue_latest=True)
            parent = bundles[search['selected']] if search['selected'] else scaffold
            session.state['search_history'].append({'stage': stage, 'selected_parent': parent['version'],
                'decision': {k:search[k] for k in ('selected','evaluation_status','risks') if k in search}})
            session.save()
            if completion:
                break
        selection = select({completed_version: reports[completed_version]} if completed_version else reports,
                           incumbent=search.get('selected'), continue_latest=True)
        boundary = session.state['status'] == 'boundary_failed'
        replay_valid = sum(r['candidate_valid_count'] > 0 and not r['hard_errors'] and not r['tool_errors']
                           and all(row['baseline_reproducible'] for row in r['rows']) for r in reports.values())
        valid = sum(r['candidate_valid_count'] > 0
                    and not r['hard_errors'] and not r['tool_errors']
                    and all(row['baseline_reproducible'] for row in r['rows']) for r in reports.values())
        session.state.update(selection, candidate_versions=list(bundles), selection_status=selection['status'],
            evaluation_completed=bool(reports), boundary_status='needs_outer_repair' if boundary else 'unchanged',
            delivery_status='candidate_ready' if selection['selected'] else 'no_eligible_candidate',
            valid_replay_candidate_count=replay_valid, evaluation_valid_candidate_count=valid,
            replay_completed=any(r['rows'] for r in reports.values()),
            offline_replay_reports={v: str(root / (v + '.json')) for v in reports},
            selected_report=reports.get(selection['selected']), complete_candidate_bundle_id=selection['selected'],
            development_complete=completion is not None, development_completion=completion,
            verified_scope='Offline public-input replay and recorded factual diagnostics only',
            closure_status='boundary_failed' if boundary else 'completed' if valid else 'inner_incomplete')
        if boundary: session.state['status'] = 'boundary_failed'
        return owner._finish_session(ctx, number, session, final)
