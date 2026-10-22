"""Explicit coordinate geometry must not mix angular or unrelated fields."""
import copy
import math
import pytest
from policies.ours import critic_checks
from policies.ours.config import resolve_method
from policies.ours.runtime import encode
from tests.ours.helpers import FastRunner


def specification(source='input', axes=(0, 1), measure='distance'):
    rule={'property':'coordinate_distance','metric':'value','path':['first'],
          'reference_source':source,'reference_path':['second'],'coordinates':list(axes),
          'measure':measure,'evidence_refs':['train']}
    if measure=='range_violation': rule.update(minimum=0.2,maximum=0.8)
    return {'purpose':'Coordinate geometry fixture', 'metrics':{'value':{'meaning':'Projected Euclidean distance',
            'unit':'metres','direction':'min','reference_kind':'hypothesis'}},
            'checks':[rule],'probability_model':{'kind':'none'},'unknown_when':['invalid vector']}


@pytest.mark.parametrize('source',['input','output'])
@pytest.mark.parametrize('axes',[(0,1),(0,1,2),(1,)])
@pytest.mark.parametrize('measure',['distance','range_violation'])
def test_independent_distance_and_controls(tmp_path,source,axes,measure):
    spec=specification(source,axes,measure)
    inputs={'second':(1.,2.,3.)}
    output={'first':(1.3,2.4,3.7),'second':[1.,2.,3.]}
    data={'cases':[{'id':'train','inputs':encode(inputs),'output':encode(output),
                   'input_replayable':True,'output_replayable':True}],'executions':[]}
    critic=tmp_path/'critic.py'
    critic.write_text('import math\ndef assess(inputs,output,context):\n'
        f' a=output["first"];b={"inputs" if source=="input" else "output"}["second"]\n'
        f' d=math.dist([a[i] for i in {axes!r}],[b[i] for i in {axes!r}])\n'
        f' d=max(0.,0.2-d)+max(0.,d-0.8) if {measure!r}=="range_violation" else d\n'
        ' return {"status":"pass","probability_success":None,"metrics":{"value":d}}\n')
    result=critic_checks.inspect_critic(critic,spec,data,FastRunner(resolve_method({})))
    assert result['verified_metrics']==['value'],result['checks']
    assert not result['errors']
    snapshot=copy.deepcopy((inputs,output))
    controls=critic_checks.coordinate_distance_controls(output,inputs,spec['checks'][0])
    assert (inputs,output)==snapshot
    assert all(isinstance(o['first'],tuple) for _,o,_ in controls)
    critic.write_text('def assess(inputs,output,context):\n return {"status":"pass","probability_success":None,"metrics":{"value":0.}}\n')
    assert not critic_checks.inspect_critic(critic,spec,data,FastRunner(resolve_method({})))['verified_metrics']


@pytest.mark.parametrize('override',[
    {'coordinates':[]},{'coordinates':[True]},{'coordinates':[0,0]},
    {'coordinates':[-1]},{'coordinates':[0,1,2,3]},
    {'reference_source':'other'},{'reference_path':'second'},
    {'reference_source':'output','reference_path':['first']},
    {'measure':'range_violation','minimum':-1.,'maximum':1.},
    {'measure':'range_violation','minimum':2.,'maximum':1.},
    {'measure':'range_violation','minimum':0.,'maximum':float('inf')},
    {'measure':'other'}])
def test_invalid_declaration_rejected(override):
    spec=specification();spec['checks'][0].update(override)
    with pytest.raises(ValueError):critic_checks.validate_spec(spec,['train'])


@pytest.mark.parametrize('first',[[1.],[float('nan'),2.,3.],[[1.,2.,3.]]])
def test_invalid_domain_not_scored(first):
    with pytest.raises(ValueError):
        critic_checks.mathematical_value({'first':first},specification()['checks'][0],{'second':[1.,2.,3.]})


def test_excluded_angular_coordinate_has_no_distance_effect():
    rule=specification()['checks'][0]
    assert math.isclose(critic_checks.mathematical_value({'first':[4.,6.,99.]},rule,{'second':[1.,2.,-80.]}),5.)


@pytest.mark.parametrize('source',['input','output'])
def test_hidden_reference_coordinate_dependency_is_rejected(tmp_path,source):
    # Incorrect formula agrees on the real case because the hidden field is 0.
    # Only an excluded reference-coordinate control exposes the dependency.
    spec=specification(source)
    data={'cases':[{'id':'train','inputs':encode({'second':[1.,2.,0.]}),
        'output':encode({'first':[1.3,2.4,0.],'second':[1.,2.,0.]}),
        'input_replayable':True,'output_replayable':True}],'executions':[]}
    critic=tmp_path/'critic.py'
    critic.write_text('import math\ndef assess(inputs,output,context):\n'
        f' a=output["first"];b={"inputs" if source=="input" else "output"}["second"]\n'
        ' d=math.sqrt((a[0]-b[0])**2+(a[1]-b[1])**2+b[2]**2)\n'
        ' return {"status":"pass","probability_success":None,"metrics":{"value":d}}\n')
    assert not critic_checks.inspect_critic(critic,spec,data,FastRunner(resolve_method({})))['verified_metrics']
