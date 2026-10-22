from pathlib import Path
import math
import numpy as np
import pytest
from scipy.spatial.transform import Rotation


def invoke(mode='success'):
    state={'position':np.array([5.032,-.497,.958]),'q':np.array([0.,.536,0.,.844]),'calls':[]}
    state['q']/=np.linalg.norm(state['q'])
    def move(pose,**kwargs):
        state['calls'].append((np.asarray(pose[0]).copy(),kwargs))
        if mode=='blocked':return False
        state['position']=np.asarray(pose[0]).copy()
        if mode=='drift':state['position'][0]+=.016
        return True
    scope=dict(math=math,np=np,Rotation=Rotation,
        check_object_in_hand=lambda **kw:mode=='held',
        get_current_eef_pose=lambda **kw:(state['position'].copy(),state['q'].copy()),
        move_hand=move)
    exec((Path(__file__).resolve().parents[2]/'scripts/manual/combo27_checked_retreat_public.py').read_text(),scope)
    result=scope['guidance27_empty_retreat'](0,np.array([5.032,-.497,1.058]))
    return result,state


def test_released_can_retreat_uses_small_planned_vertical_steps():
    result,state=invoke()
    assert result and len(state['calls'])==3
    np.testing.assert_allclose([x[0][:2]for x in state['calls']],[[5.032,-.497]]*3)
    assert max(np.diff([.958]+[x[0][2]for x in state['calls']]))<=.034
    assert all(x[1]['allow_lift']for x in state['calls'])


@pytest.mark.parametrize('mode,calls',[('blocked',1),('drift',1),('held',0)])
def test_blocked_or_unverified_retreat_stops_without_joint_fallback(mode,calls):
    result,state=invoke(mode)
    assert not result and len(state['calls'])==calls
