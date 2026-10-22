import numpy as np
import pytest
from policies.ours import critic_checks as c
from policies.ours.runtime import encode
from policies.ours.config import resolve_method
from tests.ours.helpers import FastRunner


def rule():
    return {'property':'indexed_point_distance','metric':'distance','path':['choice'],
            'input_path':['options'],'point_path':['position'],'reference_path':['reference'],
            'evidence_refs':['train']}


def spec():
    return {'purpose':'Captured selection geometry','metrics':{'distance':{
        'meaning':'distance of selected input point to captured reference',
        'direction':'min','unit':'m','reference_kind':'independent_observation'}},
        'checks':[rule()],'probability_model':{'kind':'none'},'unknown_when':['unsupported input']}


def inputs():
    return {'options':[{'position':[1.,0.,0.]},{'position':[4.,0.,0.]}], 'reference':[2.,0.,0.]}


def test_indexed_distance_changes_with_actual_selection_and_reference():
    assert c.validate_spec(spec(), ['train'])
    assert c.mathematical_value({'choice':0},rule(),inputs())==1.
    assert c.mathematical_value({'choice':1},rule(),inputs())==2.
    assert c.mathematical_value({'choice':np.int64(1)},rule(),inputs())==2.
    assert c.mathematical_value({'choice':1},rule(),inputs()|{'reference':[4.,0.,0.]})==0.


@pytest.mark.parametrize('index',[True,False,1.0,-1,2,float('nan')])
def test_indexed_distance_rejects_invalid_indices(index):
    with pytest.raises(ValueError):c.mathematical_value({'choice':index},rule(),inputs())


def test_indexed_distance_rejects_bad_reference_and_paths():
    with pytest.raises(ValueError):c.mathematical_value({'choice':0},rule(),inputs()|{'reference':[1.,2.]})
    with pytest.raises(ValueError):c.mathematical_value({'choice':0},rule(),inputs()|{'reference':[float('nan'),0.,0.]})
    with pytest.raises(ValueError):c.mathematical_value({'choice':0},rule(),inputs()|{'options':[]})
    broken=spec();del broken['checks'][0]['reference_path']
    with pytest.raises(ValueError,match='reference_path'):c.validate_spec(broken,['train'])
    bad=spec();bad['checks'][0]['evidence_refs']=['calibration']
    with pytest.raises(ValueError,match='training only'):c.validate_spec(bad,['train'])


def test_indexed_formula_certification_checks_inputs_and_selected_index(tmp_path):
    source=tmp_path/'critic.py';data={'cases':[{'id':'train','inputs':encode(inputs()),
        'output':encode({'choice':1}),'input_replayable':True,'output_replayable':True}], 'executions':[]}
    program='import numpy as np\ndef assess(inputs, output, context):\n p=np.asarray(inputs["options"][output["choice"]]["position"]);r=np.asarray(inputs["reference"])\n return {"status":"pass","probability_success":None,"metrics":{"distance":float(np.linalg.norm(p-r))}}\n'
    source.write_text(program)
    good=c.inspect_critic(source,spec(),data,FastRunner(resolve_method({})))
    assert good['usable'] and good['verified_metrics']==['distance']
    assert {'mathematical_positive_control','mathematical_counterexample','selected_index_counterexample'} <= {x['kind'] for x in good['checks']}
    # An evaluator can agree on the real output yet ignore subsequent choices.
    source.write_text(program.replace('output["choice"]','1'))
    wrong=c.inspect_critic(source,spec(),data,FastRunner(resolve_method({})))
    assert not wrong['usable'] and not wrong['verified_metrics']
    source.write_text('def assess(inputs,output,context):\n return {"status":"pass","probability_success":None,"metrics":{"distance":2.}}\n')
    constant=c.inspect_critic(source,spec(),data,FastRunner(resolve_method({})))
    assert not constant['usable'] and not constant['verified_metrics']


def test_optional_metric_abstention_does_not_cancel_valid_certification(tmp_path):
    source=tmp_path/'critic.py';source.write_text('import numpy as np\ndef assess(inputs,output,context):\n return {"status":"pass","probability_success":None,"metrics":{"distance":None if "extra" not in output else int(not np.isfinite(output["extra"]).all())}}\n')
    s=spec();s['checks']=[{'property':'finite','metric':'distance','path':['extra'],'evidence_refs':['old','new']}]
    cases=[{'id':name,'inputs':encode({}),'output':encode(output),'input_replayable':True,'output_replayable':True}
           for name,output in [('old',{}),('new',{'extra':[2.,3.,4.]})]]
    d=c.inspect_critic(source,s,{'cases':cases,'executions':[]},FastRunner(resolve_method({})))
    assert d['usable'] and d['verified_metrics']==['distance']
    assert any(x.get('applicable') is False and x['passed'] is None for x in d['checks'])
    assert all(x['passed'] for x in d['checks'] if x.get('applicable',True))
    # Abstaining specifically on a counterexample remains a failed check.
    source.write_text('import numpy as np\ndef assess(inputs,output,context):\n return {"status":"pass","probability_success":None,"metrics":{"distance":0 if "extra" in output and np.isfinite(output["extra"]).all() else None}}\n')
    d=c.inspect_critic(source,s,{'cases':cases,'executions':[]},FastRunner(resolve_method({})))
    assert not d['verified_metrics']


def test_indexed_controls_are_marked_and_do_not_mutate_real_evidence(tmp_path):
    import copy
    data={'cases':[{'id':'train','inputs':encode(inputs()),'output':encode({'choice':1}),
                    'input_replayable':True,'output_replayable':True}],'executions':[]};before=copy.deepcopy(data)
    source=tmp_path/'critic.py';source.write_text('import numpy as np\ndef assess(inputs,output,context):\n return {"status":"pass","probability_success":None,"metrics":{"distance":float(np.linalg.norm(np.asarray(inputs["options"][output["choice"]]["position"])-inputs["reference"]))}}\n')
    d=c.inspect_critic(source,spec(),data,FastRunner(resolve_method({})))
    assert data==before and d['verified_metrics']==['distance']
    assert {x['input_kind'] for x in d['checks']}=={'captured','mathematical_control'}
