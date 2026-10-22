"""Scalar counterexamples must test formulas without changing numeric leaf types."""
import pytest
from policies.ours import critic_checks
from policies.ours.config import resolve_method
from policies.ours.runtime import encode
from tests.ours.helpers import FastRunner


@pytest.mark.parametrize('output,path,property_name', [
    ({'value': 0.3}, ['value'], 'range'),
    ({'vector': [0.1, 0.2, 0.3]}, ['vector', 2], 'range'),
    ({'vector': (0.1, 0.2, 0.3)}, ['vector', 2], 'range'),
    ({'value': 0.3}, ['value'], 'finite'),
])
def test_scalar_controls_certify_real_formula_and_reject_constant(tmp_path, output, path, property_name):
    rule = {'property': property_name, 'metric': 'residual', 'path': path,
            'evidence_refs': ['train']}
    if property_name == 'range':
        rule.update(minimum=-0.2, maximum=0.2)
    spec = {'purpose': 'Verify numeric leaf residuals',
            'metrics': {'residual': {'meaning': 'Numeric property residual',
                'direction': 'min', 'unit': 'dimensionless',
                'reference_kind': 'mathematical'}},
            'checks': [rule], 'probability_model': {'kind': 'none'},
            'unknown_when': ['non-numeric leaf type']}
    data = {'cases': [{'id': 'train', 'inputs': encode({}),
             'output': encode(output), 'input_replayable': True,
             'output_replayable': True}], 'executions': []}
    expression = 'max(0., -0.2-v)+max(0., v-0.2)' if property_name == 'range' else 'float(not math.isfinite(v))'
    source = tmp_path / 'critic.py'
    source.write_text('import math\ndef assess(inputs, output, context):\n'
        f' v=output\n for key in {path!r}: v=v[key]\n'
        ' if type(v) not in (int,float):\n'
        '  return {"status":"unknown","probability_success":None,"metrics":{}}\n'
        ' return {"status":"pass","probability_success":None,"metrics":{"residual":' + expression + '}}\n')
    runner = FastRunner(resolve_method({}))
    good = critic_checks.inspect_critic(source, spec, data, runner)
    assert good['verified_metrics'] == ['residual'], good['checks']
    assert not good['errors']
    source.write_text('def assess(inputs, output, context):\n'
        ' return {"status":"pass","probability_success":None,"metrics":{"residual":0.}}\n')
    bad = critic_checks.inspect_critic(source, spec, data, runner)
    assert 'residual' not in bad['verified_metrics']
    assert bad['errors']
