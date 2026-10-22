"""A validated boundary request returns control without losing evaluated work."""
import pytest

from policies.ours.artifacts import read_json, write_json
from policies.ours.campaign import OursCampaign
from tests.ours.helpers import FixtureAgent
from tests.ours.test_integration import run_fixture
from tests.ours.test_privileged_inner import FactExecutor


class BoundaryAgent(FixtureAgent):
    def run(self, stage, template, facts):
        if facts.get('mode') == 'inner_tool' and stage == 'outer_001_t001_actor_002':
            self.calls.append((self.role, stage))
            feedback = read_json(self.workspace / facts['feedback'])
            write_json(self.workspace / facts['output'] / 'decision.json', {
                'action': 'boundary_repair', 'reason': 'caller order requires repair',
                'evidence': 'captured public call',
                'evidence_refs': [feedback['cases']['cases'][0]['id']],
                'missing_inputs': [], 'missing_output_control': ['caller execution order'],
                'required_source_region': 'policy.py:2-2'})
            return {}
        return super().run(stage, template, facts)


@pytest.mark.parametrize('rounds', [1, 2])
def test_boundary_returns_to_outer_and_keeps_candidate_and_final_delivery(tmp_path, monkeypatch, rounds):
    BoundaryAgent.calls = []
    pending = []
    promotions = []
    original = OursCampaign._plan
    original_promote = OursCampaign._promote
    def promote(self, task, bundle, critics, validation):
        promotions.append(bundle['version'])
        return original_promote(self, task, bundle, critics, validation)
    def plan(self, ctx, number, baseline, budget, repairs):
        pending.append((number, repairs))
        return original(self, ctx, number, baseline, budget, repairs)
    monkeypatch.setattr(OursCampaign, '_plan', plan)
    monkeypatch.setattr(OursCampaign, '_promote', promote)
    _, root, report = run_fixture(tmp_path, agent=BoundaryAgent, executor=FactExecutor,
        settings={'inner_mode': 'privileged', 'outer_rounds': rounds,
                  'min_tool_sessions_per_outer': 2})
    first = report['history'][0]
    assert list(first['sessions']) == ['t001']
    assert first['inner_exit'] == {'action': 'boundary_repair', 'tool_id': 't001'}
    assert {t['tool_id'] for t in first['deferred']} == {'t002', 't003'}
    assert all(t['boundary_tool_id'] == 't001' for t in first['deferred'])
    session = first['sessions']['t001']
    assert session['closure_status'] == 'boundary_failed'
    assert first['inner_obligation']['status'] == 'inner_incomplete'
    assert session['complete_candidate_bundle_id'] in first['evaluated']
    assert first['pending_policy_repairs'][0]['action'] == 'boundary_repair'
    assert not any(s.startswith(('outer_001_t002', 'outer_001_t003')) for _, s in BoundaryAgent.calls)
    task = root / 'tasks/task_01_banana_plate'
    rows = read_json(task / 'executions/outer_001/iter_summary.json')['candidates']
    assert all({t['instance_id'] for t in row['trials']} == {1, 2, 3, 4} for row in rows)
    if rounds == 2:
        assert pending[1][0] == 2 and pending[1][1] == first['pending_policy_repairs']
    assert report['history'][-1]['stop_reason'] == 'outer round limit'
    stages = read_json(task / 'stage_index.json')['stages']
    assert stages['validation']['status'] == stages['heldout']['status'] == 'complete'
    assert promotions == [report['selected']['version']]
    assert (task / 'selected_result.json').is_file()


def test_invalid_boundary_request_does_not_skip_other_tools(tmp_path):
    class InvalidBoundaryAgent(BoundaryAgent):
        def run(self, stage, template, facts):
            result = super().run(stage, template, facts)
            if stage == 'outer_001_t001_actor_002':
                path = self.workspace / facts['output'] / 'decision.json'
                decision = read_json(path)
                decision['evidence_refs'] = ['invented_evidence']
                write_json(path, decision)
            return result
    _, _, report = run_fixture(tmp_path, agent=InvalidBoundaryAgent, executor=FactExecutor,
        settings={'inner_mode': 'privileged', 'outer_rounds': 1})
    first = report['history'][0]
    assert 'inner_exit' not in first
    assert set(first['sessions']) == {'t001', 't002', 't003'}
    assert not first['pending_policy_repairs']
    assert first['sessions']['t001']['submissions'][1]['status'] == 'invalid'
