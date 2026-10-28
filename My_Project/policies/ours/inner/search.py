"""Bounded batches and Agent-selected elites over a frozen offline comparison."""
from pathlib import Path

from ..artifacts import (read_json, safe_file, stage_bundle, verify_bundle,
                         verify_tool_diff, write_json, semantic_digest)
from ..caller_context import caller_context
from ..discovery import evidence_ids
from ..registry import fingerprint, tool_view
from ..routing import validate_handoff, validate_tool_proposal
from ..scheduler import ToolSession, ModelStageTimeout
from ..evidence import scoped_archive
from .evidence import has_training_facts, publish_cases
from .evaluate import validate_checks, recorded_contract_diagnostics
from .package import PackageEvaluator


def eligible(report):
    """Mechanical eligibility is not a claim of numerical or physical quality."""
    return (report.get('candidate_valid_count', 0) > 0
            and not report.get('hard_errors') and not report.get('tool_errors')
            and bool(report.get('rows'))
            and all(row.get('baseline_reproducible') for row in report['rows']))


def report_view(owner, workspace, stage, version, report):
    """Keep complete numerical outputs on disk and give the model useful indices."""
    public = {k: v for k, v in report.items() if k != 'per_tool_reports'}
    return {'report': owner.publish(workspace, stage + '_' + version + '_report.json', public),
        'summary': {k: report[k] for k in ('candidate_valid_count', 'hard_errors', 'tool_errors', 'case_count',
            'baseline_hard_errors', 'baseline_contract_valid_count', 'contract_repair_count',
            'contract_regression_count') if k in report},
        'diagnostic_checks': sorted({k for row in report['rows'] for k in row.get('diagnostics', {})}),
        'unknown_case_count': sum(bool(row.get('unknowns')) for row in report['rows'])}


def validate_batch(value, limit, parents, evidence, *, validate_entries=True):
    if not isinstance(value, dict) or not isinstance(value.get('candidates'), list):
        raise ValueError('batch.json requires a candidates list')
    rows = value['candidates']
    if len(rows) > limit:
        raise ValueError('too many candidates in this inner round')
    slots = []
    for row in rows:
        if not isinstance(row, dict) or type(row.get('slot')) is not int or not 1 <= row['slot'] <= limit:
            raise ValueError('candidate slot must be an integer in the supplied range')
        slots.append(row['slot'])
        if not validate_entries:
            continue
        if row.get('parent_version') not in parents:
            raise ValueError('candidate parent must be the baseline or a previously retained candidate; '
                             f'received={row.get("parent_version")!r}, allowed={sorted(parents)!r}')
        validate_tool_proposal(row, evidence)
    if len(set(slots)) != len(slots):
        raise ValueError('duplicate candidate slots')
    return value


def inner_batch_delivery_problems(workspace, spec):
    """Apply public batch admission rules before the model ends its turn."""
    import ast
    root = (Path(workspace) / spec['directory']).resolve()
    if not root.is_relative_to((Path(workspace) / 'outputs').resolve()):
        raise ValueError('inner batch directory must remain in workspace outputs')
    decision, batch_path = root / 'decision.json', root / 'batch.json'
    if decision.exists():
        if batch_path.exists():
            raise ValueError('submit a batch or a boundary handoff, not both')
        handoff = validate_handoff(read_json(safe_file(root, 'decision.json')),
            evidence_ids=set(spec['evidence_refs']),
            source=safe_file(root, 'c001/policy.py').read_text(),
            optimization=spec['optimization'])
        if handoff['action'] not in {'boundary_repair', 'policy_repair'}:
            raise ValueError('new observations require boundary_repair; inner simulation is disabled')
        return []
    batch = validate_batch(read_json(safe_file(root, 'batch.json')),
        spec['maximum'], set(spec['parents']), set(spec['evidence_refs']))
    if not batch['candidates']:
        raise ValueError('a generation batch needs candidates or a boundary handoff')
    validate_checks(batch.get('factual_checks', []))
    tid = spec['tool_id']
    if not isinstance(tid, str) or Path(tid).name != tid or tid in {'.', '..'}:
        raise ValueError('invalid tool ID')
    for row in batch['candidates']:
        name = f'c{row["slot"]:03d}/tools/{tid}.py'
        source = safe_file(root, name).read_text()
        if not source.strip():
            raise ValueError('empty candidate tool: ' + name)
        ast.parse(source, filename=name)
    return []


def validate_selection(value, pool, reports, maximum, evidence):
    if not isinstance(value, dict) or not isinstance(value.get('selected'), list):
        raise ValueError('selection.json requires selected candidate explanations')
    selected = value['selected']
    if len(selected) > maximum:
        raise ValueError('too many retained tool candidates')
    versions = []
    for row in selected:
        if not isinstance(row, dict) or row.get('version') not in pool:
            raise ValueError('selected version must belong to the evaluated current pool')
        version = row['version']
        if not eligible(reports[version]):
            raise ValueError('selected candidate failed replay, frozen scope or contracts')
        for key in ('reason', 'limitations'):
            if not isinstance(row.get(key), str) or not row[key].strip():
                raise ValueError('selected candidate requires ' + key)
        validate_tool_proposal({'hypothesis': row['reason'], 'evidence_refs': row.get('evidence_refs')}, evidence)
        versions.append(version)
    if len(set(versions)) != len(versions):
        raise ValueError('duplicate retained candidate')
    if value.get('action') not in {'continue', 'deliver', 'return_to_outer'}:
        raise ValueError('selection action must be continue|deliver|return_to_outer')
    if not isinstance(value.get('reason'), str) or not value['reason'].strip():
        raise ValueError('selection requires a decision reason')
    if value['action'] == 'continue':
        for key in ('remaining_problem', 'next_change', 'offline_test'):
            if not isinstance(value.get(key), str) or not value[key].strip():
                raise ValueError('continue requires a concrete ' + key)
    if value['action'] == 'return_to_outer':
        if not isinstance(value.get('handoff'), dict):
            raise ValueError('return_to_outer requires a boundary handoff')
    return versions


def run(owner, ctx, number, scaffold, target, budget):
    tid = target['tool_id']
    base = tool_view(scaffold, ctx['task']['task_id'], tid)
    name = f'outer_{number:03d}_{tid}'
    final = ctx['root'] / 'sessions' / f'{number:03d}' / (tid + '_result.json')
    if final.exists():
        saved = read_json(final)
        if saved['scaffold_id'] != scaffold['version']:
            raise ValueError('offline direction scaffold changed')
        for version in saved.get('complete_candidate_bundle_ids', []):
            verify_bundle(read_json(ctx['root'] / 'bundles' / version / 'bundle.json'))
        ctx['archive'] = read_json(ctx['root'] / saved['archive_file'])
        return saved
    session = ToolSession(final.parent, tid, scaffold, base['contexts'], target)
    data = scoped_archive(ctx['archive'], base, version=scaffold['version'], limit=owner.settings['max_cases'])
    data = owner._developer_archive(data)
    if (not base['spec']['replayable'] or not any(c.get('input_replayable') for c in data['cases'])
            or not has_training_facts(data, set(owner._developer_seeds()))):
        session.state.update(status='deferred', reason='no compatible target-tool public inputs and recorded facts',
                             complete_candidate_bundle_ids=[])
        return owner._finish_session(ctx, number, session, final)
    reference = ctx.get('reference_validation', {}).get(tid, {})
    if reference.get('status', 'verified') not in {'verified', 'missing_inputs', 'non_replayable_output'}:
        session.state.update(status='deferred', reason=reference['status'], complete_candidate_bundle_ids=[])
        return owner._finish_session(ctx, number, session, final)
    workspace = owner.workspace(ctx['task'], 'tool_' + tid)
    agents = ctx.setdefault('tool_agents', {})
    if tid not in agents:
        agents[tid] = owner.agent_type(owner.config, ctx['root'] / 'actors' / ('tool_' + tid),
                                      workspace, 'tool_' + tid, cancelled=owner.cancelled)
    inner = ctx | {'workspace': workspace, 'actor': agents[tid], 'optimization': target['optimization'],
                   'tool_scope': [tid], 'tool_template': 'tool_privileged.md', 'scaffold_id': scaffold['version']}
    inner['tool_context'] = owner.publish(workspace, name + '_tool_context.json', {
        'target': target, 'scaffold_id': scaffold['version'], 'recorded_input_program': scaffold['version'],
        'contract': base['spec'], 'call_contexts': base['contexts'],
        'recorded_contract_diagnostics': recorded_contract_diagnostics(data, base['spec']),
        'caller_context': caller_context(Path(scaffold['files']['policy.py']).read_text(), tid),
        'optimizable_tool_ids': [tid], 'public_interfaces': scaffold['contracts'],
        'human_policy': {'enabled': bool(owner.settings.get('human_policy_enabled', False)),
                         'module': 'inputs/human_policy.py' if owner.settings.get('human_policy_enabled') else None,
                         'rules': 'inputs/human_policy_rules.json' if owner.settings.get('human_policy_enabled') else None}})
    task = ctx['workspace'] / 'inputs/task.md'
    if task.exists():
        owner.publish(workspace, 'task.md', task.read_text(), text=True)
    case_file = publish_cases(owner, workspace, name, data, public_workspace=ctx['workspace'])
    refs = set(evidence_ids(data))
    checks = validate_checks(target['optimization'].get('privileged_checks', []))
    evaluator = PackageEvaluator(ctx['runner'], scaffold, ctx['task']['task_id'], tid)
    reports, report_paths, bundles, retained, rounds, submissions = {}, {}, {}, [], [], []
    errors, boundary = [], None
    # Reconstruct only earlier completed local rounds. Source scans must not
    # expose candidates from a future turn after a crash.
    for inner_number in range(1, owner.settings['inner_rounds_per_direction'] + 1):
        prefix = name + f'_round_{inner_number:03d}'
        checkpoint = final.parent / (tid + f'_round_{inner_number:03d}.json')
        if checkpoint.exists():
            saved = read_json(checkpoint)
            if saved['scaffold_id'] != scaffold['version'] or saved['data_hash'] != fingerprint(data):
                raise ValueError('offline round comparison changed')
            retained, checks = saved['retained'], saved['checks']
            reports.update({v: read_json(path) for v, path in saved['reports'].items()})
            report_paths.update(saved['reports'])
            bundles.update({v: verify_bundle(read_json(ctx['root'] / 'bundles' / v / 'bundle.json'))
                            for v in saved['reports']})
            rounds.append(saved); submissions.extend(saved['submissions']); errors.extend(saved['errors'])
            ctx['ledger'].record(prefix + '_offline', {'tool_id': tid, 'outer': number,
                'inner_round': inner_number, 'status': saved['action'],
                'candidate_versions': saved['new_candidates'], 'retained': retained,
                'unresolved_issues': [saved['handoff']] if saved.get('handoff') else []})
            boundary = saved.get('handoff')
            if saved['action'] != 'continue':
                break
            continue
        parents = {scaffold['version']: scaffold, **{v: bundles[v] for v in retained}}
        generation = prefix + '_generate'
        output = workspace / 'outputs' / generation
        # Never reseed an already consumed model turn on resume.
        if not output.exists():
            for slot in range(1, owner.settings['inner_candidates_per_round'] + 1):
                stage_bundle(scaffold, output / f'c{slot:03d}')
        feedback_path = workspace / 'inputs' / (generation + '_context.json')
        if not feedback_path.exists():
            history = []
            for version, bundle in ctx.get('source_bundles', {}).items():
                if tid not in bundle['registry']['tools']:
                    continue
                history.append({'version': version,
                    'source': owner.publish(workspace, generation + '_history_' + version + '.py',
                        Path(bundle['files'][f'tools/{tid}.py']).read_text(), text=True),
                    'executions': [{k: e.get(k) for k in ('id', 'seed', 'success', 'reward', 'execution_success')}
                        for e in ctx['archive']['executions'] if e['version'] == version],
                    'scope': 'Earned public source and actual full-program results, not per-call correctness.'})
            owner.publish(workspace, feedback_path.name, {
                'target': target, 'tool_context': inner['tool_context'], 'case_data': case_file,
                'allowed_evidence_refs': sorted(refs), 'remaining_rounds_including_this':
                    owner.settings['inner_rounds_per_direction'] - inner_number + 1,
                'parents': {v: {'source': owner.publish(workspace, prefix + '_' + v + '.py',
                    Path(b['files'][f'tools/{tid}.py']).read_text(), text=True),
                    **(report_view(owner, workspace, generation, v, reports[v]) if v in reports else {})}
                    for v, b in parents.items()},
                'previous_rounds': rounds, 'previous_errors': errors, 'history': history,
                'factual_check_schema': {
                    'common': ['kind', 'name', 'output_path'],
                    'position': {'entity': 'captured ID', 'scope': 'distance to entity origin, not grasp truth'},
                    'orientation': {'entity': 'captured ID', 'quaternion_order': 'xyzw'},
                    'axis': {'joint': 'captured joint ID'},
                    'trajectory': {'joint': 'captured joint ID', 'start_input_path': ['public start pose']},
                    'mask': {'entity': 'captured ID', 'camera': 'captured camera ID',
                             'camera_frame_input_path': ['public frame ID']}},
                'factual_checks': checks, 'max_candidates': owner.settings['inner_candidates_per_round']})
        facts = {'output': 'outputs/' + generation, 'mode': 'inner_batch', 'tool_id': tid,
                 'feedback': 'inputs/' + feedback_path.name, 'tool_context': inner['tool_context'],
                 'allowed_write_files': ['batch.json', 'decision.json',
                    *(f'c{i:03d}/tools/{tid}.py' for i in range(1, owner.settings['inner_candidates_per_round'] + 1))],
                 'read_scope': {'trees': ['inputs'], 'paths': [
                    'outputs/' + generation + f'/c{i:03d}/' + file
                    for i in range(1, owner.settings['inner_candidates_per_round'] + 1)
                    for file in ('policy.py', f'tools/{tid}.py', f'contracts/{tid}.json', 'registry.json')]}}
        generation_timeout = None
        try:
            state = owner._model(inner, generation, 'tool_privileged.md', facts, budget, 'actor', tid)
        except ModelStageTimeout as exc:
            generation_timeout = exc
            state = {'status': 'timeout', 'error': str(exc)}
        round_errors, round_submissions, new_versions = [], [], []
        action, selection, boundary = 'continue', None, None
        if generation_timeout:
            round_errors.append({'stage': generation, 'error': str(generation_timeout),
                                 'timeout': True, 'details': generation_timeout.details})
            round_submissions.append({'stage': generation, 'status': 'timeout',
                                      'error': str(generation_timeout)})
        try:
            if generation_timeout:
                raise StopIteration
            if state['status'] != 'complete':
                raise ValueError(state.get('error', 'inner generation interrupted'))
            if (output / 'decision.json').exists():
                if (output / 'batch.json').exists():
                    raise ValueError('submit a batch or a boundary handoff, not both')
                boundary = validate_handoff(read_json(safe_file(output, 'decision.json')),
                    evidence_ids=refs, source=Path(scaffold['files']['policy.py']).read_text(),
                    optimization=target['optimization'])
                if boundary['action'] not in {'boundary_repair', 'policy_repair'}:
                    raise ValueError('new observations require boundary_repair; inner simulation is disabled')
                action = 'return_to_outer'
            else:
                batch = validate_batch(read_json(safe_file(output, 'batch.json')),
                    owner.settings['inner_candidates_per_round'], parents, refs, validate_entries=False)
                if not batch['candidates']:
                    raise ValueError('a generation batch needs candidates or a boundary handoff')
                checks = validate_checks(batch.get('factual_checks', checks))
                for proposal in batch['candidates']:
                    try:
                        validate_batch({'candidates': [proposal]},
                            owner.settings['inner_candidates_per_round'], parents, refs)
                    except (ValueError, TypeError, KeyError) as exc:
                        round_submissions.append({'stage': prefix + f'_candidate_{proposal["slot"]:03d}',
                            'status': 'invalid', 'error': str(exc)})
                        continue
                    slot = proposal['slot']; parent = parents[proposal['parent_version']]
                    source = output / f'c{slot:03d}'
                    write_json(source / 'proposal.json', {k: proposal[k] for k in ('hypothesis', 'evidence_refs')})
                    candidate_stage = prefix + f'_candidate_{slot:03d}'
                    child_ctx = inner | {'provided_delivery': {'source': str(source),
                        'batch_sha256': fingerprint(batch), 'parent_version': parent['version']}}
                    try:
                        result = owner._submit(child_ctx, candidate_stage, budget, 'actor', parent=parent,
                            tool_id=tid, feedback='inputs/' + feedback_path.name)
                    except ModelStageTimeout as exc:
                        generation_timeout = exc
                        round_errors.append({'stage': candidate_stage, 'error': str(exc),
                                             'timeout': True, 'details': exc.details})
                        round_submissions.append({'stage': candidate_stage, 'status': 'timeout',
                                                  'error': str(exc)})
                        break
                    round_submissions.append({k: result[k] for k in ('stage', 'status', 'error', 'proposal') if k in result})
                    if not result.get('bundle'):
                        continue
                    bundle = result['bundle']
                    verify_tool_diff(source, scaffold, [tid])
                    signature = semantic_digest(bundle['files'][f'tools/{tid}.py'])
                    if signature == semantic_digest(base['source']) or any(
                            signature == semantic_digest(b['files'][f'tools/{tid}.py']) for b in bundles.values()):
                        round_errors.append({'stage': candidate_stage, 'error': 'duplicate or unchanged algorithm'})
                        continue
                    bundles[bundle['version']] = bundle; new_versions.append(bundle['version'])
        except ModelStageTimeout as exc:
            generation_timeout = exc
            round_errors.append({'stage': exc.stage, 'error': str(exc), 'timeout': True,
                                 'details': exc.details})
            round_submissions.append({'stage': exc.stage, 'status': 'timeout',
                                      'error': str(exc)})
        except StopIteration:
            pass
        except (OSError, ValueError, TypeError, KeyError, SyntaxError) as exc:
            round_errors.append({'stage': generation, 'error': f'{type(exc).__name__}: {exc}'})
        if not round_submissions:
            round_submissions.append({'stage': generation, 'status': 'handoff' if boundary else 'invalid'})
        pool = list(dict.fromkeys(retained + new_versions))
        # A changed diagnostic binding starts a new common epoch, and every
        # currently compared candidate is recomputed under that same binding.
        epoch = fingerprint(checks)[:16]
        for version in pool:
            path = ctx['root'] / 'offline' / name / epoch / (version + '.json')
            reports[version] = evaluator.evaluate(bundles[version], data, checks, path)
            report_paths[version] = str(path)
        selection_timeout = None
        if not boundary and not generation_timeout:
            selection_stage = prefix + '_select'
            feedback = workspace / 'inputs' / (selection_stage + '_context.json')
            if not feedback.exists():
                owner.publish(workspace, feedback.name, {
                    'target': target, 'case_data': case_file, 'tool_context': inner['tool_context'],
                    'allowed_evidence_refs': sorted(refs), 'previous_retained': retained,
                    'candidates': {v: {'eligible': eligible(reports[v]),
                        **report_view(owner, workspace, selection_stage, v, reports[v]),
                        'source': owner.publish(workspace, selection_stage + '_' + v + '.py',
                            Path(bundles[v]['files'][f'tools/{tid}.py']).read_text(), text=True)} for v in pool},
                    'errors': round_errors, 'submissions': round_submissions,
                    'maximum_retained': owner.settings['inner_retained_candidates'],
                    'rounds_remaining': owner.settings['inner_rounds_per_direction'] - inner_number})
            selection_facts = {'mode': 'inner_selection', 'output': 'outputs/' + selection_stage,
                'feedback': 'inputs/' + feedback.name, 'tool_id': tid,
                'allowed_write_files': ['selection.json', 'analysis.py', 'analysis.json'],
                'read_scope': {'trees': ['inputs'], 'paths': []}}
            try:
                decision = owner._model(inner, selection_stage, 'inner_selection.md', selection_facts,
                                        budget, 'inner_selection', tid)
            except ModelStageTimeout as exc:
                selection_timeout = exc
                round_errors.append({'stage': selection_stage, 'error': str(exc),
                                     'timeout': True, 'details': exc.details})
                round_submissions.append({'stage': selection_stage, 'status': 'timeout',
                                          'error': str(exc)})
                decision = {'status': 'timeout'}
            try:
                if selection_timeout:
                    raise StopIteration
                if decision['status'] != 'complete':
                    raise ValueError(decision.get('error', 'inner selection interrupted'))
                selection = read_json(safe_file(workspace / selection_facts['output'], 'selection.json'))
                chosen = validate_selection(selection, pool, reports,
                                            owner.settings['inner_retained_candidates'], refs)
                if selection['action'] == 'return_to_outer':
                    boundary = validate_handoff(selection['handoff'], evidence_ids=refs,
                        source=Path(scaffold['files']['policy.py']).read_text(), optimization=target['optimization'])
                    if boundary['action'] not in {'boundary_repair', 'policy_repair'}:
                        raise ValueError('return_to_outer requires boundary_repair')
                retained, action = chosen, selection['action']
            except StopIteration:
                action = 'continue'
            except (OSError, ValueError, TypeError, KeyError) as exc:
                round_errors.append({'stage': selection_stage, 'error': f'{type(exc).__name__}: {exc}'})
                # Do not invent an Agent selection or a new improvement hypothesis.
                action = 'invalid_selection'
        if inner_number == owner.settings['inner_rounds_per_direction'] and action == 'continue':
            action = 'round_limit'
        if generation_timeout or selection_timeout:
            if inner_number == owner.settings['inner_rounds_per_direction']:
                action = 'inner_incomplete'
            else:
                action = 'continue'
        saved = {'round': inner_number, 'scaffold_id': scaffold['version'], 'data_hash': fingerprint(data),
                 'checks': checks, 'new_candidates': new_versions, 'pool': pool, 'retained': retained,
                 'selection': selection, 'action': action, 'handoff': boundary,
                 'submissions': round_submissions, 'errors': round_errors,
                 'reports': {v: str(ctx['root'] / 'offline' / name / epoch / (v + '.json')) for v in pool}}
        write_json(checkpoint, saved)
        ctx['ledger'].record(prefix + '_offline', {'tool_id': tid, 'outer': number,
            'inner_round': inner_number, 'status': action, 'candidate_versions': new_versions,
            'retained': retained, 'unresolved_issues': [boundary] if boundary else []})
        rounds.append(saved); submissions.extend(round_submissions); errors.extend(round_errors)
        if action != 'continue':
            break
    valid = sum(eligible(r) for r in reports.values())
    session.state.update(protocol='privileged', status='boundary_failed' if boundary else 'exploration' if retained else 'inner_incomplete' if any(
            any(e.get('timeout') for e in r.get('errors', [])) for r in rounds) else 'no_candidates',
        submissions=submissions, rounds=rounds, errors=errors, unresolved_issues=[boundary] if boundary else [],
        candidate_versions=list(bundles), complete_candidate_bundle_ids=retained,
        complete_candidate_bundle_id=retained[0] if retained else None,
        selected=retained[0] if retained else None, selected_candidates=retained,
        selection_status='agent_selected' if retained else 'no_eligible_candidate',
        evaluation_status='local_diagnostics_only', evaluation_completed=bool(reports),
        delivery_status='candidate_ready' if retained else 'no_eligible_candidate',
        boundary_status='needs_outer_repair' if boundary else 'unchanged',
        closure_status=('boundary_failed' if boundary else 'completed'
            if reports and rounds[-1].get('selection') and rounds[-1]['action'] not in
                {'invalid_selection', 'no_candidates'} else 'inner_incomplete'),
        replay_completed=bool(reports), evaluation_valid_candidate_count=valid, valid_replay_candidate_count=valid,
        offline_replay_reports=report_paths,
        selected_report=reports.get(retained[0]) if retained else None,
        development_complete=False, development_completion=None,
        risks=['not_yet_physically_validated'], verified_scope='Offline public-input tools and recorded facts only')
    return owner._finish_session(ctx, number, session, final)
