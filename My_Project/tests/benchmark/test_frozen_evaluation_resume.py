"""Model connectivity must not block previously frozen native-only evaluation."""
import pytest

from experiments.ours_model_backends.run import evaluation_only_campaign, verify_frozen_evaluation
from policies.ours.artifacts import read_json, write_json
from policies.ours.campaign import OursCampaign
from tests.ours.helpers import FastRunner
from tests.ours.test_integration import run_fixture
from tests.ours.test_privileged_inner import FactExecutor, TeacherAgent


SETTINGS = {'inner_mode': 'privileged', 'outer_flow': 'legacy', 'outer_rounds': 1,
            'max_tools_per_outer': 1, 'tool_candidates_per_outer': 1,
            'actor_submissions_per_tool': 1, 'inner_simulations_per_tool': 1}


@pytest.fixture
def evaluated(tmp_path):
    return tmp_path, run_fixture(tmp_path, agent=TeacherAgent, executor=FactExecutor, settings=SETTINGS)


def test_completed_frozen_delivery_can_resume_without_model(evaluated):
    output, (cfg, root, report) = evaluated
    proof = verify_frozen_evaluation(cfg, output)
    assert proof['task_03_banana_plate']['delivered'] == report['selected']['version']
    assert proof['task_03_banana_plate']['code_hashes'][report['selected']['version']] == report['selected']['hashes']['code.py']


@pytest.mark.parametrize('damage', ['development', 'validation', 'code', 'seed'])
def test_incomplete_or_changed_program_cannot_skip_model_preflight(evaluated, damage):
    output, (cfg, root, report) = evaluated
    task = root / 'tasks/task_03_banana_plate'
    if damage == 'development':
        p = task / 'rounds/001.json'; row = read_json(p); row['stop_reason'] = None; write_json(p, row)
    elif damage == 'validation':
        p = task / 'stage_index.json'; row = read_json(p); row['stages']['validation']['status'] = 'incomplete'; write_json(p, row)
    elif damage == 'code':
        from pathlib import Path
        p = Path(report['selected']['files']['policy.py']); p.chmod(0o644); p.write_text(p.read_text() + '\nCHANGED = True\n')
    else:
        p = task / 'executions/validation/iter_summary.json'; row = read_json(p); row['candidates'][0]['trials'].pop(); write_json(p, row)
    with pytest.raises(ValueError):
        verify_frozen_evaluation(cfg, output)


def test_unexpected_generation_fails_before_model_call_or_budget_reservation(tmp_path):
    class CountingAgent(TeacherAgent):
        calls = []
        def run(self, stage, template, facts):
            self.calls.append(stage)
            return super().run(stage, template, facts)
    cfg, root, report = run_fixture(tmp_path, agent=CountingAgent, executor=FactExecutor, settings=SETTINGS)
    verify_frozen_evaluation(cfg, tmp_path)
    original_calls = list(CountingAgent.calls)
    task = root / 'tasks/task_03_banana_plate'
    budget = (task / 'rounds/001_budget.json').read_bytes()
    # Simulate a later orchestration defect trying to re-enter development.
    (task / 'rounds/001.json').unlink()
    write_json(root / 'state.json', {'tasks': {'task_03_banana_plate': {'status': 'failed'}}})
    campaign = evaluation_only_campaign(OursCampaign)(cfg, root, agent_type=CountingAgent,
        executor_type=FactExecutor, offline_type=FastRunner)
    assert campaign.run() == 1
    assert 'forbids model stages' in read_json(root / 'state.json')['tasks']['task_03_banana_plate']['error']
    assert CountingAgent.calls == original_calls
    assert (task / 'rounds/001_budget.json').read_bytes() == budget
