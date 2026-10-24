"""Check extraction ordering and failure handling at the actual policy function."""
import ast
import math
from pathlib import Path
import numpy as np
import pytest
from scipy.spatial.transform import Rotation
from scripts.manual.build_combo_drawer_retrace_candidate import patch_program

ROOT=Path(__file__).resolve().parents[2]

def run(name,lip,retrace_ok=True):
    original=(Path('/data-training/lyt/manual_code_archives/20261025_manual_code_cleanup/project_combo_skill_formal/task_32.py')).read_text()
    tree=ast.parse(patch_program(original))
    function=next(node for node in tree.body if isinstance(node,ast.FunctionDef)
        and node.name=='combo_drawer_snack_grasp')
    source=dict(position=np.array([1.,0.,.82]),points=np.array([
        [x,y,z]for x in (.97,1.03)for y in (-.02,.02)for z in (.80,.82)]))
    fixture=dict(points=np.array([[x,y,z]for x in (.8,1.1)
        for y in (-.2,.2)for z in (.7,.9 if lip else .75)]))
    actions=[];state=dict(tcp=np.array([.5,0.,.9]),q=np.array([0.,0.,0.,1.]))
    def move(target,**kwargs):
        actions.append('pregrasp');state.update(tcp=target[0],q=target[1]);return True
    def contact(target,q,arm):
        actions.append('contact');state.update(tcp=target,q=np.array(q)[[1,2,3,0]]);return True
    def retrace(*args):actions.append('retrace');return retrace_ok
    def withdraw(*args):actions.append('withdraw');return True
    def lift(**kwargs):actions.append('lift');return True
    def rotate(q,axis,angle):
        r=Rotation.from_rotvec(np.asarray(axis)*angle)*Rotation.from_quat(np.asarray(q)[[1,2,3,0]])
        return r.as_quat()[[3,0,1,2]]
    scope=dict(np=np,math=math,Rotation=Rotation,combo_grasp_geometry=lambda name:source,
        combo_query=lambda name:source,geometry_of=lambda name:fixture,
        get_robot_position=lambda:(np.zeros(3),None,0.),
        normalize_xy=lambda v:np.r_[np.asarray(v)/np.linalg.norm(v),0.],
        rotate_wxyz=rotate,horizontal_wxyz=lambda f:np.array([1.,0.,0.,0.]),
        _approach_vector=lambda q:Rotation.from_quat(np.asarray(q)[[1,2,3,0]]).apply([1.,0.,0.]),
        to_xyzw=lambda q:np.asarray(q)[[1,2,3,0]],to_wxyz=lambda q:np.asarray(q)[[3,0,1,2]],
        open_gripper=lambda **kwargs:None,move_hand=move,
        move_grasp_contact_with_feedback=contact,check_object_in_hand=lambda **kwargs:True,
        close_gripper=lambda **kwargs:True,get_current_eef_pose=lambda **kwargs:(state['tcp'],state['q']),
        combo_retrace_drawer_entry=retrace,combo_withdraw_drawer_payload=withdraw,lift_arm=lift)
    exec(compile(ast.Module([function],[]),'drawer-grasp-function','exec'),scope)
    result=scope['combo_drawer_snack_grasp'](0,name)
    return result,actions

@pytest.mark.parametrize('name,lip,expected_retrace',[
    ('snack container',True,True),('snack container',False,False),('apple',False,True)])
def test_pitched_lip_entry_is_reversed_before_withdrawal(name,lip,expected_retrace):
    result,actions=run(name,lip)
    assert result is not None and result['drawer_withdrawn']
    assert ('retrace'in actions)==expected_retrace
    if expected_retrace:assert actions.index('retrace')<actions.index('withdraw')<actions.index('lift')

def test_failed_retrace_does_not_start_horizontal_pull_or_lift():
    result,actions=run('snack container',True,retrace_ok=False)
    assert result is None
    assert 'retrace'in actions and 'withdraw'not in actions and 'lift'not in actions
