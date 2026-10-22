"""Persistent executable critics, independent checks and grouped calibration."""
from collections import defaultdict
from pathlib import Path
import ast
import copy
import time
import shutil

from robolab.benchmark.aspire_execution import digest, write_json
from .artifacts import read_json, safe_file
from .registry import fingerprint
from .evidence import scoped_archive, archive_view
from .patterns import PatternLibrary
from .critic_checks import validate_spec, inspect_critic
from .critic_coverage import validate_target_bindings, target_coverage, diagnostic_quality

UNKNOWN_CRITIC = '''def assess(inputs, output, context):
    return {"status": "unknown", "probability_success": None, "metrics": {},
            "reason": "No supported evaluator for this context"}
'''
UNKNOWN_SPEC = {'purpose': 'Explicit abstention without supported evaluation', 'metrics': {},
                'checks': [], 'probability_model': {'kind': 'none', 'features': []},
                'unknown_when': ['unsupported context or insufficient independent evidence']}


from .evidence import split_archive  # historical public import remains supported


def measure(critic, data, runner, evaluation_spec=None):
    cases = {c['id']: c for c in data['cases']}
    grouped, predictions, assessments = defaultdict(list), [], []
    for execution in data['executions']:
        calls = [cases[i] for i in execution['case_ids'] if i in cases]
        values = []
        for case in calls:
            value = (runner.assess(critic, case, case['output'], evaluation_spec=evaluation_spec)
                     if case.get('input_replayable') and case.get('output_replayable')
                     else {'status': 'unknown', 'probability_success': None})
            assessments.append({'case_id': case['id'], 'assessment': value}); values.append(value)
        full = execution.get('capture_complete', False) and bool(calls) and len(calls) == execution.get('target_total', len(execution['case_ids']))
        context = {'tool_id': calls[0]['tool_id'], 'spec': calls[0]['spec'],
                   'contexts': execution['tool_contexts'][calls[0]['tool_id']]} if calls else {}
        p = runner.aggregate(critic, values, context) if full else None
        grouped[execution['group']].append(((p - execution['success']) ** 2 if p is not None else 1., p is not None))
        predictions.append({'execution': execution['id'], 'probability': p, 'success': execution['success']})
    average = lambda vals: sum(vals) / len(vals) if vals else None
    loss = average([average([v[0] for v in rows]) for rows in grouped.values()])
    coverage = average([average([float(v[1]) for v in rows]) for rows in grouped.values()]) or 0.
    known = [p['probability'] for p in predictions if p['probability'] is not None]
    return {'group_count': len(grouped), 'loss_with_abstention': loss, 'coverage': coverage,
            'discriminative': bool(known and max(known) - min(known) > 1e-9),
            'predictions': predictions, 'assessments': assessments,
            'assessment_errors': sum('error' in a['assessment'] for a in assessments)}


def compare(current, challenger, train, calibration, runner, settings, current_spec=None, challenger_spec=None):
    before = measure(current, calibration, runner, current_spec)
    after = measure(challenger, calibration, runner, challenger_spec)
    groups, losses = defaultdict(list), defaultdict(list)
    for e in train['executions']:
        groups[e['group']].append(float(e['success']))
    prior = sum(sum(v) / len(v) for v in groups.values()) / len(groups) if groups else None
    if prior is not None:
        for e in calibration['executions']:
            losses[e['group']].append((prior - e['success']) ** 2)
    constant = sum(sum(v) / len(v) for v in losses.values()) / len(losses) if losses else None
    enough = (len(groups) >= settings['critic_min_groups'] and after['group_count'] >= settings['critic_min_groups']
              and len({e['success'] for e in train['executions']}) == 2
              and len({e['success'] for e in calibration['executions']}) == 2)
    supported = bool(enough and before['discriminative'] and before['coverage'] >= settings['critic_min_coverage'] and before['loss_with_abstention'] < constant)
    promote = bool(enough and after['discriminative'] and after['coverage'] >= max(settings['critic_min_coverage'], before['coverage'])
                   and after['loss_with_abstention'] + settings['critic_update_margin'] < min(before['loss_with_abstention'], constant))
    def unsupported_reasons(measured):
        reasons = []
        if len(groups) < settings['critic_min_groups']:
            reasons.append('insufficient independent training groups')
        if measured['group_count'] < settings['critic_min_groups']:
            reasons.append('insufficient independent calibration groups')
        if len({e['success'] for e in train['executions']}) != 2:
            reasons.append('training labels lack success/failure diversity')
        if len({e['success'] for e in calibration['executions']}) != 2:
            reasons.append('calibration labels lack success/failure diversity')
        if not measured['discriminative']:
            reasons.append('scene predictions missing or constant')
        if measured['coverage'] < settings['critic_min_coverage']:
            reasons.append('insufficient complete-scene prediction coverage')
        if constant is None or measured['loss_with_abstention'] is None or measured['loss_with_abstention'] >= constant:
            reasons.append('predictor does not beat training prior')
        return reasons
    return {'promote': promote, 'current_supported': supported, 'calibration_eligible': enough,
            'before': before, 'after': after, 'training_prior': prior, 'constant_loss': constant,
            'unsupported_reasons': {'current': unsupported_reasons(before), 'challenger': unsupported_reasons(after)},
            'reason': 'validated improvement' if promote else 'no supported improvement'}


def revision_view(evidence, training):
    """Only controller measurements on training inputs reach the Critic model."""
    ids = {c['id'] for c in training['cases']}
    fields = {'case_id', 'inputs', 'candidate_output', 'baseline_output', 'candidate', 'baseline',
              'execution', 'hard_errors', 'metric_deltas', 'candidate_tool_hash', 'critic_hash'}
    return [{k: v for k, v in row.items() if k in fields} | {'source_kind': 'offline_replay'}
            for row in evidence or [] if row.get('case_id') in ids]


def diagnostic_archive(training, revisions):
    originals = {c['id']: c for c in training['cases']}
    ordered = sorted(revisions, key=lambda r: ('error' not in r.get('candidate', {}), r['case_id']))
    extra = [originals[row['case_id']] | {'output': row['candidate_output'], 'output_replayable': True,
             'test_output_kind': 'offline_candidate'} for row in ordered if 'candidate_output' in row][:8]
    return training | {'cases': [*extra, *training['cases'][:8]]}


def support_spec(spec, training, runner, source):
    result = copy.deepcopy(spec)
    features = result['probability_model'].get('features', [])
    if not isinstance(features, list) or any(f not in spec['metrics'] for f in features):
        raise ValueError('probability features must name declared numerical metrics')
    values = defaultdict(list)
    for case in training['cases']:
        if case.get('input_replayable') and case.get('output_replayable'):
            a = runner.assess(source, case, case['output'], evaluation_spec=spec)
            for feature in features:
                value = a.get('metrics', {}).get(feature)
                if value is not None:
                    values[feature].append(float(value))
    ranges = {}
    for feature in features:
        if values[feature]:
            lo, hi = min(values[feature]), max(values[feature]); margin = max(1e-6, (hi - lo) * .1)
            ranges[feature] = [lo - margin, hi + margin]
        else:
            # No observations cannot establish a feature support interval.
            ranges[feature] = [1., 0.]
    result['probability_model']['feature_ranges'] = ranges
    return result


class CriticManager:
    def __init__(self, root, settings, runner, seeds, publish, workspace, agent, journal, patterns=None, optimization=None):
        self.root, self.settings, self.runner, self.seeds = Path(root), settings, runner, seeds
        self.publish, self.workspace, self.agent, self.journal = publish, workspace, agent, journal
        self.optimization = optimization
        self.patterns = PatternLibrary(patterns or self.root / 'patterns')
        self.root.mkdir(parents=True, exist_ok=True)
        self.unknown = self.root / 'unknown.py'
        if not self.unknown.exists():
            self.unknown.write_text(UNKNOWN_CRITIC)

    def prepare(self, stage, tool, archive, budget, *, revise=False, generate=True, revision_evidence=None, revision_reason=None):
        data = scoped_archive(archive, tool, limit=self.settings['max_cases'])
        training, calibration = split_archive(data['cases'], data['executions'], self.seeds)
        revisions = revision_view(revision_evidence, training)
        check_data = diagnostic_archive(training, revisions)
        identity = fingerprint([tool, archive, revise, generate, revisions, self.optimization, revision_reason])
        saved = self.root / 'stages' / (stage + '.json')
        if saved.exists():
            result = read_json(saved)
            if result['identity'] != identity or digest(Path(result['source'])) != result['code_sha256']:
                raise ValueError('Critic evidence or frozen source changed')
            if fingerprint(result['evaluation_spec']) != result['evaluation_spec_hash']:
                raise ValueError('frozen evaluator metadata changed')
            return result
        began = time.monotonic(); scope_id = fingerprint(tool['contexts'])
        index = self.root / tool['tool_id'] / scope_id / 'state.json'
        old = read_json(index) if index.exists() else None
        source_state = old
        if old is None:
            previous = sorted((self.root / tool['tool_id']).glob('*/state.json'), key=lambda p: p.stat().st_mtime)
            source_state = read_json(previous[-1]) if previous else None
        source = Path(source_state['source']) if source_state else self.unknown
        spec = copy.deepcopy(source_state['evaluation_spec']) if source_state else copy.deepcopy(UNKNOWN_SPEC)
        if source_state and digest(source) != source_state['code_sha256']:
            raise ValueError('CriticStore source changed')
        matches = self.patterns.applicable(tool['spec'], self.runner) if source == self.unknown else []
        if matches:
            source = Path(matches[0]['source'])
            spec = copy.deepcopy(matches[0]['metadata'].get('evaluation_spec') or UNKNOWN_SPEC)
        current_training_ids = {c['id'] for c in training['cases']}
        for check in spec['checks']:
            check['evidence_refs'] = [r for r in check.get('evidence_refs', []) if r in current_training_ids]
        # Spec/code reuse is allowed. Task confidence is always recomputed.
        spec = support_spec(spec, training, self.runner, source)
        checks = inspect_critic(source, spec, check_data, self.runner, training_ids=current_training_ids)
        current_goals = target_coverage(spec, checks, self.optimization, training, revisions, self.runner, source)
        reusable = compare(source, source, training, calibration, self.runner, self.settings, spec, spec)
        assessments = [self.runner.assess(source, c, c['output'], evaluation_spec=spec)
                       for c in training['cases'] if c.get('input_replayable') and c.get('output_replayable')]
        training_fingerprint = fingerprint(training)
        diverse = (len({e['group'] for e in training['executions']}) >= self.settings['critic_min_groups']
                   and len({e['success'] for e in training['executions']}) == 2)
        blind = bool(assessments and (any('error' in a for a in assessments) or all(a['status'] == 'unknown' for a in assessments)))
        new_evidence = bool(diverse and (not source_state or source_state.get('training_fingerprint') != training_fingerprint)
                            and any(a.get('probability_success') is None for a in assessments))
        misfit = reusable['calibration_eligible'] and not reusable['current_supported'] and any(a.get('probability_success') is not None for a in assessments)
        requested = generate and (revise or source == self.unknown or blind or not checks['usable'] or misfit or new_evidence
            or (source_state and (source_state.get('status') == 'needs_revision' or source_state.get('contract_hash') != fingerprint(tool['spec']))))
        remaining = budget.remaining('critic', tool['tool_id'])
        if generate and self.optimization is not None and source_state and source_state.get('optimization_goal') != self.optimization:
            requested = True
        has_inputs = any(c.get('input_replayable') for c in training['cases'])
        generation_decision = {'requested': bool(requested), 'training_inputs_available': has_inputs,
            'remaining_budget_before': remaining, 'training_groups': len({e['group'] for e in training['executions']}),
            'training_label_count': len({e['success'] for e in training['executions']}),
            'new_diverse_evidence': new_evidence, 'blind': blind, 'misfit': bool(misfit),
            'reason': ('generation disabled' if not generate else 'reuse passed applicable training diagnostics' if not requested
                       else 'no replayable training input' if not has_inputs else 'critic budget exhausted' if remaining <= 0
                       else 'requested generation within budget')}
        challenger, challenger_spec, challenger_checks = source, spec, checks
        generated, generation_error = False, None
        generation_diagnostics = source_state.get('generation_diagnostics') if source_state else None
        if requested and has_inputs and remaining > 0:
            facts = {'output': 'outputs/' + stage, 'allowed_write_files': ['critic.py', 'evaluation_spec.json'],
                'training_archive': self.publish(self.workspace, stage + '_training.json', training),
                'training_view': self.publish(self.workspace, stage + '_view.json', archive_view(training)),
                'target_contract': self.publish(self.workspace, stage + '_contract.json', tool['spec']),
                'optimization_goal': self.publish(self.workspace, stage + '_goal.json', self.optimization),
                'current_critic': self.publish(self.workspace, stage + '_current.py', source.read_text(), text=True),
                'current_evaluation_spec': self.publish(self.workspace, stage + '_evaluation.json', spec),
                'diagnostic_feedback': self.publish(self.workspace, stage + '_diagnostics.json', {
                    'training_assessments': assessments, 'independent_checks': checks,
                    'goal_coverage': current_goals,
                    'revision_reason': revision_reason,
                    'previous_attempt_error': source_state.get('generation_error') if source_state else None,
                    'previous_training_errors': source_state.get('training_errors', []) if source_state else []}),
                'revision_evidence': self.publish(self.workspace, stage + '_revision.json', revisions),
                'patterns': [self.publish(self.workspace, stage + f'_pattern_{i}.py', Path(p['source']).read_text(), text=True)
                             for i, p in enumerate(matches or self.patterns.applicable(tool['spec'], self.runner))],
                'request': 'revise' if revise else 'prepare'}
            if generation_diagnostics and not generation_diagnostics['checks'].get(
                    'diagnostic_usable', generation_diagnostics['checks']['usable']):
                previous_source = Path(generation_diagnostics['source'])
                if digest(previous_source) != generation_diagnostics['code_sha256']:
                    raise ValueError('rejected Critic source changed')
                facts['rejected_generation'] = self.publish(self.workspace, stage + '_rejected.json',
                    {k: generation_diagnostics[k] for k in ('evaluation_spec', 'checks', 'stage')})
                facts['rejected_critic'] = self.publish(self.workspace, stage + '_rejected.py',
                    previous_source.read_text(), text=True)
            self.publish(self.workspace, 'replay_codec.py', Path(__file__).with_name('runtime.py').read_text(), text=True)
            output = self.workspace / facts['output']; output.mkdir(parents=True, exist_ok=True)
            state = self.journal.model(stage, facts | {'input_hashes': {str(p.relative_to(self.workspace)): digest(p)
                for p in (self.workspace / 'inputs').glob(stage + '*') if p.is_file()}},
                lambda: self.agent.run(stage, 'critic.md', facts), budget, 'critic', tool['tool_id'])
            generated = True
            if state['status'] == 'complete':
                try:
                    proposed = safe_file(output, 'critic.py'); declared = read_json(safe_file(output, 'evaluation_spec.json'))
                    validate_spec(declared, [c['id'] for c in training['cases']])
                    validate_target_bindings(declared, (self.optimization or {}).get('evaluation_targets', [])
                                             if self.optimization is not None else None)
                    if not any(isinstance(n, ast.FunctionDef) and n.name == 'assess' for n in ast.parse(proposed.read_text()).body):
                        raise ValueError('Critic must expose assess')
                    path = self.root / 'code' / (fingerprint([digest(proposed), declared]) + '.py')
                    path.parent.mkdir(parents=True, exist_ok=True)
                    if not path.exists():
                        shutil.copyfile(proposed, path); path.chmod(0o444)
                    proposed_spec = support_spec(declared, training, self.runner, path)
                    proposed_checks = inspect_critic(path, proposed_spec, check_data, self.runner,
                                                     training_ids=current_training_ids)
                    generation_diagnostics = {'stage': stage, 'source': str(path), 'code_sha256': digest(path),
                        'evaluation_spec': proposed_spec, 'checks': proposed_checks,
                        'scope': 'Independent checks and metadata from training evidence only; not calibrated predictions'}
                    if not proposed_checks['diagnostic_usable']:
                        generation_error = 'independent Critic checks failed: ' + str(proposed_checks['errors'])
                    else:
                        challenger, challenger_spec, challenger_checks = path, proposed_spec, proposed_checks
                except (OSError, ValueError, TypeError, KeyError, SyntaxError) as exc:
                    generation_error = f'{type(exc).__name__}: {exc}'
            else:
                generation_error = state.get('error', state['status'])
        comparison = (reusable if source == challenger and spec == challenger_spec else compare(
            source, challenger, training, calibration, self.runner, self.settings, spec, challenger_spec))
        current_supported = comparison['current_supported'] and checks['usable']
        repair_promote = bool(source != challenger and not checks['usable'] and challenger_checks['usable']
            and comparison['calibration_eligible'] and comparison['after']['discriminative']
            and comparison['after']['coverage'] >= comparison['before']['coverage']
            and comparison['after']['loss_with_abstention'] <= comparison['before']['loss_with_abstention']
            and comparison['after']['loss_with_abstention'] < comparison['constant_loss'])
        promote = (comparison['promote'] or repair_promote) and challenger_checks['usable']
        trusted = bool(promote or current_supported)
        chosen, chosen_spec, chosen_checks = (challenger, challenger_spec, challenger_checks) if promote else (source, spec, checks)
        challenger_goals = target_coverage(challenger_spec, challenger_checks, self.optimization,
                                          training, revisions, self.runner, challenger)
        if not trusted:
            retained = checks['verified_metrics']
            if (diagnostic_quality(challenger_checks, challenger_goals, retained)
                    > diagnostic_quality(checks, current_goals, retained)
                    or (source == self.unknown and challenger != source and challenger_checks['diagnostic_usable'])):
                chosen, chosen_spec, chosen_checks = challenger, challenger_spec, challenger_checks
        chosen_goals = challenger_goals if chosen == challenger else current_goals
        expected_metrics = set(checks['verified_metrics']) | set((old or {}).get('lost_verified_metrics', []))
        lost_metrics = sorted(expected_metrics - set(chosen_checks['verified_metrics']))
        training_errors = [a for a in assessments if 'error' in a] + chosen_checks['errors']
        status = 'calibrated' if trusted else ('diagnostic_only' if data['cases'] else 'unsupported_context')
        if old and old['calibrated'] and comparison['calibration_eligible'] and not trusted:
            status = 'needs_revision'
        result = {'identity': identity, 'training_fingerprint': training_fingerprint, 'contract_hash': fingerprint(tool['spec']),
            'tool_id': tool['tool_id'], 'context_id': scope_id, 'source': str(chosen), 'code_sha256': digest(chosen),
            'evaluation_spec': chosen_spec, 'evaluation_spec_hash': fingerprint(chosen_spec), 'checks': chosen_checks,
            'goal_coverage': chosen_goals, 'lost_verified_metrics': lost_metrics,
            'evaluation_support': ('calibrated' if trusted else 'partial_diagnostic'
                                   if chosen_checks['verified_metrics'] and (chosen_checks['unknown_metrics'] or lost_metrics)
                                   else 'verified_diagnostic' if chosen_checks['verified_metrics'] else 'unknown'),
            'status': status, 'calibrated': trusted, 'comparison': comparison, 'generation_error': generation_error,
            'generation_diagnostics': generation_diagnostics,
            'optimization_goal': self.optimization,
            'verified_repair_promoted': repair_promote,
            'training_errors': training_errors, 'generation_attempted': generated,
            'generation_decision': generation_decision,
            'revision_case_ids': [r['case_id'] for r in revisions],
            'revision_reason': revision_reason,
            'aggregation': 'frozen assess + aggregate, complete captured scenes, grouped independent calibration',
            'calibration_id': fingerprint([digest(chosen), chosen_spec, data]), 'contexts': tool['contexts'],
            'calibration_wall_seconds': time.monotonic() - began}
        write_json(saved, result); write_json(index, result)
        self.patterns.record(chosen, tool['spec'], training, self.runner, evaluation_spec=chosen_spec)
        return result

    def flag(self, state, reason):
        path = self.root / state['tool_id'] / state['context_id'] / 'state.json'
        current = read_json(path); current.update(status='needs_revision', revision_reason=reason)
        write_json(path, current)
