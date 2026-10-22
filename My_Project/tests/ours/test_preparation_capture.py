"""Preparation repairs capture bindings without shrinking selected ownership."""
from policies.ours.artifacts import read_json
from policies.ours.campaign import OursCampaign
from policies.ours.config import resolve_method
from policies.ours.runtime import encode
from robolab.benchmark.aspire_execution import write_json
from robolab.benchmark.unified import ROOT, resolve
from tests.ours.helpers import FastRunner, FixtureAgent, FixtureExecutor
from tests.ours.test_integration import run_fixture


class CapturePlanAgent(FixtureAgent):
    def run(self, stage, template, facts):
        result = super().run(stage, template, facts)
        if template == 'outer.md':
            path = self.workspace / facts['output'] / 'plan.json'
            plan = read_json(path)
            plan['policy_issue'] = 'Capture the explicit numerical budget before freezing.'
            selected = next(c for c in plan['tool_candidates'] if c['source_ref'] == 'tool:t001')
            selected['optimization']['input_names'].append('budget')
            write_json(path, plan)
        return result


def capture_obligation(agent, facts):
    feedback = read_json(agent.workspace / facts['feedback'])
    row = next(r for r in feedback['input_capture_requirements'] if r['tool_id'] == 't001')
    assert row['required_input_keys'] == ['x', 'budget']
    assert row['missing_required_keys'] == ['budget']
    assert row['captured_training_keys'] == ['x']
    assert row['training_calls'] == 2
    assert row['status'] == 'requires_capture'
    return feedback


def test_capture_binding_repair_enters_inner_loop_without_changing_original_tool(tmp_path):
    class Agent(CapturePlanAgent):
        def run(self, stage, template, facts):
            if facts.get('mode') == 'policy_prepare':
                feedback = capture_obligation(self, facts)
                result = super().run(stage, template, facts)
                output = self.workspace / facts['output']
                write_json(output / 'plan.json', feedback['plan'])
                policy = output / 'policy.py'
                before = policy.read_text()
                after = before.replace('call_tool("t001", {"x": 1}',
                                       'call_tool("t001", {"x": 1, "budget": 2}')
                assert after != before
                policy.write_text(after)
                return result
            return super().run(stage, template, facts)

    class Executor(FixtureExecutor):
        def evaluate(self, codes, seeds, output, phase, **kwargs):
            result = super().evaluate(codes, seeds, output, phase, **kwargs)
            for candidate in result['candidates']:
                captures_budget = '"budget": 2' in codes[candidate['candidate']].read_text()
                for trial in candidate['trials']:
                    if not trial.get('program_workspace'):
                        continue
                    root = self.task_tmp / trial['program_workspace'].removeprefix('/tmp/')
                    for path in (root / 'outputs/ours_trace/calls/t001').glob('*.json'):
                        call = read_json(path)
                        if captures_budget:
                            call['inputs']['items']['budget'] = encode(2)
                        if trial['instance_id'] in (2, 4):
                            call['inputs']['items']['private_calibration_field'] = encode('private')
                        write_json(path, call)
            return result

    _, root, report = run_fixture(tmp_path, agent=Agent, executor=Executor, settings={'outer_rounds': 1})
    task = root / 'tasks/task_01_banana_plate'
    assert read_json(task / 'submissions/outer_001_policy_001.json')['status'] == 'complete'
    assert not (task / 'submissions/outer_001_policy_002.json').exists()
    assert report['history'][0]['inner_obligation']['status'] == 'completed'
    initial = read_json(task / 'bundles/initial_000/bundle.json')
    prepared = read_json(task / 'bundles/outer_001_policy_001/bundle.json')
    assert initial['hashes']['tools/t001.py'] == prepared['hashes']['tools/t001.py']
    assert initial['hashes']['policy.py'] != prepared['hashes']['policy.py']
    cases = read_json(task / 'archive.json')['cases']
    captured = [c for c in cases if c['version'] == 'outer_001_policy_001'
                and c['tool_id'] == 't001' and c['seed'] in (1, 3)]
    assert captured and all('budget' in c['inputs']['items'] for c in captured)


def test_capture_requirement_cannot_be_replaced_by_deleting_plan_input(tmp_path):
    class Agent(CapturePlanAgent):
        def run(self, stage, template, facts):
            if facts.get('mode') == 'policy_prepare':
                capture_obligation(self, facts)
            # Fixture preparation restores input_names=['x'], dropping budget.
            return super().run(stage, template, facts)

    config = resolve(ROOT / 'configs/benchmark/default.yaml', 'ours',
                     tasks=['task_01_banana_plate'], gpus=[[0]])
    config['ours'] = resolve_method({'inner_mode':'critic', 'outer_rounds': 1})
    campaign = OursCampaign(config, tmp_path / 'ours', executor_type=FixtureExecutor,
                            agent_type=Agent, offline_type=FastRunner)
    assert campaign.run() == 1
    state = read_json(tmp_path / 'ours/state.json')['tasks']['task_01_banana_plate']
    assert state['status'] == 'failed'
    assert 'bounded policy/tool preparation failed' in state['error']
    task = tmp_path / 'ours/tasks/task_01_banana_plate'
    for index in (1, 2):
        submission = read_json(task / f'submissions/outer_001_policy_{index:03d}.json')
        assert submission['status'] == 'invalid'
        assert 'changed selected tool decision ownership' in submission['error']
