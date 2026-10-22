"""Original-code compilation stays controller-owned after declaration errors."""
import copy
from pathlib import Path

import pytest

from policies.ours.artifacts import read_json, seal_bundle, write_json
from policies.ours.campaign import OursCampaign
from policies.ours.config import resolve_method
from policies.ours.discovery import inventory
from policies.ours.scheduler import Budget
from tests.ours.helpers import FastRunner, package
from tests.ours.test_reference_scaffold import fixture


def setup(tmp_path):
    original, _, plan = fixture(tmp_path)
    workspace = tmp_path / 'actor'
    (workspace / 'inputs').mkdir(parents=True)
    source = workspace / 'outputs/initial'
    package(source, 0)
    (source / 'policy.py').write_text(Path(original['files']['policy.py']).read_text())
    settings = resolve_method({'inner_mode': 'privileged'})
    parent = seal_bundle(source, tmp_path / 'task/bundles/initial', settings)
    archive = {'cases': [], 'executions': [{'id': 'execution', 'seed': 1, 'case_ids': []}]}
    catalogue = inventory(parent, 'fixture', archive)
    controller = OursCampaign.__new__(OursCampaign)
    controller.settings = settings
    controller.seeds = {'development': [1, 2, 3, 4]}
    controller._outer_evidence = lambda *args, **kw: {}
    context = {'root': tmp_path / 'task', 'workspace': workspace, 'catalogue': catalogue,
               'discovery_plan': plan, 'archive': archive, 'task': {'task_id': 'fixture'},
               'runner': FastRunner(settings)}
    budget = Budget(tmp_path / 'budget.json', {'policy': 2})
    return controller, context, parent, plan, budget


def test_failed_preparation_handoff_contains_latest_public_error_only(tmp_path):
    controller, context, _, _, _ = setup(tmp_path)
    records = []
    for version, seed in [('failed', 1), ('failed', 5), ('other', 1)]:
        folder = context['workspace']/'evidence'/f'{version}_{seed}'
        folder.mkdir(parents=True)
        (folder/'summary.txt').write_text('submitted code\n' * 2000 +
                                        "Stderr: NameError: name 'runtime' is not defined\n")
        records.append({'id': f'{version}_{seed}', 'version': version, 'seed': seed,
                        'group': f'fixture/{seed}', 'case_ids': [], 'success': False,
                        'execution_success': True,
                        'public_evidence_dir': str(folder.relative_to(context['workspace']))})
    context['archive'] = {'cases': [], 'executions': records}
    controller.settings['max_trace_bytes'] = 512
    result = controller._failed_preparation_evidence(context, {'version': 'failed'})
    assert len(result) == 1
    assert result[0]['execution_id'] == 'failed_1'
    assert "NameError: name 'runtime' is not defined" in result[0]['summary.txt_tail']
    assert len(result[0]['summary.txt_tail'].encode()) <= 512
    assert 'failed_5' not in str(result) and 'other_1' not in str(result)


def test_next_preparation_receives_failed_program_and_its_actual_error(tmp_path):
    from policies.ours.campaign import PreparationRejected
    controller, context, parent, plan, budget = setup(tmp_path)
    attempts, failed_versions = [], []

    def model(ctx, stage, template, facts, budget, kind, tool_id=None):
        budget.reserve(stage, kind, tool_id)
        attempts.append(stage)
        if len(attempts) == 2:
            feedback = read_json(ctx['workspace']/facts['feedback'])
            failure = feedback['previous_preparation_failures'][0]
            assert failure['failed_version'] == failed_versions[0]
            assert failure['failed_prepared_program'] == 'outputs/' + attempts[0]
            assert "name 'runtime' is not defined" in str(failure['failed_execution_evidence'])
        return {'status': 'complete'}

    def preflight(ctx, bundle, *args):
        if failed_versions:
            return
        failed_versions.append(bundle['version'])
        folder = ctx['workspace']/'evidence/failed_prepare'
        folder.mkdir(parents=True)
        (folder/'summary.txt').write_text("Stderr: NameError: name 'runtime' is not defined\n")
        ctx['archive']['executions'].append({'id': 'failed_prepare', 'seed': 1,
            'version': bundle['version'], 'group': 'fixture/1', 'case_ids': [],
            'success': False, 'execution_success': True,
            'public_evidence_dir': 'evidence/failed_prepare'})
        raise PreparationRejected('selected tool has no actual replay inputs')

    controller._model = model
    controller._preflight_scaffold = preflight
    bundle, _, _ = controller._prepare_scaffold(context, 1, parent, plan, budget, [])
    assert bundle['version'] == 'outer_001_policy_002'
    assert len(attempts) == 2 and budget.remaining('policy') == 0


def test_invalid_routing_metadata_does_not_require_agent_to_rewrite_original_tools(tmp_path):
    controller, context, parent, plan, budget = setup(tmp_path)
    rejected = copy.deepcopy(plan)
    rejected['tool_targets'] = [{'tool_id': 't001', 'failure_hypothesis': 'declared too early',
                                'evidence_refs': ['execution'], 'depends_on': []}]
    rejected['discovery_error'] = 'target tool_id is not registered'
    context['discovery_plan'] = rejected
    calls, preflights = [], []

    def model(ctx, stage, template, facts, budget, kind, tool_id=None):
        budget.reserve(stage, kind, tool_id)
        calls.append(facts['mode'])
        assert template == 'policy_prepare.md'
        assert 'tools/t001.py' in facts['allowed_write_files']
        assert 'tools/t002.py' in facts['allowed_write_files']
        output = ctx['workspace'] / facts['output']
        assert (output / 'tools/t001.py').exists() and (output / 'tools/t002.py').exists()
        prepared = read_json(output / 'plan.json')
        prepared.pop('discovery_error')
        write_json(output / 'plan.json', prepared)
        return {'status': 'complete'}

    controller._model = model
    controller._preflight_scaffold = lambda ctx, bundle, *args: preflights.append(bundle['version'])
    bundle, _, references = controller._prepare_scaffold(context, 1, parent, rejected, budget, [])
    assert calls == ['policy_prepare']
    assert budget.remaining('policy') == 1
    assert preflights == ['outer_001_policy_001']
    assert set(references) == {'t001', 't002'}
    assert all(Path(bundle['files'][f'tools/{tid}.py']).read_text() == Path(ref['source']).read_text()
               for tid, ref in references.items())


@pytest.mark.parametrize('failure', ['invalid_boundary', 'empty_failed_discovery'])
def test_invalid_boundary_is_repaired_without_partial_tool_code_or_extra_attempts(tmp_path, failure):
    controller, context, parent, plan, budget = setup(tmp_path)
    rejected = copy.deepcopy(plan)
    if failure == 'empty_failed_discovery':
        # A cancelled/invalid outer plan leaves this placeholder. It must not
        # masquerade as a compiled draft whose write scope forbids new tools.
        rejected['tool_candidates'] = []
        rejected['tool_targets'] = []
        rejected['discovery_error'] = 'outer discovery did not complete'
    else:
        drive = next(c for c in rejected['tool_candidates'] if c['candidate_id'] == 'drive')
        drive['extraction']['input_names'] = ['not_the_required_y']
        drive['optimization']['input_names'] = ['not_the_required_y']
        rejected['discovery_error'] = 'uncaptured y'
    context['discovery_plan'] = rejected
    calls = []

    def model(ctx, stage, template, facts, budget, kind, tool_id=None):
        budget.reserve(stage, kind, tool_id)
        calls.append(facts['mode'])
        output = ctx['workspace'] / facts['output']
        if facts['mode'] == 'discovery_repair':
            assert template == 'outer.md'
            assert facts['allowed_write_files'] == ['plan.json']
            assert not (output / 'tools').exists()
            assert (output / 'policy.py').read_bytes() == Path(parent['files']['policy.py']).read_bytes()
            write_json(output / 'plan.json', plan)
        else:
            assert facts['mode'] == 'policy_prepare'
            assert 'tools/t001.py' in facts['allowed_write_files']
            assert (output / 'tools/t001.py').exists()
        return {'status': 'complete'}

    controller._model = model
    controller._preflight_scaffold = lambda *args: None  # Native preflight is checked separately.
    bundle, _, references = controller._prepare_scaffold(context, 1, parent, rejected, budget, [])
    assert calls == ['discovery_repair', 'policy_prepare']
    assert budget.remaining('policy') == 0
    assert bundle['version'] == 'outer_001_policy_002'
    assert set(references) == {'t001', 't002'}
    repaired = read_json(context['root'] / 'submissions/outer_001_policy_001.json')
    assert repaired['status'] == 'plan_repaired' and repaired['bundle'] is None


def test_unrepaired_boundary_still_fails_boundedly_without_releasing_a_bundle(tmp_path):
    controller, context, parent, plan, budget = setup(tmp_path)
    rejected = copy.deepcopy(plan)
    drive = next(c for c in rejected['tool_candidates'] if c['candidate_id'] == 'drive')
    drive['extraction']['input_names'] = ['missing']
    drive['optimization']['input_names'] = ['missing']
    rejected['discovery_error'] = 'uncaptured y'
    context['discovery_plan'] = rejected

    def model(ctx, stage, template, facts, budget, kind, tool_id=None):
        budget.reserve(stage, kind, tool_id)
        assert facts['allowed_write_files'] == ['plan.json']
        write_json(ctx['workspace'] / facts['output'] / 'plan.json', rejected)
        return {'status': 'complete'}

    controller._model = model
    with pytest.raises(ValueError, match='bounded policy/tool preparation failed'):
        controller._prepare_scaffold(context, 1, parent, rejected, budget, [])
    assert budget.remaining('policy') == 0
    for stage in ('outer_001_policy_001', 'outer_001_policy_002'):
        submission = read_json(context['root'] / f'submissions/{stage}.json')
        assert submission['status'] == 'invalid' and submission['bundle'] is None


@pytest.mark.parametrize('error', [ValueError('execution stage inputs changed on resume'),
                                 RuntimeError('incomplete simulator execution')])
def test_framework_preflight_fault_is_not_reclassified_as_generation_failure(tmp_path, error):
    controller, context, parent, plan, budget = setup(tmp_path)
    def model(ctx, stage, template, facts, budget, kind, tool_id=None):
        budget.reserve(stage, kind, tool_id)
        return {'status': 'complete'}
    def broken_preflight(*args, **kwargs):
        raise error
    controller._model = model
    controller._preflight_scaffold = broken_preflight
    with pytest.raises(type(error), match=str(error)) as caught:
        controller._prepare_scaffold(context, 2, parent, plan, budget, [])
    assert type(caught.value) is type(error)
    assert budget.remaining('policy') == 1
    assert not (context['root']/'rounds/002_discovery_failure.json').exists()
