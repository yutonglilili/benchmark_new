"""General carry fallback still uses the collision planner and measured state."""
import ast
import math
from pathlib import Path

import numpy as np
import pytest
from scipy.spatial.transform import Rotation

from scripts.manual.build_combo28_retreat_candidate import patch_program as fold_first
from scripts.manual.build_combo_fixed_carriage_carry_candidate import patch_program

ROOT=Path(__file__).resolve().parents[2]


def run(mode,source='apple'):
    code=(Path('/data-training/lyt/manual_code_archives/20261025_manual_code_cleanup/project_combo_skill_formal/task_25.py')).read_text()
    code=patch_program(fold_first(code,fold_first=True,skip_source_retreat=True,carry_forward_m=.25))
    names={'combo_fixed_carriage_carry','combo_compact_carry_arm_only','combo_compact_carry'}
    functions=[n for n in ast.parse(code).body if isinstance(n,ast.FunctionDef)and n.name in names]
    assert len(functions)==3
    state=[np.array([.35,.23,.9]),np.array([0.,0.,0.,1.])];calls=[]
    def move(target,**kwargs):
        fixed=kwargs.get('allow_lift',True)is False
        calls.append('fixed'if fixed else'coupled')
        if fixed and mode=='partial':state[0]+=.5*(np.asarray(target[0])-state[0])
        if (fixed and mode=='fixed_success')or(not fixed and mode=='coupled_success'):
            state[0]=np.asarray(target[0]).copy()
            return True
        return fixed and mode=='false_report'
    scope=dict(np=np,math=math,Rotation=Rotation,_log=lambda message:None,
        get_robot_position=lambda:(np.zeros(3),None,0.),
        get_current_eef_pose=lambda **kwargs:(state[0].copy(),state[1].copy()),
        check_object_in_hand=lambda **kwargs:not(mode=='drop'and'fixed'in calls),
        move_hand=move)
    exec(compile(ast.Module(functions,[]),'<actual-carry-functions>','exec'),scope)
    held=dict(arm=0,source_geometry=dict(name=source))
    result=scope['combo_compact_carry'](held)
    return result,calls,held


@pytest.mark.parametrize('source',['apple','biscuit box'])
def test_existing_fixed_planner_recovery_is_available_to_both_sources(source):
    result,calls,held=run('fixed_success',source)
    assert result is True and calls==['coupled','fixed']
    assert held['carry_posture_fixed']is True


def test_successful_coupled_plan_does_not_add_extra_calls():
    result,calls,_=run('coupled_success')
    assert result is True and calls==['coupled']


@pytest.mark.parametrize('mode',['partial','drop','false_report','both_rejected'])
def test_unverified_fixed_motion_cannot_pass_strict_carry_gate(mode):
    result,calls,_=run(mode)
    assert result is False and calls==['coupled','fixed']
