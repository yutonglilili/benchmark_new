from pathlib import Path
from unittest.mock import Mock

import pytest

from scripts.aspire.run_fix_continuation import AspireFixContinuation, bind_imported_task_workspaces
from robolab.benchmark.aspire import AspireCampaign


def continuation(tmp_path):
    campaign = object.__new__(AspireFixContinuation)
    campaign.root = tmp_path
    campaign.seeds = {'development': [1, 2, 3, 4], 'evaluation': [11, 12]}
    return campaign


def test_evolution_only_rechecks_baseline_with_supported_protocols(tmp_path, monkeypatch):
    campaign = continuation(tmp_path)
    executor = Mock()
    executor.evaluate.return_value = {'candidates': [{'complete': True, 'execution_success_count': 1}]}
    evolve = Mock(return_value='evolved')
    monkeypatch.setattr(AspireCampaign, 'evo', evolve)
    task = {'task_id': 'banana'}
    assert campaign.phases == ('evo',)
    assert campaign.evo(task, executor) == 'evolved'
    calls = executor.evaluate.call_args_list
    assert [call.args[3] for call in calls] == ['aspire_fix_loop', 'aspire_fix_loop', 'aspire_heldout']
    assert [call.args[1] for call in calls] == [[1], [1, 2, 3, 4], [11, 12]]
    assert calls[0].kwargs == {'media': True}
    assert list(calls[0].args[0].values())[0].read_text() == 'get_env_observation()\nRESULT = False\n'
    assert all(call.args[0] == {'fix': tmp_path / 'tasks/banana/development/fix_code.py'} for call in calls[1:])
    evolve.assert_called_once_with(task, executor)


def test_incomplete_simulation_stops_before_model_generation(tmp_path, monkeypatch):
    campaign = continuation(tmp_path)
    executor = Mock()
    executor.evaluate.side_effect = [
        {'candidates': [{'complete': True, 'execution_success_count': 1}]},
        {'candidates': [{'complete': False}]},
    ]
    evolve = Mock()
    monkeypatch.setattr(AspireCampaign, 'evo', evolve)
    with pytest.raises(RuntimeError, match='baseline simulation is incomplete'):
        campaign.evo({'task_id': 'banana'}, executor)
    assert executor.evaluate.call_count == 2
    evolve.assert_not_called()


def test_imported_fix_and_evo_bind_same_private_tmp(tmp_path):
    from robolab.benchmark.readonly_evidence import task_tmp_root
    bind_imported_task_workspaces(tmp_path, 'banana')
    task = tmp_path / 'tasks/banana'
    for role in ('fix', 'evo'):
        workspace = task / 'actors' / role / 'workspace'
        assert task_tmp_root(workspace).resolve() == (task / 'tmp').resolve()
        assert not (workspace.parent / 'session.json').exists()
    other = tmp_path / 'tasks/drawer/actors/fix/workspace'
    assert task_tmp_root(other).resolve() != (task / 'tmp').resolve()


def test_existing_scene_is_preserved_without_silent_input_replacement(tmp_path):
    campaign = continuation(tmp_path)
    root = tmp_path / 'tasks/banana'
    image = root / 'development/scene/initial.png'
    image.parent.mkdir(parents=True)
    image.write_bytes(b'original immutable scene bytes')
    executor = Mock()
    campaign.capture_scene(root, executor)
    campaign.capture_scene(root, executor)
    executor.evaluate.assert_not_called()
    assert image.read_bytes() == b'original immutable scene bytes'


def test_failed_current_scene_stops_without_starting_baseline_or_agent(tmp_path, monkeypatch):
    campaign = continuation(tmp_path)
    executor = Mock()
    executor.evaluate.return_value = {'candidates': [{'complete': False, 'execution_success_count': 0}]}
    evolve = Mock()
    monkeypatch.setattr(AspireCampaign, 'evo', evolve)
    with pytest.raises(RuntimeError, match='Current public scene observation is incomplete'):
        campaign.evo({'task_id': 'banana'}, executor)
    assert executor.evaluate.call_count == 1
    evolve.assert_not_called()
