import ast
import math
from pathlib import Path
import numpy as np
import pytest
from scipy.spatial.transform import Rotation

from scripts.manual.build_combo25_arm_withdraw_candidate import patch_program


@pytest.mark.parametrize('mode,expected,fallback',[
    ('reached',True,False),('dropped',False,False),('partial',False,False),
    ('rotated',False,False),('rejected',True,True),('timeout_partial',False,False),
    ('free_carriage',True,False),('partial_coupled',False,False),
])
def test_arm_extraction_checks_pose_and_contact_before_base_fallback(mode,expected,fallback):
    source=Path('/data-training/lyt/manual_code_archives/20261025_manual_code_cleanup/project_combo_skill_formal/task_25.py')
    coupled=mode in ('free_carriage','partial_coupled')
    code=patch_program(source.read_text(),allow_carriage=coupled)
    node=next(n for n in ast.parse(code).body if isinstance(n,ast.FunctionDef)
              and n.name=='combo_withdraw_drawer_payload')
    initial=np.array([.5,0.,.5]);state={'pose':initial.copy(),'q':np.array([0.,0.,0.,1.]),'moved':False,'fallback':False,'allow_lift_calls':[]}
    def move(target,**kwargs):
        state['allow_lift_calls'].append(kwargs['allow_lift'])
        if not coupled:assert kwargs['allow_lift'] is False
        goal,q=target;state['moved']=True
        if mode in ('reached','dropped'):state['pose']=np.asarray(goal)
        elif mode in ('partial','timeout_partial','partial_coupled'):state['pose']=initial+[-.05,0.,0.]
        elif mode=='rotated':state['q']=Rotation.from_euler('z',10,degrees=True).as_quat()
        elif mode=='free_carriage'and kwargs['allow_lift']:state['pose']=np.asarray(goal)
        if mode=='timeout_partial':raise TimeoutError('interrupted')
        return mode=='reached'
    def base(*args,**kwargs):state['fallback']=True;return True
    scope=dict(np=np,math=math,Rotation=Rotation,
        check_object_in_hand=lambda **kwargs:not(mode=='dropped'and state['moved']),
        get_robot_position=lambda:([0.,0.,0.],None,0.),
        get_current_eef_pose=lambda **kwargs:(state['pose'].copy(),state['q'].copy()),
        normalize_xy=lambda v:np.r_[np.asarray(v)[:2]/np.linalg.norm(np.asarray(v)[:2]),0.],
        move_hand=move,move_tcp_with_checked_base=base,to_wxyz=lambda q:q,_log=lambda text:None)
    exec(compile(ast.Module(body=[node],type_ignores=[]),'withdraw_candidate','exec'),scope)
    fixture={'points':np.array([[.4,-.1,.5],[.4,.1,.5],[.6,-.1,.7],[.6,.1,.7]])}
    source={'points':np.array([[.48,-.02,.48],[.48,.02,.48],[.52,-.02,.52],[.52,.02,.52]])}
    assert scope['combo_withdraw_drawer_payload']({'arm':0},source,fixture) is expected
    assert state['fallback'] is fallback
    if mode=='free_carriage':assert state['allow_lift_calls']==[False,True]
    if mode=='partial_coupled':assert state['allow_lift_calls']==[False]
