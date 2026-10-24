import ast
import math
from pathlib import Path

import numpy as np
import pytest
from scipy.spatial.transform import Rotation

from scripts.manual.build_combo_pose_wait_candidate import patch_program


def run(*,early=True,angle=0.,max_steps=160,feedback=True,offset=None):
    source=Path('/data-training/lyt/manual_code_archives/20261025_manual_code_cleanup/project_combo_skill_formal/task_27.py')
    code=patch_program(source.read_text())
    function=next(n for n in ast.parse(code).body if isinstance(n,ast.FunctionDef)and n.name=='move_to')
    calls=[]
    target=np.array([.2,.1,.8])
    def execute(joints,**kwargs):
        calls.append(kwargs)
        return False
    def pose(arm):
        first=len(calls)==1 and calls[0]['max_steps']==16
        return (target if early or not first else target+[.1,0.,0.],
            Rotation.from_euler('z',angle if first else 0.,degrees=True).as_quat())
    scope=dict(np=np,math=math,Rotation=Rotation,ARM_PRIMARY=0,
        solve_ik=lambda *args,**kwargs:np.zeros(20),
        move_to_joint_positions=execute,get_current_eef_pose=pose,
        have=lambda name:feedback,to_xyzw=lambda q:np.asarray(q)[[1,2,3,0]],
        _log=lambda text:None)
    exec(compile(ast.Module([function],[]),'manual_pose_wrapper','exec'),scope)
    result=scope['move_to'](target,[1.,0.,0.,0.],max_steps=max_steps,offset=offset)
    return result,calls


def test_original_tcp_gate_can_finish_after_short_probe():
    result,calls=run()
    assert result and calls==[dict(max_steps=16,settle_steps=3)]


@pytest.mark.parametrize('options',[dict(early=False),dict(angle=8.)])
def test_unmet_pose_or_orientation_uses_remaining_original_budget(options):
    result,calls=run(**options)
    assert result and calls==[dict(max_steps=16,settle_steps=3),dict(max_steps=144,settle_steps=12)]
    assert sum(c['max_steps']for c in calls)==160


@pytest.mark.parametrize('options,expected',[
    (dict(max_steps=12),True),(dict(offset=np.zeros(3)),True),(dict(feedback=False),False)])
def test_short_offset_or_no_feedback_commands_keep_original_path(options,expected):
    result,calls=run(**options)
    assert result is expected and len(calls)==1
    assert calls[0]==dict(max_steps=options.get('max_steps',160),settle_steps=12)
