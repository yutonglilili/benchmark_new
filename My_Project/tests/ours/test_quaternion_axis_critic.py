"""Independent quaternion basis projection checks carry no task labels."""
import numpy as np
import pytest
from scipy.spatial.transform import Rotation
from policies.ours import critic_checks
from policies.ours.config import resolve_method
from policies.ours.runtime import encode
from tests.ours.helpers import FastRunner


def specification(order, local, world, absolute, measure):
    rule = {'property': 'quaternion_axis_component', 'metric': 'value',
            'path': ['orientation'], 'quaternion_order': order,
            'local_axis': local, 'world_axis': world, 'absolute': absolute,
            'measure': measure, 'evidence_refs': ['train']}
    if measure == 'range_violation':
        rule.update(minimum=0.5, maximum=1.)
    return {'purpose': 'Check quaternion basis projection formula',
            'metrics': {'value': {'meaning': 'Rotated basis component', 'unit': 'dimensionless',
                'direction': 'min', 'reference_kind': 'mathematical'}},
            'checks': [rule], 'probability_model': {'kind': 'none'},
            'unknown_when': ['not a finite unit quaternion']}


@pytest.mark.parametrize('order', ['xyzw', 'wxyz'])
@pytest.mark.parametrize('local,world', [(a,b) for a in range(3) for b in range(3)])
@pytest.mark.parametrize('absolute,measure', [(False,'component'), (True,'component'), (True,'range_violation')])
def test_rotations_are_certified_and_constant_evaluator_rejected(tmp_path, order, local, world, absolute, measure):
    q = Rotation.from_euler('xyz', [0.27,-0.41,0.63]).as_quat()
    if order == 'wxyz': q = q[[3,0,1,2]]
    data = {'cases': [{'id': 'train', 'inputs': encode({}),
        'output': encode({'orientation': q.tolist()}),
        'input_replayable': True, 'output_replayable': True}], 'executions': []}
    spec = specification(order, local, world, absolute, measure)
    source = tmp_path/'critic.py'
    source.write_text('import numpy as np\nfrom scipy.spatial.transform import Rotation\n'
        'def assess(inputs, output, context):\n'
        ' q=np.asarray(output["orientation"],dtype=float)\n'
        f' q=q[[1,2,3,0]] if {order!r}=="wxyz" else q\n'
        f' v=float(Rotation.from_quat(q).as_matrix()[{world},{local}])\n'
        f' v=abs(v) if {absolute!r} else v\n'
        f' v=max(0.,0.5-v)+max(0.,v-1.) if {measure!r}=="range_violation" else v\n'
        ' return {"status":"pass","probability_success":None,"metrics":{"value":v}}\n')
    runner = FastRunner(resolve_method({}))
    good = critic_checks.inspect_critic(source, spec, data, runner)
    assert good['verified_metrics'] == ['value'], good['checks']
    assert not good['errors']
    source.write_text('def assess(inputs, output, context):\n'
        ' return {"status":"pass","probability_success":None,"metrics":{"value":0.}}\n')
    bad = critic_checks.inspect_critic(source, spec, data, runner)
    assert bad['errors'] and not bad['verified_metrics']


@pytest.mark.parametrize('value', [[0,0,0,0], [0,0,0,2], [0,0,float('nan'),1], [0,0,1]])
def test_nonunit_nonfinite_and_wrong_shapes_remain_unknown(value):
    spec = specification('xyzw',0,2,True,'component')
    assert critic_checks.mathematical_value({'orientation':value},spec['checks'][0],{}) is None


@pytest.mark.parametrize('field,value', [('local_axis',True),('world_axis',3),('quaternion_order','ambiguous'),('absolute',1)])
def test_ambiguous_or_invalid_conventions_rejected(field,value):
    spec = specification('xyzw',0,2,True,'component')
    spec['checks'][0][field]=value
    with pytest.raises(ValueError):critic_checks.validate_spec(spec,{'train'})
