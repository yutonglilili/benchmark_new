from pathlib import Path
import ast,math
import numpy as np
import pytest
from scipy.spatial.transform import Rotation


@pytest.mark.parametrize('arm',[0,1])
@pytest.mark.parametrize('mode',['balance','centred','unilateral','missed_motion','contact_lost'])
def test_public_finger_balance_is_small_checked_and_uses_selected_hand(arm,mode):
    code=(Path(__file__).resolve().parents[2]/'scripts/manual/combo_user_guidance_public.py').read_text();node=next(n for n in ast.walk(ast.parse(code))if isinstance(n,ast.FunctionDef)and n.name=='balance_pinched_bar')
    q=Rotation.from_euler('z',90,degrees=True).as_quat();j=np.zeros(20);j[16:]=.011
    j[16+2*arm:18+2*arm]=[.011,.011]if mode=='centred'else[0.,.022]if mode=='unilateral'else[.006,.016]
    state={'j':j,'tcp':np.array([.6,.1,1.]),'held':True};calls=[]
    def move(target,quaternion,**kw):
        calls.append((target.copy(),kw))
        if mode!='missed_motion':state['tcp']=target.copy()
        state['j'][16+2*arm:18+2*arm]=.011
        if mode=='contact_lost':state['held']=False
        return False # Measured endpoint/contact decide, not a return shortcut.
    scope=dict(np=np,math=math,Rotation=Rotation,
        get_current_joint_positions=lambda:state['j'].copy(),
        get_current_eef_pose=lambda **kw:(state['tcp'].copy(),q),
        check_object_in_hand=lambda **kw:state['held'],try_move_to=move,
        to_wxyz=lambda quat:np.asarray(quat)[[3,0,1,2]])
    exec(ast.get_source_segment(code,node),scope)
    assert scope['balance_pinched_bar'](arm)==(mode in('balance','centred'))
    if mode in('centred','unilateral'):assert not calls
    else:
        assert len(calls)==1
        np.testing.assert_allclose(calls[0][0],[.605,.1,1.],atol=1e-10)
        assert calls[0][1]['arm']==arm and calls[0][1]['include_lift']is False
