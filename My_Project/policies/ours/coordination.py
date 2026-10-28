"""Outer-agent integration after a frozen inner comparison, with fresh evidence."""
import ast
from pathlib import Path

from .artifacts import (editable_files, read_json, safe_file,
                        verify_bundle, write_json)
from .contract_checks import check
from .evidence import scoped_archive
from .registry import fingerprint, tool_view, validate_registry, verify_lineage
from .replay_compare import equivalent
from .runtime import decode
from .preparation_check import check_runtime_binding


def check_call_bindings(source, registry):
    """Reject statically visible dispatcher mismatches; dynamic paths stay unknown."""
    dynamic = []
    errors = []
    for name in editable_files(registry):
        if not name.endswith('.py'):
            continue
        tree = ast.parse(safe_file(source, name).read_text())
        check_runtime_binding(tree, name)
        functions, modules = set(), set()
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module == 'runtime':
                functions.update(a.asname or a.name for a in node.names if a.name == 'call_tool')
            elif isinstance(node, ast.Import):
                modules.update(a.asname or a.name for a in node.names if a.name == 'runtime')
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            dispatch = (isinstance(func, ast.Name) and func.id in functions or
                isinstance(func, ast.Attribute) and func.attr == 'call_tool' and
                isinstance(func.value, ast.Name) and func.value.id in modules)
            if not dispatch:
                continue
            tool = node.args[0] if node.args else next((k.value for k in node.keywords if k.arg == 'tool_id'), None)
            site = next((k.value for k in node.keywords if k.arg == 'call_site_id'), None)
            literal_tool = tool.value if isinstance(tool, ast.Constant) and isinstance(tool.value, str) else None
            literal_site = site.value if isinstance(site, ast.Constant) and isinstance(site.value, str) else None
            if literal_tool is not None and (literal_tool not in registry['tools'] or
                    literal_site is not None and literal_site not in registry['tools'][literal_tool]['call_sites']):
                errors.append(f'{name}:{node.lineno} tool={literal_tool!r}, call_site_id={literal_site!r}; '
                    f'allowed call sites={registry["tools"].get(literal_tool, {}).get("call_sites", [])!r}')
            if literal_tool is None or literal_site is None:
                dynamic.append({'file': name, 'line': node.lineno, 'status': 'unknown_dynamic_binding'})
    if errors:
        raise ValueError('program has unregistered tool/call-site bindings: ' + '; '.join(errors))
    return dynamic


def inner_decision(plan, *, required):
    # ``tool_candidates`` also contains pure extractions that are only being
    # wired into the outer program.  Those candidates are not inner-loop
    # optimization targets until they are placed in ``tool_targets`` during
    # preparation.  Treating every extraction as selected made a valid
    # ``outer_only`` repair fail before preparation could complete.
    optimization_target = bool(plan.get('tool_targets')) or any(
        c.get('disposition') == 'select' for c in plan.get('tool_candidates', []))
    extraction_target = any(
        c.get('disposition') == 'extract' for c in plan.get('tool_candidates', []))
    decision = plan.get('inner_decision')
    if decision is None:
        action = 'optimize_tools' if optimization_target or extraction_target else 'outer_only'
        decision = {'action': action,
                    'reason': 'Selected tool computations.' if action == 'optimize_tools'
                    else 'No tool computation selected.'}
    if (not isinstance(decision, dict) or decision.get('action') not in {'optimize_tools', 'outer_only'}
            or not isinstance(decision.get('reason'), str) or not decision['reason'].strip()):
        raise ValueError('inner_decision requires optimize_tools|outer_only and a reason')
    # An explicit ``outer_only`` decision is allowed for a non-required
    # round even when scaffold preparation materializes extraction candidates
    # as ``tool_targets``.  Those targets are being wired into the outer
    # program; treating their presence as an inner optimization request
    # recreates the validation failure this distinction is meant to prevent.
    # A required inner round is still rejected below, so this cannot skip a
    # mandatory optimization attempt.
    if (decision['action'] == 'outer_only' and optimization_target
            and plan.get('inner_decision') is None
            or decision['action'] == 'optimize_tools'
            and not (optimization_target or extraction_target)):
        raise ValueError('inner_decision contradicts selected tool computations')
    if required and decision['action'] != 'optimize_tools':
        raise ValueError('the first required inner attempt cannot be skipped')
    return decision


def validate_integration(source, parent, review, issues, *, prepared_parent=None, prepared_issue_ids=()):
    if not isinstance(review, dict):
        raise ValueError('integration.json requires a review object')
    for key in ('summary', 'runtime_and_stopping', 'observations_and_state',
                'control_flow_and_recovery', 'tool_wiring'):
        if not isinstance(review.get(key), str) or not review[key].strip():
            raise ValueError('integration review requires ' + key)
    registry = validate_registry(source)
    verify_lineage(parent['registry'], registry)
    if set(registry['tools']) != set(parent['registry']['tools']):
        raise ValueError('integration retains registered identities; discover new tools in outer preparation')
    dynamic_bindings = check_call_bindings(source, registry)
    from robolab.benchmark.aspire_execution import digest
    changed = [name for name in editable_files(registry)
               if digest(safe_file(source, name)) != parent['hashes'][name]]
    affected = {tid for tid in registry['tools'] if
        any(f'{folder}/{tid}.{ext}' in changed for folder, ext in [('tools', 'py'), ('contracts', 'json')])
        or registry['tools'][tid] != parent['registry']['tools'][tid]}
    reasons = review.get('tool_changes', {})
    if (not isinstance(reasons, dict) or set(reasons) != affected
            or any(not isinstance(reason, str) or not reason.strip() for reason in reasons.values())):
        declared = set(reasons) if isinstance(reasons, dict) else set()
        raise ValueError('integration must explain every changed tool/interface; undeclared overwrites are rejected: '
                         f'integration.tool_changes missing={sorted(affected - declared)}, '
                         f'extra={sorted(declared - affected)}; '
                         f'expected tool IDs={sorted(affected)} relative to prepared scaffold {parent["version"]}. '
                         'Selecting an inner candidate that differs from this scaffold also counts as a change; '
                         'tool_variants records provenance but does not replace tool_changes explanations. '
                         'Each expected ID needs a nonempty explanation.')
    addressed, unresolved = review.get('addressed_issue_ids'), review.get('unresolved_issue_ids')
    ids = {i['issue_id'] for i in issues}
    if (not isinstance(addressed, list) or not isinstance(unresolved, list)
            or any(not isinstance(i, str) for i in addressed + unresolved)
            or len(addressed) != len(set(addressed)) or len(unresolved) != len(set(unresolved))
            or set(addressed) & set(unresolved) or set(addressed + unresolved) != ids):
        raise ValueError('integration must account for each supplied issue exactly once')
    if addressed and not changed:
        # An earlier outer preparation can already have repaired an old issue.
        # A new inner handoff cannot claim that same causal ordering.
        prepared_change = prepared_parent and any(digest(safe_file(source, name)) !=
            prepared_parent['hashes'].get(name) for name in editable_files(registry))
        if not prepared_change or not set(addressed) <= set(prepared_issue_ids):
            raise ValueError('unchanged integration cannot claim boundary issues were repaired')
    return review | {'changed_files': changed, 'affected_tools': sorted(affected),
                     'unverified_dynamic_bindings': dynamic_bindings,
                     'scope': 'Outer review claims; native execution and replay remain separate measurements.'}


def integration_delivery_problems(workspace, spec):
    """Check public draft files with final validators, without running code."""
    from .multicandidate import validate_program_batch
    from .artifacts import read_json
    root = (Path(workspace) / spec['directory']).resolve()
    if not root.is_relative_to((Path(workspace) / 'outputs').resolve()):
        raise ValueError('integration directory must remain in workspace outputs')
    batch = read_json(safe_file(root, 'batch.json'))
    validate_program_batch(batch, spec['available_slots'], spec['choices'])
    problems = []
    for row in batch['candidates']:
        relative = f'c{row["slot"]:03d}'
        try:
            source = root / relative
            if source.is_symlink() or not source.resolve().is_relative_to(root):
                raise ValueError('integration candidate must remain in its submission directory')
            validate_integration(source, spec['parent'], row['integration'], spec['issues'],
                prepared_parent=spec.get('prepared_parent'),
                prepared_issue_ids=spec.get('prepared_issue_ids', []))
        except (OSError, ValueError, SyntaxError, KeyError, TypeError) as exc:
            problems.append({'path': spec['directory'] + '/' + relative,
                             'error': f'{type(exc).__name__}: {exc}'})
    return problems


def verify_integrated_calls(owner, ctx, bundle):
    """Use only calls captured under this program's own version and contexts."""
    reports, errors = {}, []
    quota = max(1, owner.settings['max_cases'] // max(1, len(bundle['registry']['tools'])))
    for tid in bundle['registry']['tools']:
        view = tool_view(bundle, ctx['task']['task_id'], tid)
        data = scoped_archive(ctx['archive'], view, version=bundle['version'], latest=True, limit=quota)
        rows = []
        for case in data['cases']:
            if case['seed'] not in owner._developer_seeds():
                raise ValueError('non-development case in outer integration verification')
            row = {'case_id': case['id'], 'execution_id': case['execution_id'], 'status': 'unknown'}
            violations = []
            if case.get('tool_error'):
                violations = ['captured tool call failed: ' + str(case['tool_error'])]
            elif case.get('output_replayable'):
                violations = check(decode(case['output']), view['spec'].get('output_schema', {}))
            if not violations and case.get('input_replayable') and case.get('output_replayable'):
                result = ctx['runner'].tool(view['source'], case)
                if result['status'] == 'timeout':
                    raise RuntimeError('integration replay incomplete: ' + tid)
                violations = check(decode(result['output']), view['spec'].get('output_schema', {})) if result['status'] == 'ok' else [result.get('error', result['status'])]
                if not violations and not equivalent(result['output'], case['output'], view['spec']):
                    violations.append('captured output was not reproduced in its own new context')
                if not violations:
                    row['status'] = 'verified'
            if violations:
                row.update(status='invalid', errors=violations)
                errors.extend(tid + ': ' + e for e in violations)
            rows.append(row)
        reports[tid] = {'contexts': view['contexts'], 'rows': rows,
                        'coverage': 'captured' if rows else 'unknown_no_matching_calls'}
    return {'version': bundle['version'], 'tools': reports, 'hard_errors': errors,
            'scope': 'Own-context replay and contracts only. Missing calls remain unknown; task success is native.'}


def integrate_round(owner, ctx, number, parent, baseline, sessions, pending, budget):
    from .campaign import GenerationExhausted, bundle_view
    final = ctx['root'] / 'integration' / f'{number:03d}.json'
    if final.exists():
        saved = read_json(final)
        if saved['parent'] != parent['version']:
            raise ValueError('outer integration parent changed')
        bundle = verify_bundle(read_json(ctx['root'] / 'bundles' / saved['delivered'] / 'bundle.json'))
        ctx['archive'] = read_json(ctx['root'] / saved['archive_file'])
        return bundle, saved
    issues = [i | {'issue_id': fingerprint(i)} for i in pending]
    failures = []
    for slot in range(owner.settings['outer_integration_submissions']):
        stage = f'outer_{number:03d}_integration_{slot + 1:03d}'
        context = ctx['workspace'] / 'inputs' / (stage + '_context.json')
        if not context.exists():
            # Freeze the causal input prefix. Later native comparisons must not
            # change an already consumed model stage when resuming.
            owner.publish(ctx['workspace'], context.name, {
                'parent': bundle_view(parent), 'issues': issues, 'previous_failures': failures,
                'issues_reviewed_in_preparation': ctx.get('integration_prepared_issue_ids', []),
                'inner_sessions': {tid: {'status': s['status'],
                    'delivered': s.get('complete_candidate_bundle_id'),
                    'closure_status': s.get('closure_status')} for tid, s in sessions.items()},
                **owner._outer_evidence(ctx, parent, stage),
                'remaining_integration_submissions_including_this': owner.settings['outer_integration_submissions'] - slot,
                'scope': 'Public development evidence only; inner teacher snapshots and private diagnostics excluded.'})
        tool_ctx = ctx | {'outer_integration': True, 'integration_round_baseline': baseline}
        submission = owner._submit(tool_ctx, stage, budget, 'integration', parent=parent,
                                   feedback='inputs/' + context.name)
        if not submission.get('bundle'):
            failures.append({'stage': stage, 'error': submission.get('error')})
            continue
        bundle = submission['bundle']
        live = stage + '_live'
        budget.reserve(live, 'integration_simulation')
        result = owner._execute_archive(ctx, {baseline['version']: baseline, bundle['version']: bundle}, live)
        candidate = next(row for row in result['candidates'] if row['candidate'] == bundle['version'])
        if not candidate['complete']:
            raise RuntimeError('outer integration native cohort incomplete; no delivery or automatic rollback')
        verification = verify_integrated_calls(owner, ctx, bundle)
        write_json(ctx['root'] / 'integration' / (stage + '_verification.json'), verification)
        if verification['hard_errors']:
            failures.append({'stage': stage, 'error': 'new-context integration verification failed',
                             'hard_errors': verification['hard_errors']})
            continue
        review = submission['integration_review']
        archive_file = f'integration/{number:03d}_archive.json'
        write_json(ctx['root'] / archive_file, ctx['archive'])
        saved = {'round': number, 'parent': parent['version'], 'delivered': bundle['version'],
                 'review': review, 'live_stage': live, 'verification': verification,
                 'archive_file': archive_file, 'failures': failures,
                 'native_results': result, 'status': 'completed',
                 'scope': 'Final outer-agent program, tested after integration; not automatic tool assembly.'}
        write_json(final, saved)
        return bundle, saved
    write_json(ctx['root'] / 'integration' / f'{number:03d}_failure.json', {'failures': failures})
    raise GenerationExhausted('bounded outer integration failed; no reviewed program was delivered')
