from pathlib import Path
import math
import numpy as np
import pytest
from scipy.spatial.transform import Rotation


def make_scope(mode):
    state={'position':np.array([.36,.25,1.17]),'q':np.array([0.,0.,0.,1.]),'calls':[],'contact':True}
    def move(pose,**kwargs):
        before=Rotation.from_quat(state['q'])
        target=Rotation.from_quat(pose[1])
        state['calls'].append((before.inv()*target).magnitude())
        first=len(state['calls'])==1
        if mode=='blocked':return False
        if first and mode in ('partial','lost','large_drift'):
            delta=before.inv()*target
            partial=before*Rotation.from_rotvec(delta.as_rotvec()*.85)
            state['q']=partial.as_quat()
            state['position']=np.asarray(pose[0])+[0.,0.,.036 if mode!='large_drift'else .041]
            if mode=='lost':state['contact']=False
            return False
        state.update(position=np.asarray(pose[0]).copy(),q=np.asarray(pose[1]).copy())
        return True
    scope=dict(np=np,math=math,Rotation=Rotation,GUIDANCE31_PREVIOUS_CARRY=lambda held:True,
        check_object_in_hand=lambda arm:state['contact']and arm==0,
        get_current_eef_pose=lambda **kw:(state['position'].copy(),state['q'].copy()),
        get_robot_position=lambda:(np.zeros(3),None,0.),move_hand=move)
    exec((Path(__file__).resolve().parents[2]/'scripts/manual/combo31_incremental_transport_public.py').read_text(),scope)
    return scope,state


def test_large_wrist_rotation_is_split_into_at_most_thirty_degree_plans():
    scope,state=make_scope('success')
    assert scope['guidance31_vertical_carry'](dict(index='public_side_edge',arm=0))
    assert len(state['calls'])==3
    assert max(state['calls'])<=math.radians(30.00001)
    np.testing.assert_allclose(Rotation.from_quat(state['q']).apply([1.,0.,0.]),[0.,0.,1.],atol=1e-8)


def test_measured_partial_rotation_can_finish_with_one_public_replan():
    scope,state=make_scope('partial')
    assert scope['guidance31_vertical_carry'](dict(index='public_side_edge',arm=0))
    assert len(state['calls'])==4


@pytest.mark.parametrize('mode',['blocked','lost','large_drift'])
def test_no_replanning_without_bounded_contact_and_actual_progress(mode):
    scope,state=make_scope(mode)
    assert not scope['guidance31_vertical_carry'](dict(index='public_side_edge',arm=0))
    assert len(state['calls'])==1
