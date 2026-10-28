"""Bounded generation exhaustion skips only its outer round; framework faults remain visible."""
import pytest

from policies.ours.artifacts import read_json
from policies.ours.campaign import GenerationExhausted, OursCampaign
from tests.ours.test_integration import run_fixture
from tests.ours.helpers import FastRunner
from tests.ours.test_privileged_inner import FactExecutor, TeacherAgent


@pytest.mark.parametrize('phase', ['_prepare_scaffold', '_ensure_actionable_targets'])
def test_later_generation_exhaustion_advances_outer_round(tmp_path, monkeypatch, phase):
    original = getattr(OursCampaign, phase)
    attempts = []
    def exhaust(self, ctx, *args, **kwargs):
        # The round argument precedes baseline in preparation, follows plan in routing.
        number = args[0] if phase == '_prepare_scaffold' else args[2]
        if number == 2:
            attempts.append(number)
            raise GenerationExhausted('bounded generation exhausted')
        return original(self, ctx, *args, **kwargs)
    monkeypatch.setattr(OursCampaign, phase, exhaust)
    config, root, report = run_fixture(tmp_path, agent=TeacherAgent, executor=FactExecutor,
        settings={'inner_mode': 'privileged', 'outer_rounds': 3,
                  'max_tools_per_outer': 1, 'tool_candidates_per_outer': 1,
                  'actor_submissions_per_tool': 1})
    first, failed, last = report['history']
    assert first['sessions'] and first['inner_obligation']['status'] == 'completed'
    assert failed['retained'] == first['retained']
    assert failed['generation_failure']['type'] == 'GenerationExhausted'
    assert failed['inner_obligation']['status'] == 'not_started_generation_exhausted'
    assert failed['recoverable_failure'] == 'generation_exhausted'
    assert failed['stop_reason'] is None
    assert last['round'] == 3
    task = root/'tasks/task_03_banana_plate'
    stages = read_json(task/'stage_index.json')['stages']
    assert stages['validation']['status'] == stages['heldout']['status'] == 'complete'
    assert (task/'selected_result.json').is_file()
    assert report['selected']['version'] in (first['retained'], last['retained'], 'initial_000')
    assert list((task/'model_stages').glob('outer_003*'))
    # A resumed completed task must not retry the already exhausted round.
    campaign = OursCampaign(config, root, executor_type=FactExecutor,
                           agent_type=TeacherAgent, offline_type=FastRunner)
    assert campaign.run() == 0 and attempts == [2]


@pytest.mark.parametrize('error', [RuntimeError('simulator unavailable'), ValueError('checkpoint corrupt')])
def test_framework_faults_remain_visible(tmp_path, monkeypatch, error):
    original = OursCampaign._prepare_scaffold
    def fail(self, ctx, number, *args, **kwargs):
        if number == 2:
            raise error
        return original(self, ctx, number, *args, **kwargs)
    monkeypatch.setattr(OursCampaign, '_prepare_scaffold', fail)
    with pytest.raises(AssertionError, match=str(error)):
        run_fixture(tmp_path, agent=TeacherAgent, executor=FactExecutor,
            settings={'inner_mode': 'privileged', 'outer_rounds': 3,
                      'max_tools_per_outer': 1, 'tool_candidates_per_outer': 1,
                      'actor_submissions_per_tool': 1})
    assert not (tmp_path/'ours/tasks/task_03_banana_plate/report.json').exists()


def test_first_generation_exhaustion_advances_outer_round(tmp_path, monkeypatch):
    original = OursCampaign._prepare_scaffold
    def fail_once(self, ctx, number, *args, **kwargs):
        if number == 1:
            raise GenerationExhausted('first cycle required')
        return original(self, ctx, number, *args, **kwargs)
    monkeypatch.setattr(OursCampaign, '_prepare_scaffold', fail_once)
    config, root, report = run_fixture(tmp_path, agent=TeacherAgent, executor=FactExecutor,
        settings={'inner_mode': 'privileged', 'outer_rounds': 3,
                  'max_tools_per_outer': 1, 'tool_candidates_per_outer': 1,
                  'actor_submissions_per_tool': 1})
    first = report['history'][0]
    assert first['recoverable_failure'] == 'generation_exhausted'
    assert first['generation_failure']['type'] == 'GenerationExhausted'
    assert first['retained'] == 'initial_000'
    assert first['stop_reason'] is None
    assert report['history'][-1]['round'] == 3
    assert (root/'tasks/task_03_banana_plate/report.json').is_file()
