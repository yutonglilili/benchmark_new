import numpy as np
import pytest
from policies.ours import critic_checks as c
from policies.ours.runtime import encode
from policies.ours.config import resolve_method
from tests.ours.helpers import FastRunner


def rule():
    return {'property':'planar_halfspace_label','metric':'class_error','path':['choice'],
            'input_path':['point'],'center_path':['origin'],'yaw_path':['yaw'],
            'boundary':0.,'positive_label':2,'negative_label':7,'evidence_refs':['train']}


def spec():
    return {'purpose':'Declared planar frame classification','metrics':{'class_error':{
        'meaning':'mismatch with declared frame and class mapping','direction':'min',
        'unit':'indicator','reference_kind':'mathematical'}},'checks':[rule()],
        'probability_model':{'kind':'none'},'unknown_when':['unsupported reference']}


def inputs():return {'point':[3.,-2.,1.],'origin':[3.,-4.,1.],'yaw':0.}


def test_rotation_translation_and_boundary_are_explicit():
    c.validate_spec(spec(),['train'])
    assert c.mathematical_value({'choice':2},rule(),inputs())==0
    assert c.mathematical_value({'choice':7},rule(),inputs())==1
    rotated=inputs()|{'point':[1.,-4.,1.],'yaw':np.pi/2}
    assert c.mathematical_value({'choice':2},rule(),rotated)==0
    assert c.mathematical_value({'choice':2},rule(),rotated|{'yaw':-np.pi/2})==1
    assert c.mathematical_value({'choice':2},rule()|{'boundary':2.},inputs())==0
    assert c.mathematical_value({'choice':7},rule()|{'boundary':2.01},inputs())==0
    assert c.mathematical_value({'choice':np.int64(2)},rule(),inputs())==0


@pytest.mark.parametrize('value',[True,2.0,-1,[],float('nan')])
def test_bad_output_classes_are_not_rounded_or_coerced(value):
    with pytest.raises((ValueError,TypeError)):c.mathematical_value({'choice':value},rule(),inputs())


def test_nonfinite_reference_and_implicit_conventions_are_rejected():
    for altered in [{'yaw':True},{'yaw':float('inf')},{'point':[1.]},{'origin':[0.,float('nan')]}]:
        with pytest.raises(ValueError):c.mathematical_value({'choice':2},rule(),inputs()|altered)
    for field in ['input_path','center_path','yaw_path','boundary','positive_label','negative_label']:
        s=spec();del s['checks'][0][field]
        with pytest.raises(ValueError):c.validate_spec(s,['train'])
    s=spec();s['checks'][0]['negative_label']=2
    with pytest.raises(ValueError):c.validate_spec(s,['train'])


def test_certification_rejects_inverted_labels_and_ignored_rotation(tmp_path):
    source=tmp_path/'critic.py';data={'cases':[{'id':'train','inputs':encode(inputs()),
         'output':encode({'choice':2}),'input_replayable':True,'output_replayable':True}],'executions':[]}
    program='import math\ndef assess(inputs,output,context):\n dx=inputs["point"][0]-inputs["origin"][0];dy=inputs["point"][1]-inputs["origin"][1]\n y=-math.sin(inputs["yaw"])*dx+math.cos(inputs["yaw"])*dy\n expected=2 if y>=0 else 7\n return {"status":"pass","probability_success":None,"metrics":{"class_error":int(output["choice"]!=expected)}}\n'
    source.write_text(program);runner=FastRunner(resolve_method({}))
    good=c.inspect_critic(source,spec(),data,runner)
    assert good['usable'] and good['verified_metrics']==['class_error']
    assert sum(x.get('input_kind')=='mathematical_control' for x in good['checks'])==4
    for wrong in [program.replace('2 if y>=0 else 7','7 if y>=0 else 2'),
                  program.replace('-math.sin(inputs["yaw"])*dx+math.cos(inputs["yaw"])*dy','dy')]:
        source.write_text(wrong);bad=c.inspect_critic(source,spec(),data,runner)
        assert not bad['usable'] and not bad['verified_metrics']
