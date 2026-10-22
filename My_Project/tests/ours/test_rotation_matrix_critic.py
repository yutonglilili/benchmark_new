"""Rotation residual certification covers rotations and homogeneous transforms."""
from policies.ours import critic_checks

import numpy as np
import pytest
from policies.ours.config import resolve_method
from policies.ours.runtime import encode
from tests.ours.helpers import FastRunner


@pytest.fixture
def checks():
    return critic_checks


def rule():
    return {'property': 'rotation_orthogonality', 'metric': 'residual',
            'path': ['rotation'], 'evidence_refs': ['train']}


@pytest.mark.parametrize('shape', [(3, 3), (4, 4)])
def test_certification_requires_correct_real_positive_and_negative_residuals(tmp_path, checks, shape):
    angle = 0.37
    rotation = np.array([[np.cos(angle), -np.sin(angle), 0],
                         [np.sin(angle), np.cos(angle), 0], [0, 0, 1.]])
    value = rotation
    if shape == (4, 4):
        value = np.eye(4); value[:3, :3] = rotation; value[:3, 3] = [7., -3., 2.]
    data = {'cases': [{'id': 'train', 'inputs': encode({}),
        'output': encode({'rotation': value.tolist()}), 'input_replayable': True,
        'output_replayable': True}], 'executions': []}
    specification = {'purpose': 'Independently verify a rotation residual',
        'metrics': {'residual': {'meaning': 'Frobenius orthogonality residual',
            'direction': 'min', 'unit': 'dimensionless', 'reference_kind': 'mathematical'}},
        'checks': [rule()], 'probability_model': {'kind': 'none'},
        'unknown_when': ['unsupported shape or nonfinite matrix']}
    source = tmp_path/'critic.py'
    source.write_text('import numpy as np\ndef assess(inputs, output, context):\n'
        ' r=np.asarray(output["rotation"],dtype=float)[:3,:3]\n'
        ' return {"status":"pass","probability_success":None,"metrics":'
        '{"residual":float(np.linalg.norm(r.T@r-np.eye(3)))}}\n')
    verified = checks.inspect_critic(source, specification, data, FastRunner(resolve_method({})))
    assert verified['usable'] and verified['verified_metrics'] == ['residual']
    assert {x['kind'] for x in verified['checks']} >= {
        'real', 'mathematical_positive_control', 'mathematical_counterexample'}
    source.write_text('def assess(inputs, output, context):\n'
        ' return {"status":"pass","probability_success":None,"metrics":{"residual":0.}}\n')
    rejected = checks.inspect_critic(source, specification, data, FastRunner(resolve_method({})))
    assert 'residual' not in rejected['verified_metrics']
    assert rejected['errors']


@pytest.mark.parametrize('shape', [(2, 2), (3, 4), (4, 3), (5, 5)])
def test_other_matrix_shapes_remain_unsupported(checks, shape):
    value = np.ones(shape)
    assert checks.mathematical_value({"rotation": value}, rule(), {}) is None
    assert checks.positive_control(value, rule()) is None


def test_nonfinite_rotation_stays_unknown_and_rigid_transform_stays_four_dimensional(checks):
    value = np.eye(3); value[0, 0] = np.nan
    assert checks.mathematical_value({"rotation": value}, rule(), {}) is None
    rigid = rule() | {'property': 'rigid_transform'}
    assert checks.mathematical_value({"rotation": np.eye(3)}, rigid, {}) is None
    assert checks.positive_control(np.eye(3), rigid) is None
    assert checks.mathematical_value({"rotation": np.eye(4)}, rigid, {}) == 0
