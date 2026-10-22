from policies.ours.config import resolve_method
from policies.ours.selection import select_tool
from tests.ours.helpers import FixtureAgent, read_json, write_json
from tests.ours import test_integration as integration


def report(**changes):
    return {'readiness': {'status': 'ok'}, 'tool_errors': 0, 'hard_errors': 0,
            'context_id': 'context', 'calibrated': False, 'prediction_coverage': 0,
            'ece_pred': None, 'cre_pred': None, 'candidate_valid_count': 2,
            'case_count': 2, 'reproducible_count': 2, 'verified_metrics': ['error'],
            'identity': {'tool': 'candidate', 'critic': 'critic'},
            'diagnostic_improvement_count': 0, 'diagnostic_regression_count': 2,
            'rows': [{'case_id': 'c1', 'metric_deltas': {'error': -1}},
                     {'case_id': 'c2', 'metric_deltas': {'error': -2}}], **changes}


def test_all_local_regressions_remain_explicit_outer_exploration():
    chosen = select_tool({'candidate': report()},
        {'candidate': {'hypothesis': 'test a different numerical strategy', 'evidence_refs': ['c1']}},
        resolve_method({}))
    assert chosen['selected'] == 'candidate'
    assert chosen['evaluation_status'] == 'untrusted_exploration'
    assert {'measured_local_regressions', 'no_measured_local_gain'} <= set(chosen['risks'])


def test_unknown_critic_is_not_reported_as_evaluation_approval():
    chosen = select_tool({'candidate': report(verified_metrics=[], critic_errors=2)},
        {'candidate': {'hypothesis': 'test observed issue', 'evidence_refs': ['c1']}}, resolve_method({}))
    assert chosen['selected'] == 'candidate'
    assert {'no_verified_local_metric', 'critic_execution_errors'} <= set(chosen['risks'])


def test_exploration_does_not_relax_execution_contract_or_cre_gates():
    for failure in ({'tool_errors': 1}, {'hard_errors': 1}, {'cre_pred': .2}):
        chosen = select_tool({'candidate': report(**failure)},
            {'candidate': {'hypothesis': 'test observed issue', 'evidence_refs': ['c1']}}, resolve_method({}))
        assert chosen['selected'] is None


def test_completed_replay_candidate_survives_boundary_handoff(tmp_path):
    class Agent(FixtureAgent):
        def run(self, stage, template, facts):
            if facts.get('mode') == 'inner_tool' and stage.endswith('_002'):
                output = self.workspace / facts['output']
                feedback = read_json(self.workspace / facts['feedback'])
                write_json(output / 'decision.json', {
                    'action': 'boundary_repair', 'reason': 'caller ordering also needs repair',
                    'evidence': 'actual captured call', 'evidence_refs': [feedback['cases']['cases'][0]['id']],
                    'missing_inputs': [], 'missing_output_control': ['caller execution order'],
                    'required_source_region': 'policy.py:2-2'})
                return {}
            return super().run(stage, template, facts)
    _, root, result = integration.run_fixture(tmp_path, agent=Agent,
        settings={'outer_rounds': 1, 'max_tools_per_outer': 1, 'tool_candidates_per_outer': 1})
    round_result = result['history'][0]
    session = round_result['sessions']['t001']
    assert session['status'] == session['closure_status'] == 'boundary_failed'
    assert session['evaluation_completed'] and session['boundary_status'] == 'needs_outer_repair'
    assert session['delivery_status'] == 'candidate_ready'
    assert session['complete_candidate_bundle_id'] in round_result['evaluated']
    assert round_result['pending_policy_repairs']
    assert round_result['inner_obligation']['status'] == 'inner_incomplete'
    feedback = round_result['feedback']['tools']['t001']
    assert feedback['candidate'] == session['complete_candidate_bundle_id']
    assert feedback['evaluation_status'] == 'untrusted_exploration'
    assert feedback['boundary_status'] == 'needs_outer_repair'

