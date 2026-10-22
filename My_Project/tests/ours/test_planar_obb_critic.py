import copy
import math
import numpy as np
import pytest
from policies.ours import critic_checks as c
from policies.ours.config import resolve_method
from policies.ours.runtime import encode
from tests.ours.helpers import FastRunner


def rule():
    return {'property':'planar_obb_angle','metric':'alignment_angle','path':[],
            'center_path':['center'],'quaternion_path':['q'],'extent_path':['extent'],
            'side_reference_path':['side'],'quaternion_order':'wxyz','axis':'minimum_extent',
            'evidence_refs':['train']}


def spec():
    return {'purpose':'Planar position versus captured OBB orientation',
            'metrics':{'alignment_angle':{'meaning':'signed-side projected-axis angle',
             'direction':'min','unit':'radians','reference_kind':'independent_observation'}},
            'checks':[rule()],'probability_model':{'kind':'none'},'unknown_when':['degenerate reference']}


def inputs():
    return {'center':[3.,-2.,8.],'q':[1.,0.,0.,0.],
            'extent':[.1,2.,3.],'side':[5.,-2.,-9.]}


def test_units_yaw_translation_and_reference_rotation():
    s=spec();c.validate_spec(s,['train']);r=rule();i=inputs()
    assert c.mathematical_value([4.,-2.,-100.],r,i)==pytest.approx(0.)
    assert c.mathematical_value([4.,-2.,100.],r,i)==pytest.approx(0.)
    assert c.mathematical_value([2.,-2.,0.],r,i)==pytest.approx(math.pi)
    assert c.mathematical_value([3.,-1.],r,i)==pytest.approx(math.pi/2)
    shifted=i|{'center':[13.,-7.,80.],'side':[15.,-7.,-99.]}
    assert c.mathematical_value([14.,-7.,1.],r,shifted)==pytest.approx(0.)
    rotated=i|{'q':[math.sqrt(.5),0.,0.,math.sqrt(.5)],'side':[3.,0.,-9.]}
    assert c.mathematical_value([3.,-1.,4.],r,rotated)==pytest.approx(0.)
    assert c.mathematical_value([4.,-2.,4.],r,rotated)==pytest.approx(math.pi/2)
    assert c.mathematical_value([4.,-2.,4.],r,i|{'q':[-1.,0.,0.,0.]})==pytest.approx(0.)
    assert c.mathematical_value([4.,-2.,4.],r|{'quaternion_order':'xyzw'},i|{'q':[0.,0.,0.,1.]})==pytest.approx(0.)
    assert c.mathematical_value([2.,-2.,0.],r,i|{'side':[1.,-2.]})==pytest.approx(0.)


@pytest.mark.parametrize('altered',[{'q':[0.,0.,0.,0.]},{'extent':[1.,1.,2.]},
    {'extent':[0.,2.,3.]},{'extent':[.1,-2.,3.]},{'side':[3.,0.,0.]},
    {'center':[float('nan'),0.,0.]},{'q':[1.,0.,0.]},
    {'q':[math.sqrt(.5),0.,math.sqrt(.5),0.]}])
def test_ambiguous_or_invalid_reference_cannot_certify(altered):
    with pytest.raises(ValueError):c.mathematical_value([4.,-2.,0.],rule(),inputs()|altered)


def test_zero_planar_displacement_and_implicit_bindings_are_unsupported():
    assert c.mathematical_value([3.,-2.,0.],rule(),inputs()) is None
    for field in ['center_path','quaternion_path','extent_path','side_reference_path','quaternion_order','axis']:
        s=spec();del s['checks'][0][field]
        with pytest.raises(ValueError):c.validate_spec(s,['train'])
    s=spec();s['checks'][0]['axis']='guessed';
    with pytest.raises(ValueError):c.validate_spec(s,['train'])


PROGRAM='''import numpy as np
from scipy.spatial.transform import Rotation

def assess(inputs, output, context):
    p=np.asarray(output,dtype=float)
    center=np.asarray(inputs['center'],dtype=float)
    q=np.asarray(inputs['q'],dtype=float)
    n=Rotation.from_quat(q[[1,2,3,0]]).as_matrix()[:2,int(np.argmin(inputs['extent']))]
    n=n/np.linalg.norm(n)
    if np.dot(np.asarray(inputs['side'])[:2]-center[:2],n)<0:n=-n
    delta=p[:2]-center[:2]
    angle=float(np.arccos(np.clip(np.dot(delta/np.linalg.norm(delta),n),-1,1)))
    return {'status':'pass','probability_success':None,'metrics':{'alignment_angle':angle}}
'''


def test_independent_certification_rejects_constant_frame_and_yaw_cheats(tmp_path):
    source=tmp_path/'critic.py';runner=FastRunner(resolve_method({}));i=inputs();snapshot=copy.deepcopy(i)
    data={'cases':[{'id':'train','inputs':encode(i),'output':encode([4.,-1.,.8]),
          'input_replayable':True,'output_replayable':True}],'executions':[]}
    original_data=copy.deepcopy(data)
    source.write_text(PROGRAM);good=c.inspect_critic(source,spec(),data,runner)
    assert good['usable'] and good['verified_metrics']==['alignment_angle']
    assert any(x['kind']=='rotated_reference_control' for x in good['checks'])
    assert any(x['kind']=='yaw_invariance_control' for x in good['checks'])
    assert i==snapshot and data==original_data
    assert any(x['kind']=='opposite_side_reference_control' for x in good['checks'])
    assert any(x['kind']=='minimum_axis_reference_control' for x in good['checks'])
    for bad in [PROGRAM.replace('angle=float(np.arccos(np.clip(np.dot(delta/np.linalg.norm(delta),n),-1,1)))','angle=0.'),
                PROGRAM.replace("n=Rotation.from_quat(q[[1,2,3,0]]).as_matrix()[:2,int(np.argmin(inputs['extent']))]",'n=np.array([1.,0.])'),
                PROGRAM.replace('delta=p[:2]-center[:2]','delta=p[:2]-center[:2]+p[2]'),
                PROGRAM.replace("if np.dot(np.asarray(inputs['side'])[:2]-center[:2],n)<0:n=-n",'if False:n=-n'),
                PROGRAM.replace("int(np.argmin(inputs['extent']))",'0')]:
        source.write_text(bad);result=c.inspect_critic(source,spec(),data,runner)
        assert not result['verified_metrics']


@pytest.mark.parametrize("constructor",[list,tuple,np.array])
def test_controls_preserve_output_container_and_nested_path(constructor):
    pose=constructor([4.,-1.,.8]);r=rule()|{'path':['pose']}
    controls=c.planar_obb_controls({'pose':pose},inputs(),r)
    assert all(isinstance(out['pose'],type(pose)) for _,out,_ in controls)
