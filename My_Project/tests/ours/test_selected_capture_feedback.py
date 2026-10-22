"""Regression: rejected discovery still exposes selected capture obligations."""
import copy
from policies.ours import campaign as module

import pytest

from policies.ours.runtime import encode


@pytest.fixture
def controller(monkeypatch):
    monkeypatch.setattr(module, 'tool_view', lambda baseline, task, tid: {'tool_id': tid})
    monkeypatch.setattr(module, 'scoped_archive', lambda archive, tool, **kw: archive)
    value = module.OursCampaign.__new__(module.OursCampaign)
    value.settings = {'max_cases': 64}
    value.seeds = {'development': [1, 2, 3, 4]}
    return value


def inputs():
    baseline = {'version': 'baseline', 'registry': {'tools': {'t001': {}}}}
    context = {'task': {'task_id': 'fixture'}, 'archive': {'cases': [
        {'seed': 1, 'input_replayable': True, 'inputs': encode({'x': 1})},
        {'seed': 3, 'input_replayable': True, 'inputs': encode({'x': 3})},
        {'seed': 2, 'input_replayable': True,
         'inputs': encode({'x': 2, 'budget': 5, 'private_field': 'calibration'})}]}}
    candidate = {'source_ref': 'tool:t001', 'disposition': 'select',
                 'optimization': {'input_names': ['x', 'budget']}}
    return context, baseline, candidate


@pytest.mark.parametrize('targets', [None, [], [{'tool_id': 't001'}]])
def test_selected_metadata_survives_missing_target_inheritance(controller, targets):
    context, baseline, candidate = inputs()
    plan = {'tool_targets': targets, 'tool_candidates': [candidate],
            'discovery_error': 'unrelated invalid blocker'}
    original = copy.deepcopy(plan)
    rows = controller._preparation_input_requirements(context, baseline, plan)
    assert len(rows) == 1
    assert rows[0]['required_input_keys'] == ['x', 'budget']
    assert rows[0]['captured_training_keys'] == ['x']
    assert rows[0]['missing_required_keys'] == ['budget']
    assert rows[0]['training_calls'] == 2
    assert rows[0]['status'] == 'requires_capture'
    assert plan == original  # Diagnostic feedback cannot accept/alter the rejected plan.


def test_calibration_only_capture_cannot_satisfy_selected_obligation(controller):
    context, baseline, candidate = inputs()
    context['archive']['cases'] = context['archive']['cases'][2:]
    rows = controller._preparation_input_requirements(context, baseline,
        {'tool_targets': [{'tool_id': 't001'}], 'tool_candidates': [candidate]})
    assert rows[0]['training_calls'] == 0
    assert rows[0]['captured_training_keys'] == []
    assert rows[0]['missing_required_keys'] == ['budget', 'x']
    assert rows[0]['status'] == 'missing_training_calls'


def test_nonselected_and_unregistered_sources_do_not_create_obligations(controller):
    context, baseline, candidate = inputs()
    rows = controller._preparation_input_requirements(context, baseline, {
        'tool_targets': [], 'tool_candidates': [
            candidate | {'disposition': 'blocked'},
            candidate | {'source_ref': 'code:helper'},
            candidate | {'source_ref': 'tool:t999'}]})
    assert rows == []
