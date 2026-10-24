"""Do not confuse lack of progress, rotation progress and completed approach."""
import ast
import math
from pathlib import Path
import numpy as np
from scipy.spatial.transform import Rotation
from scripts.manual.build_combo_contact_stall_candidate import patch_program

ROOT=Path(__file__).resolve().parents[2]

def run(pose,*,reached=False,available=True,target=(.1,0.,0.)):
    original=(Path('/data-training/lyt/manual_code_archives/20261025_manual_code_cleanup/project_combo_skill_formal/task_32.py')).read_text()
    tree=ast.parse(patch_program(original))
    function=next(n for n in tree.body if isinstance(n,ast.FunctionDef)
        and n.name=='move_grasp_contact_with_feedback')
    commands=[];fallback=[]
    def command(goal,**kwargs):
        commands.append(kwargs)
        return reached
    def fall(*args,**kwargs):
        fallback.append(kwargs)
        return 'original_fallback'
    scope=dict(np=np,math=math,Rotation=Rotation,have=lambda name:available,
        solve_ik=lambda *args,**kwargs:np.zeros(20),
        get_current_joint_positions=lambda:np.zeros(20),
        get_current_eef_pose=lambda **kwargs:pose(len(commands)),
        move_to_joint_positions=command,to_xyzw=lambda q:np.asarray(q)[[1,2,3,0]],
        try_move_to=fall,_log=lambda *args:None)
    exec(compile(ast.Module([function],[]),'approach-helper','exec'),scope)
    result=scope['move_grasp_contact_with_feedback'](target,[1.,0.,0.,0.],0)
    return result,commands,fallback

def test_stationary_unreached_target_ends_as_failure_before_full_retry_budget():
    result,commands,_=run(lambda n:([0.,0.,0.],[0.,0.,0.,1.]))
    assert result is False and len(commands)==3

def test_meaningful_position_progress_keeps_original_budget():
    result,commands,_=run(lambda n:([.005*n,0.,0.],[0.,0.,0.,1.]))
    assert result is False and len(commands)==7

def test_rotating_wrist_is_not_a_stall_even_with_stationary_position():
    result,commands,_=run(lambda n:([0.,0.,0.],Rotation.from_euler('z',30.-2*n,degrees=True).as_quat()))
    assert result is False and len(commands)==7

def test_pose_gate_still_confirms_pose_when_joint_tool_reports_false():
    result,commands,_=run(lambda n:([.1,0.,0.],[0.,0.,0.,1.]))
    assert result is True and len(commands)==2 and commands[-1]['max_steps']==3

def test_joint_true_cannot_override_failed_tcp_gate():
    result,commands,_=run(lambda n:([0.,0.,0.],[0.,0.,0.,1.]),reached=True)
    assert result is False and len(commands)==3

def test_missing_feedback_keeps_original_fallback():
    result,commands,fallback=run(lambda n:None,available=False)
    assert result=='original_fallback' and not commands
    assert fallback==[dict(arm=0,max_steps=80,include_lift=False)]

def test_nonfinite_target_cannot_execute_motion():
    result,commands,_=run(lambda n:None,target=(np.nan,0.,0.))
    assert result is False and not commands
