import pytest

from policies.ours.critic_checks import inspect_critic, validate_spec
from policies.ours.critic_coverage import validate_target_bindings, target_coverage, diagnostic_quality
from policies.ours.config import resolve_method
from policies.ours.critic import CriticManager
from policies.ours.feedback import critic_revision_reason
from policies.ours.campaign import lineage_view
from policies.ours.registry import tool_view
from policies.ours.scheduler import Budget, Journal
from tests.ours.helpers import FastRunner, write_json
from tests.ours.test_branch_invariants import bundles, dataset


TARGET = 'reduce scalar offset'


def spec():
    return {'purpose': 'Independent scalar diagnostics',
            'metrics': {
                'residual': {'meaning': 'distance outside zero range', 'direction': 'min',
                             'unit': 'dimensionless', 'reference_kind': 'mathematical'},
                'finite': {'meaning': 'nonfinite violation', 'direction': 'constraint',
                           'unit': 'dimensionless', 'reference_kind': 'mathematical'}},
            'checks': [{'property': 'range', 'metric': 'residual', 'path': [], 'minimum': 0, 'maximum': 0},
                       {'property': 'finite', 'metric': 'finite', 'path': []}],
            'target_coverage': [{'target': TARGET, 'metrics': ['residual'],
                                 'reason': 'declared scalar residual hypothesis'}],
            'probability_model': {'kind': 'none', 'features': []}, 'unknown_when': ['No task predictor']}


PARTIAL = 'def assess(inputs, output, context):\n return {"status":"pass", "probability_success":None, "metrics":{"residual":max(0., float(output)), "finite":0}}\n'


def test_failed_metric_does_not_discard_independently_valid_metric(tmp_path):
    _, base, _ = bundles(tmp_path)
    training = dataset(tool_view(base, 't', 't001'))
    source = tmp_path / 'partial.py'; source.write_text(PARTIAL)
    runner = FastRunner(resolve_method({}))
    checked = inspect_critic(source, spec(), training, runner)
    assert not checked['usable'] and checked['diagnostic_usable']
    assert checked['verified_metrics'] == ['residual']
    assert checked['unknown_metrics'] == ['finite'] and checked['partial']
    coverage = target_coverage(spec(), checked, {'evaluation_targets': [TARGET]}, training,
        [{'case_id': 'c1', 'baseline_output': 1, 'candidate_output': 2}], runner, source)
    assert coverage['supported_target_count'] == coverage['responsive_target_count'] == 1


def test_partial_critic_is_adopted_for_target_with_old_capability_explicitly_unknown(tmp_path):
    workspace, base, _ = bundles(tmp_path)
    view = tool_view(base, 't', 't001'); data = dataset(view)
    class Agent:
        calls = 0
        def run(self, stage, template, facts):
            self.calls += 1
            output = workspace / facts['output']
            if self.calls == 1:
                previous = spec(); previous['metrics'].pop('residual'); previous['checks'].pop(0)
                previous['target_coverage'][0]['metrics'] = []
                (output / 'critic.py').write_text('def assess(inputs, output, context):\n import math\n return {"status":"pass", "probability_success":None, "metrics":{"finite":float(not math.isfinite(output))}}\n')
                write_json(output / 'evaluation_spec.json', previous)
            else:
                (output / 'critic.py').write_text(PARTIAL)
                write_json(output / 'evaluation_spec.json', spec())
            return {}
    def publish(workspace, name, value, *, text=False):
        path = workspace / 'inputs' / name
        if text: path.write_text(value)
        else: write_json(path, value)
        return 'inputs/' + name
    settings = resolve_method({}); runner = FastRunner(settings)
    manager = CriticManager(tmp_path / 'critics', settings, runner, [1, 2, 3, 4], publish,
                            workspace, Agent(), Journal(tmp_path / 'journal'),
                            optimization={'evaluation_targets': [TARGET]})
    budget = Budget(tmp_path / 'budget.json', {'critic': 3})
    old = manager.prepare('prepare', view, data, budget)
    new = manager.prepare('repair', view, data, budget, revise=True,
        revision_evidence=[{'case_id': 'c1', 'baseline_output': 1, 'candidate_output': 2}])
    assert old['checks']['verified_metrics'] == ['finite']
    assert new['code_sha256'] != old['code_sha256']
    assert new['checks']['verified_metrics'] == ['residual']
    assert new['lost_verified_metrics'] == ['finite']
    assert new['evaluation_support'] == 'partial_diagnostic' and not new['calibrated']
    assert new['goal_coverage']['responsive_target_count'] == 1
    recalibrated = manager.prepare('recalibrate', view, data, budget, generate=False)
    assert recalibrated['lost_verified_metrics'] == ['finite']
    assert recalibrated['evaluation_support'] == 'partial_diagnostic'
    assert budget.remaining('critic', 't001') == 1


def test_unrelated_verified_metric_does_not_resolve_target_revision():
    report = {'calibrated': False, 'rows': [{'case_id': 'c1', 'status': 'replayed',
              'candidate': {'status': 'pass'}, 'baseline_reproducible': True, 'output_changed': True,
              'metric_deltas': {'unrelated': 1}, 'hard_errors': []}]}
    coverage = {'targets': [{'target': TARGET, 'verified_metrics': [], 'role': 'improvement'}]}
    reason = critic_revision_reason(report, {'metrics': {'unrelated': {'direction': 'min'}}},
                                    {'c1'}, .5, goal_coverage=coverage)
    assert TARGET in reason


def test_goal_coverage_precedes_metric_count():
    checked = {'usable': True, 'verified_metrics': ['a', 'b'], 'check_pass_count': 10,
               'errors': [], 'assessment_coverage': 2}
    targeted = checked | {'verified_metrics': ['target'], 'check_pass_count': 3}
    assert diagnostic_quality(targeted, {'responsive_target_count': 1, 'supported_target_count': 1}, ['a', 'b']) > diagnostic_quality(
        checked, {'responsive_target_count': 0, 'supported_target_count': 0}, ['a', 'b'])


@pytest.mark.parametrize('binding', [None, {}, [{'target': TARGET, 'metrics': [{}], 'reason': 'bad'}],
    [{'target': TARGET, 'metrics': ['unknown'], 'reason': 'bad'}],
    [{'target': TARGET, 'metrics': [], 'reason': ''}]])
def test_invalid_target_binding_is_rejected(binding):
    with pytest.raises(ValueError): validate_spec(spec() | {'target_coverage': binding})


def test_foreign_target_names_cannot_claim_current_goal_coverage():
    with pytest.raises(ValueError): validate_target_bindings(spec(), ['different target'])


def test_outer_history_receives_goal_gaps_and_lost_checks_without_private_calibration():
    critic = {'status': 'diagnostic_only', 'context_id': 'context', 'code_sha256': 'source',
              'evaluation_support': 'partial_diagnostic', 'lost_verified_metrics': ['finite'],
              'goal_coverage': {'unknown_targets': [TARGET]},
              'comparison': {'private_calibration_labels': 'PRIVATE_CANARY'}}
    result = lineage_view({'tool_id': 't001', 'critic': critic})
    assert result['critic']['lost_verified_metrics'] == ['finite']
    assert result['critic']['goal_coverage']['unknown_targets'] == [TARGET]
    assert 'PRIVATE_CANARY' not in str(result)
