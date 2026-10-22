"""Dirty baseline interfaces are diagnosed, never treated as task labels."""
from policies.ours.offline import OfflineRunner

import numpy as np
import pytest

from policies.ours.config import resolve_method
from policies.ours.evidence import report_view
from policies.ours.runtime import encode
from policies.ours.selection import select_tool
from tests.ours.helpers import FastRunner


def replay(tmp_path, baseline_array, candidate_array, *, reproduce=True):
    class Runner(FastRunner):
        evaluate = OfflineRunner.evaluate

    files = []
    for name, array in [('baseline', baseline_array), ('candidate', candidate_array)]:
        source = tmp_path / (name + '.py')
        result = 'np.array([1.,2.,3.])' if array else '[1.,2.,3.]'
        source.write_text('import numpy as np\ndef run(inputs): return ' + result + '\n')
        files.append(source)
    critic = tmp_path / 'critic.py'
    critic.write_text('def assess(inputs, output, context):\n'
        ' return {"status":"pass", "probability_success":None, "metrics":{}, "reason":"fixture"}\n')
    contract = {'replayable': True, 'output_schema': {'type': 'array', 'shape': [3], 'finite': True},
                'replay_comparison': {'mode': 'numeric'}}
    base = {'tool_id': 't001', 'version': 'baseline', 'contexts': {'main': 'ctx'},
            'source': files[0], 'spec': contract}
    candidate = base | {'version': 'candidate', 'source': files[1]}
    old = np.array([1., 2., 3.]) if baseline_array else [1., 2., 3.]
    if not reproduce:
        old = [999., 2., 3.]
    data = {'cases': [{'id': 'case', 'group': 'group', 'execution_id': 'execution',
        'context_id': 'ctx', 'baseline_success': False, 'input_replayable': True,
        'output_replayable': True, 'inputs': encode({'x': 1}), 'output': encode(old)}],
        'executions': [{'id': 'execution', 'group': 'group', 'success': False,
                       'case_ids': ['case'], 'capture_complete': True, 'target_total': 1}]}
    return Runner(resolve_method({})).evaluate(candidate, critic, data,
        calibrated=False, output=tmp_path / 'report.json', baseline=base)


def test_unchanged_original_contract_defect_stays_invalid_without_invented_regression(tmp_path):
    report = replay(tmp_path, False, False)
    assert report['baseline_hard_errors'] == report['hard_errors'] == 1
    assert report['candidate_valid_count'] == report['contract_repair_count'] == 0
    assert report['rows'][0]['contract_regression'] is None
    assert report['objective_repair_count'] == 0
    assert report_view(report)['rows'][0]['baseline_hard_errors']


def test_numeric_preserving_array_repair_is_objective_without_task_prediction(tmp_path):
    report = replay(tmp_path, False, True)
    assert report['baseline_hard_errors'] == 1 and report['hard_errors'] == 0
    assert report['candidate_valid_count'] == report['contract_repair_count'] == 1
    assert report['objective_repair_count'] == 1
    assert not report['rows'][0]['output_changed']  # Same numerical capability.
    assert report['rows'][0]['contract_regression'] is False
    assert report['ece_pred'] is None and report['cre_pred'] is None
    chosen = select_tool({'repair': report}, {'repair': {
        'hypothesis': 'Restore the declared container while preserving numerical values.',
        'evidence_refs': ['case']}}, resolve_method({}))
    assert chosen['status'] == 'exploration' and chosen['ordering'] == 'local_evidence_only'
    assert chosen['evidence_key'][0] == 1


def test_valid_baseline_to_invalid_candidate_is_contract_regression(tmp_path):
    report = replay(tmp_path, True, False)
    assert report['baseline_contract_valid_count'] == 1
    assert report['hard_errors'] == report['contract_regression_count'] == 1
    assert report['candidate_valid_count'] == report['objective_repair_count'] == 0


def test_nonreproduced_baseline_cannot_certify_contract_repair(tmp_path):
    report = replay(tmp_path, False, True, reproduce=False)
    assert report['rows'][0]['baseline_contract_valid'] is None
    assert not report['rows'][0]['baseline_reproducible']
    assert report['contract_repair_count'] == report['objective_repair_count'] == 0
