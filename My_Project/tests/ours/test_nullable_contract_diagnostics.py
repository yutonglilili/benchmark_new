"""Optional detections keep strict schemas and reproducible baseline diagnostics."""
import numpy as np
import pytest

from policies.ours.contract_checks import check, validate_schema
from policies.ours.inner.evaluate import FactualEvaluator
from policies.ours.runtime import encode


def test_nullable_array_preserves_nonnull_constraints():
    strict = {'type': 'array', 'shape': [3], 'finite': True}
    optional = strict | {'nullable': True}
    validate_schema(optional)
    assert check(None, strict) and check(None, strict | {'nullable': False})
    assert not check(None, optional)
    assert not check(np.zeros(3), optional)
    assert check(np.zeros(4), optional)
    assert check(np.array([0., np.nan, 0.]), optional)
    assert check([0., 0., 0.], optional)
    with pytest.raises(ValueError, match='nullable must be boolean'):
        validate_schema(strict | {'nullable': 'true'})
    nested = {'type': 'dict', 'required': ['point'], 'properties': {'point': optional}}
    validate_schema(nested)
    assert not check({'point': None}, nested)
    assert check({}, nested)


def test_recorded_contract_defects_are_visible_before_candidate_generation():
    from policies.ours.inner.evaluate import recorded_contract_diagnostics
    schema = {'type': 'array', 'shape': [3], 'finite': True}
    data = {'cases': [
        {'id': 'valid', 'output_replayable': True, 'output': encode(np.zeros(3))},
        {'id': 'missing_detection', 'output_replayable': True, 'output': None},
        {'id': 'exception', 'output_replayable': False, 'tool_error': 'ValueError'},
    ]}
    report = recorded_contract_diagnostics(data, {'output_schema': schema})
    assert report['valid_recorded_outputs'] == report['unavailable_outputs'] == 1
    assert [c['case_id'] for c in report['invalid_recorded_outputs']] == ['missing_detection']
    report = recorded_contract_diagnostics(data, {'output_schema': schema | {'nullable': True}})
    assert report['valid_recorded_outputs'] == 2 and not report['invalid_recorded_outputs']
    data['cases'].append({'id': 'broken_encoding', 'output_replayable': True,
                          'output': {'__ours_type__': 'ndarray'}})
    report = recorded_contract_diagnostics(data, {'output_schema': schema})
    assert report['unavailable_outputs'] == 2
    assert report['unavailable_cases'][-1]['case_id'] == 'broken_encoding'


@pytest.mark.parametrize('baseline_result,recorded,replacement,expected', [
    (None, None, None, (False, None, False)),
    (None, None, np.zeros(3), (False, False, True)),
    (np.zeros(3), np.zeros(3), None, (True, True, False)),
    (None, np.ones(3), np.zeros(3), (None, None, False)),
])
def test_privileged_replay_distinguishes_dirty_baseline_from_regression(tmp_path, baseline_result, recorded, replacement, expected):
    baseline, candidate = tmp_path/'baseline.py', tmp_path/'candidate.py'
    baseline.write_text('def run(inputs): pass\n')
    candidate.write_text('def run(inputs): pass\n')
    class Runner:
        def tool(self, source, case):
            return {'status': 'ok', 'output': encode(baseline_result if source == baseline else replacement)}
    spec = {'output_schema': {'type': 'array', 'shape': [3], 'finite': True},
            'replay_comparison': {'mode': 'numeric'}}
    base = {'tool_id': 't001', 'source': baseline, 'spec': spec, 'contexts': {'site': 'ctx'}}
    case = {'id': 'case', 'execution_id': 'execution', 'seed': 1, 'context_id': 'ctx',
            'input_replayable': True, 'output_replayable': True, 'inputs': encode({}), 'output': encode(recorded)}
    report = FactualEvaluator(Runner()).evaluate(base, base | {'source': candidate}, {'cases': [case]}, [], tmp_path/'report.json')
    row = report['rows'][0]
    assert (row['baseline_contract_valid'], row['contract_regression'], row['contract_repair']) == expected
    assert report['contract_repair_count'] == int(expected[2])
    assert report['contract_regression_count'] == int(expected[1] is True)
    # Diagnostic fields do not exempt an invalid candidate from hard rejection.
    assert bool(report['hard_errors']) == (replacement is None)
    from policies.ours.inner.search import report_view
    class Owner:
        def publish(self, workspace, name, value):
            return str(workspace/name)
    summary = report_view(Owner(), tmp_path, 'selection', 'candidate', report)['summary']
    assert summary['baseline_hard_errors'] == report['baseline_hard_errors']
    assert summary['contract_repair_count'] == int(expected[2])
    assert summary['contract_regression_count'] == int(expected[1] is True)
