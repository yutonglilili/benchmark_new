"""Later generation exhaustion finishes the task; framework faults remain visible."""
import pytest

from policies.ours.artifacts import read_json
from policies.ours.campaign import GenerationExhausted, OursCampaign
from tests.ours.test_integration import run_fixture
from tests.ours.helpers import FastRunner
from tests.ours.test_privileged_inner import FactExecutor, TeacherAgent


@pytest.mark.parametrize('phase', ['_prepare_scaffold', '_ensure_actionable_targets'])
def test_later_generation_exhaustion_retains_incumbent_and_finishes(tmp_path, monkeypatch, phase):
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
    first, last = report['history']
    assert first['sessions'] and first['inner_obligation']['status'] == 'completed'
    assert last['retained'] == first['retained']
    assert last['generation_failure']['type'] == 'GenerationExhausted'
    assert last['inner_obligation']['status'] == 'not_started_generation_exhausted'
    assert last['stop_reason'] == 'later-round generation exhausted; preserve last delivered program'
    task = root/'tasks/task_01_banana_plate'
    stages = read_json(task/'stage_index.json')['stages']
    assert stages['validation']['status'] == stages['heldout']['status'] == 'complete'
    assert (task/'selected_result.json').is_file()
    assert report['selected']['version'] in (first['retained'], 'initial_000')
    assert not list((task/'model_stages').glob('outer_003*'))
    # A resumed completed task must not retry exhausted generation.
    campaign = OursCampaign(config, root, executor_type=FactExecutor,
                           agent_type=TeacherAgent, offline_type=FastRunner)
    assert campaign.run() == 0 and attempts == [2]


@pytest.mark.parametrize('round_number,error', [(1, GenerationExhausted('first cycle required')),
                                              (2, RuntimeError('simulator unavailable')),
                                              (2, ValueError('checkpoint corrupt'))])
def test_first_cycle_and_framework_faults_cannot_silently_fall_back(tmp_path, monkeypatch, round_number, error):
    original = OursCampaign._prepare_scaffold
    def fail(self, ctx, number, *args, **kwargs):
        if number == round_number:
            raise error
        return original(self, ctx, number, *args, **kwargs)
    monkeypatch.setattr(OursCampaign, '_prepare_scaffold', fail)
    with pytest.raises(AssertionError, match=str(error)):
        run_fixture(tmp_path, agent=TeacherAgent, executor=FactExecutor,
            settings={'inner_mode': 'privileged', 'outer_rounds': 3,
                      'max_tools_per_outer': 1, 'tool_candidates_per_outer': 1,
                      'actor_submissions_per_tool': 1})
    assert not (tmp_path/'ours/tasks/task_01_banana_plate/report.json').exists()
