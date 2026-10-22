import json

import pytest

from robolab.benchmark.deepseek_harness_agent import delivery_status


def fixture(workspace):
    root = workspace / 'outputs/batch'
    (root / 'c001/tools').mkdir(parents=True)
    (root / 'c001/tools/t001.py').write_text('def run(inputs): return inputs\n')
    (root / 'c001/policy.py').write_text('def main():\n    pass\n')
    batch = {'candidates': [{'slot': 1, 'parent_version': 'baseline',
             'hypothesis': 'Handle missing observations explicitly.', 'evidence_refs': ['execution-1']}]}
    spec = {'directory': 'outputs/batch', 'parents': ['baseline'], 'maximum': 5,
            'evidence_refs': ['execution-1'], 'tool_id': 't001',
            'optimization': {'input_names': ['x'], 'output_names': ['y'], 'owned_decisions': []}}
    (root / 'batch.json').write_text(json.dumps(batch))
    return root, batch, spec


@pytest.mark.parametrize('defect', ['parent', 'evidence', 'syntax', 'both', 'empty', 'escape', 'missing_manifest'])
def test_inner_batch_rejected_before_model_completion(tmp_path, defect):
    root, batch, spec = fixture(tmp_path)
    assert delivery_status(tmp_path, [], inner_batch_check=spec)['complete']
    if defect == 'parent':
        batch['candidates'][0]['parent_version'] = 'unsubmitted-slot'
    elif defect == 'evidence':
        batch['candidates'][0]['evidence_refs'] = ['invented']
    elif defect == 'syntax':
        (root / 'c001/tools/t001.py').write_text('def run(:\n')
    elif defect == 'both':
        (root / 'decision.json').write_text('{}')
    elif defect == 'empty':
        batch['candidates'] = []
    elif defect == 'escape':
        spec['directory'] = '../escape'
    (root / 'batch.json').write_text(json.dumps(batch))
    if defect == 'missing_manifest':
        (root / 'batch.json').unlink()
    status = delivery_status(tmp_path, [], inner_batch_check=spec)
    assert not status['complete']
    if defect == 'parent':
        assert "allowed=['baseline']" in str(status['problems'])


def test_inner_handoff_remains_a_valid_alternative(tmp_path):
    root, batch, spec = fixture(tmp_path)
    (root / 'batch.json').unlink()
    (root / 'decision.json').write_text(json.dumps({
        'action': 'boundary_repair', 'reason': 'Caller needs an observation.',
        'evidence': 'The recorded call lacks depth.', 'evidence_refs': ['execution-1'],
        'missing_inputs': ['depth'], 'missing_output_control': [],
        'required_source_region': 'policy.py:1-2'}))
    assert delivery_status(tmp_path, [], inner_batch_check=spec)['complete']
