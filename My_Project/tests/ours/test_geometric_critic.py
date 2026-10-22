import numpy as np
import pytest
from policies.ours.runtime import encode
from policies.ours.config import resolve_method
from tests.ours.helpers import FastRunner

from policies.ours import critic_checks as c


def rule(prop, **kw):
    return {'property': prop, 'metric': 'error', 'path': [], 'evidence_refs': ['train'], **kw}


def spec(r):
    return {'purpose':'Generic captured-input geometry', 'metrics':{'error':{'meaning':'reference residual','direction':'min','unit':'m','reference_kind':'independent_observation'}}, 'checks':[r], 'probability_model':{'kind':'none'}, 'unknown_when':['missing reference']}


def test_rotated_obb_distance_and_invalid_reference():
    r = rule('obb_distance', center_path=['center'], quaternion_path=['q'], extent_path=['extent'], quaternion_order='wxyz')
    inputs={'center':[1.,2.,3.], 'q':[np.sqrt(.5),0.,0.,np.sqrt(.5)], 'extent':[4.,2.,2.]}
    assert c.mathematical_value([1.,3.5,3.],r,inputs)==0
    assert c.mathematical_value([3.,2.,3.],r,inputs)==pytest.approx(1.)
    assert c.mathematical_value([1.,5.,3.],r,inputs)==pytest.approx(1.)
    pos,neg,_=c.reference_controls(inputs,r)
    assert c.mathematical_value(pos,r,inputs)==0
    assert c.mathematical_value(neg,r,inputs)==pytest.approx(1.)
    with pytest.raises(ValueError): c.mathematical_value(pos,r,inputs|{'q':[0.,0.,0.,0.]})
    with pytest.raises(ValueError): c.validate_spec(spec(r|{'quaternion_order':'implicit'}),['train'])


def test_cloud_and_point_reference_formulas():
    inp={'points':[[1.,2.,3.],[4.,2.,3.]],'goal':[1.,2.,3.]}
    r=rule('point_to_cloud',input_path=['points'])
    assert c.mathematical_value([2.,2.,3.],r,inp)==1
    assert c.mathematical_value([4.,2.,3.],r,inp)==0
    assert c.mathematical_value([1.,float('nan'),3.],r,inp) is None
    with pytest.raises(ValueError): c.mathematical_value([0.,0.,0.],r,{'points':[]})
    assert c.mathematical_value([4.,6.,3.],rule('point_distance',input_path=['goal']),inp)==5


def test_direction_and_quaternion_symmetries():
    r=rule('vector_angle',input_path=['axis'])
    assert c.mathematical_value([-1.,0.,0.],r,{'axis':[1.,0.,0.]})==pytest.approx(np.pi)
    assert c.mathematical_value([-1.,0.,0.],r|{'unsigned':True},{'axis':[1.,0.,0.]})==0
    assert c.mathematical_value([0.,0.,0.],r,{'axis':[1.,0.,0.]}) is None
    q=rule('quaternion_angle',input_path=['q'])
    assert c.mathematical_value([-1.,0.,0.,0.],q,{'q':[1.,0.,0.,0.]})==0
    assert c.mathematical_value([0.,1.,0.,0.],q,{'q':[1.,0.,0.,0.]})==pytest.approx(np.pi)


def test_geometry_certification_rejects_constant_critic(tmp_path):
    r=rule('point_to_cloud',input_path=['points'])
    data={'cases':[{'id':'train','inputs':encode({'points':np.array([[0.,0.,0.],[1.,0.,0.]])}), 'output':encode(np.array([0.,0.,0.])), 'input_replayable':True,'output_replayable':True}], 'executions':[]}
    source=tmp_path/'critic.py'
    source.write_text('import numpy as np\ndef assess(inputs, output, context):\n return {"status":"pass","probability_success":None,"metrics":{"error":float(np.min(np.linalg.norm(inputs["points"]-output,axis=1)))}}\n')
    checks=c.inspect_critic(source,spec(r),data,FastRunner(resolve_method({})))
    assert checks['usable'] and checks['verified_metrics']==['error']
    assert {x['kind'] for x in checks['checks']}=={'real','mathematical_positive_control','mathematical_counterexample'}
    source.write_text('def assess(inputs, output, context):\n return {"status":"pass","probability_success":None,"metrics":{"error":0.}}\n')
    checks=c.inspect_critic(source,spec(r),data,FastRunner(resolve_method({})))
    assert not checks['usable'] and not checks['verified_metrics']


def test_reference_checks_cannot_use_unpublished_evidence():
    with pytest.raises(ValueError,match='training only'):
        c.validate_spec(spec(rule('point_distance',input_path=['goal'],evidence_refs=['calibration'])),['train'])
    with pytest.raises(ValueError,match='input_path'):
        c.validate_spec(spec(rule('point_distance')),['train'])
