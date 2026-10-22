"""Outer-agent program batches, separately executed on the full seed cohort."""
from pathlib import Path

from .artifacts import (editable_files, read_json, safe_file,
                        stage_bundle, verify_bundle, write_json, semantic_digest)
from .coordination import verify_integrated_calls
from .registry import fingerprint


def variants(owner, ctx, scaffold, sessions, stage):
    """Publish public candidate code and provenance, never privileged snapshots."""
    result = {}
    for tid, session in sessions.items():
        choices = []
        for version in session.get('complete_candidate_bundle_ids', []):
            bundle = verify_bundle(read_json(ctx['root'] / 'bundles' / version / 'bundle.json'))
            recommendation = next((item for round_ in reversed(session.get('rounds', []))
                for item in (round_.get('selection') or {}).get('selected', [])
                if item['version'] == version), {})
            choices.append({'version': version, 'tool_id': tid,
                'source': owner.publish(ctx['workspace'], stage + '_' + version + '.py',
                    Path(bundle['files'][f'tools/{tid}.py']).read_text(), text=True),
                'evaluation_status': session.get('evaluation_status'),
                'selection_reason': recommendation.get('reason'),
                'limitations': recommendation.get('limitations'),
                'evidence_refs': recommendation.get('evidence_refs', []),
                'scope': 'Agent-retained offline tool candidate; complete-policy behavior has not been executed.'})
        result[tid] = {'candidates': choices, 'boundary_status': session.get('boundary_status'),
                       'unresolved_issues': session.get('unresolved_issues', [])}
    return result


def program_signature(bundle):
    return fingerprint({name: semantic_digest(path) if name.endswith('.py') else read_json(path)
        for name, path in bundle['files'].items() if name in editable_files(bundle['registry'])})


def verify_cohort(result, versions, seeds):
    rows = result.get('candidates', [])
    if len(rows) != len(versions) or {r['candidate'] for r in rows} != set(versions):
        raise ValueError('complete-program cohort is missing or duplicating candidates')
    for row in rows:
        observed = [t['instance_id'] for t in row['trials']]
        if not row['complete'] or len(observed) != len(seeds) or set(observed) != set(seeds):
            raise ValueError('every complete program requires the exact full seed cohort')


def validate_program_batch(value, slots, choices, *, validate_entries=True):
    if not isinstance(value, dict) or not isinstance(value.get('candidates'), list) or not value['candidates']:
        raise ValueError('batch.json requires nonempty complete-program candidates')
    seen = []
    for row in value['candidates']:
        if not isinstance(row, dict) or type(row.get('slot')) is not int or row['slot'] not in slots:
            raise ValueError('program candidate slot must be an available supplied slot')
        seen.append(row['slot'])
        if not validate_entries:
            continue
        mapping = row.get('tool_variants')
        if not isinstance(mapping, dict) or any(t not in choices or v not in choices[t] for t, v in mapping.items()):
            raise ValueError('tool_variants must reference delivered candidates of the stated direction')
        if not isinstance(row.get('reason'), str) or not row['reason'].strip():
            raise ValueError('program candidate needs a concrete strategy reason')
        if not isinstance(row.get('integration'), dict):
            raise ValueError('program candidate requires a complete integration review')
    if len(seen) != len(set(seen)):
        raise ValueError('duplicate program slots')
    return value


def generate_and_execute(owner, ctx, number, scaffold, baseline, sessions, pending, budget):
    """Generate at most nine exact programs before any candidate outcome is seen."""
    from .campaign import GenerationExhausted, bundle_view
    final = ctx['root'] / 'integration' / f'{number:03d}_candidates.json'
    if final.exists():
        saved = read_json(final)
        if saved['parent'] != scaffold['version'] or saved['baseline'] != baseline['version']:
            raise ValueError('outer batch parents changed')
        verify_cohort(saved['native_results'], [baseline['version'], *saved['candidates']], owner.seeds['development'])
        ctx['archive'] = read_json(ctx['root'] / saved['archive_file'])
        return {v: verify_bundle(read_json(ctx['root'] / 'bundles' / v / 'bundle.json'))
                for v in saved['candidates']}, saved
    issues = [i | {'issue_id': fingerprint(i)} for i in pending]
    choices = {tid: set(s.get('complete_candidate_bundle_ids', [])) for tid, s in sessions.items()}
    bundles, reviews, provenance, failures, occupied = {}, {}, {}, [], set()
    for attempt in range(1, owner.settings['outer_integration_submissions'] + 1):
        stage = f'outer_{number:03d}_integration_batch_{attempt:03d}'
        available = sorted(set(range(1, owner.settings['outer_candidate_count'] + 1)) - occupied)
        if not available:
            break
        output = ctx['workspace'] / 'outputs' / stage
        if not output.exists():
            for slot in available:
                stage_bundle(scaffold, output / f'c{slot:03d}')
        feedback = ctx['workspace'] / 'inputs' / (stage + '_context.json')
        if not feedback.exists():
            owner.publish(ctx['workspace'], feedback.name, {
                'parent': bundle_view(scaffold), 'issues': issues,
                'preparation_baseline': bundle_view(baseline),
                'available_slots': available, 'previous_failures': failures,
                'existing_candidates': list(bundles),
                'inner_directions': variants(owner, ctx, scaffold, sessions, stage),
                'issues_reviewed_in_preparation': ctx.get('integration_prepared_issue_ids', []),
                **owner._outer_evidence(ctx, scaffold, stage),
                'scope': 'Public task evidence and tool source only; no private scene snapshots.'})
        facts = {'output': 'outputs/' + stage, 'mode': 'outer_batch',
            'feedback': 'inputs/' + feedback.name,
            'allowed_write_files': ['batch.json',
                *(f'c{slot:03d}/{file}' for slot in available for file in editable_files(scaffold['registry']))],
            'read_scope': {'trees': ['inputs', 'evidence'], 'paths': [
                'outputs/' + stage + f'/c{slot:03d}/{file}'
                for slot in available for file in editable_files(scaffold['registry'])]}}
        state = owner._model(ctx, stage, 'outer_integrate.md', facts, budget, 'integration')
        try:
            if state['status'] != 'complete':
                raise ValueError(state.get('error', 'outer batch interrupted'))
            batch = validate_program_batch(read_json(safe_file(output, 'batch.json')), available, choices,
                                           validate_entries=False)
        except (OSError, ValueError, TypeError, KeyError) as exc:
            failures.append({'stage': stage, 'error': f'{type(exc).__name__}: {exc}'})
            continue
        for row in batch['candidates']:
            slot = row['slot']; source = output / f'c{slot:03d}'
            child_stage = f'outer_{number:03d}_integration_{attempt:03d}_candidate_{slot:03d}'
            try:
                validate_program_batch({'candidates': [row]}, available, choices)
            except (ValueError, TypeError, KeyError) as exc:
                failures.append({'stage': child_stage, 'error': str(exc)})
                continue
            write_json(source / 'integration.json', row['integration'])
            child_ctx = ctx | {'outer_integration': True, 'integration_round_baseline': baseline,
                'provided_delivery': {'source': str(source), 'batch_sha256': fingerprint(batch),
                                      'tool_variants': row['tool_variants']}}
            submission = owner._submit(child_ctx, child_stage, budget, 'integration', parent=scaffold,
                                       feedback='inputs/' + feedback.name)
            if not submission.get('bundle'):
                failures.append({'stage': child_stage, 'error': submission.get('error')})
                continue
            bundle = submission['bundle']
            if any(program_signature(bundle) == program_signature(b) for b in bundles.values()):
                failures.append({'stage': child_stage, 'error': 'duplicate complete program'})
                continue
            occupied.add(slot)
            bundles[bundle['version']] = bundle
            reviews[bundle['version']] = submission['integration_review']
            provenance[bundle['version']] = {'tool_variants': row['tool_variants'], 'reason': row['reason']}
        if bundles:
            # A valid Agent batch may intentionally contain fewer than nine.
            # The second attempt repairs invalid deliveries, not extra search.
            if not any(f['stage'].startswith(f'outer_{number:03d}_integration_{attempt:03d}_candidate_')
                       for f in failures):
                break
    if not bundles:
        write_json(ctx['root'] / 'integration' / f'{number:03d}_failure.json', {'failures': failures})
        raise GenerationExhausted('outer program batch produced no executable candidates')
    budget.reserve(f'outer_{number:03d}_candidate_cohort', 'integration_simulation')
    result = owner._execute_archive(ctx, {baseline['version']: baseline, **bundles},
                                    f'outer_{number:03d}_candidates_live')
    verify_cohort(result, [baseline['version'], *bundles], owner.seeds['development'])
    verification = {v: verify_integrated_calls(owner, ctx, bundle) for v, bundle in bundles.items()}
    archive_file = f'integration/{number:03d}_candidates_archive.json'
    write_json(ctx['root'] / archive_file, ctx['archive'])
    saved = {'parent': scaffold['version'], 'baseline': baseline['version'], 'candidates': list(bundles),
             'reviews': reviews, 'provenance': provenance, 'failures': failures,
             'verification': verification, 'native_results': result, 'archive_file': archive_file,
             'status': 'executed', 'scope': 'Each exact program tested on the same full development cohort.'}
    write_json(final, saved)
    return bundles, saved


def choose_program(owner, ctx, number, candidates, execution, budget):
    """A bounded public-feedback selection; no new code or robot actions."""
    from .campaign import GenerationExhausted, public_result
    record = ctx['root'] / 'integration' / f'{number:03d}_selection.json'
    if record.exists():
        value = read_json(record)
        if value['candidates'] != list(candidates):
            raise ValueError('outer selection candidates changed')
        if value['selected'] not in candidates or execution['verification'][value['selected']]['hard_errors']:
            raise ValueError('cached outer selection is not an eligible executed program')
        return value
    stage = f'outer_{number:03d}_select_program'
    feedback = ctx['workspace'] / 'inputs' / (stage + '_context.json')
    if not feedback.exists():
        owner.publish(ctx['workspace'], feedback.name, {
            'programs': {v: {'sources': {name: owner.publish(ctx['workspace'],
                stage + '/' + v + '/' + name, Path(bundle['files'][name]).read_text(), text=True)
                for name in editable_files(bundle['registry'])},
                'review': execution['reviews'][v], 'provenance': execution['provenance'][v],
                'eligible': not execution['verification'][v]['hard_errors'],
                'public_evidence': owner._outer_evidence(ctx, bundle, stage + '_' + v)}
                for v, bundle in candidates.items()},
            'results': public_result(execution['native_results'])})
    failures = []
    for attempt in range(1, owner.settings['outer_integration_submissions'] + 1):
        turn = stage + f'_{attempt:03d}'
        error_feedback = owner.publish(ctx['workspace'], turn + '_errors.json', failures)
        facts = {'mode': 'outer_selection', 'output': 'outputs/' + turn,
            'feedback': 'inputs/' + feedback.name, 'previous_errors': error_feedback,
            'allowed_write_files': ['selection.json']}
        model = owner._model(ctx, turn, 'outer_selection.md', facts, budget, 'outer_selection')
        try:
            if model['status'] != 'complete':
                raise ValueError(model.get('error', 'selection interrupted'))
            decision = read_json(safe_file(ctx['workspace'] / facts['output'], 'selection.json'))
            version = decision.get('version')
            if version not in candidates or execution['verification'][version]['hard_errors']:
                raise ValueError('select an executed eligible complete program from the supplied candidates')
            if not isinstance(decision.get('reason'), str) or not decision['reason'].strip():
                raise ValueError('selection requires an execution-grounded reason')
            value = {'candidates': list(candidates), 'selected': version, 'reason': decision['reason'],
                     'failures': failures, 'status': 'completed'}
            write_json(record, value)
            return value
        except (OSError, ValueError, TypeError, KeyError) as exc:
            failures.append({'stage': turn, 'error': f'{type(exc).__name__}: {exc}'})
    raise GenerationExhausted('no valid outer program selection; results preserved without automatic fallback')
