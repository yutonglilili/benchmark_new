"""Confirmed early progress may use, but never exceed, the existing final gate."""
import ast
import math
from pathlib import Path

import numpy as np
import pytest
from scipy.spatial.transform import Rotation

from scripts.manual.build_combo33_wrist_confirmation_candidate import patch_program

ROOT=Path(__file__).resolve().parents[2]


def scenario(errors, *, drop=False, angle=0.):
    original=(Path('/data-training/lyt/manual_code_archives/20261025_manual_code_cleanup/project_combo_skill_formal/task_33.py')).read_text()
    tree=ast.parse(patch_program(original))
    function=next(n for n in tree.body if isinstance(n,ast.FunctionDef)and n.name=='_validated_green_move_held_wrist_with_feedback')
    calls=[]
    def pose(**kwargs):
        index=min(max(0,len(calls)-1),len(errors)-1)
        return np.array([errors[index],0.,0.]),Rotation.from_euler('z',angle,degrees=True).as_quat()
    def move(joints,*,max_steps,settle_steps):
        calls.append(max_steps)
        return False
    scope=dict(np=np,math=math,Rotation=Rotation,
        _validated_green_have=lambda name:True,
        _validated_green_to_xyzw=lambda q:np.asarray(q)[[1,2,3,0]],
        _validated_green__log=lambda message:None,
        check_object_in_hand=lambda **kwargs:not(drop and calls),
        solve_ik=lambda *args,**kwargs:np.zeros(20),
        get_current_eef_pose=pose,get_current_joint_positions=lambda:np.zeros(20),
        move_to_joint_positions=move)
    exec(compile(ast.Module([function],[]),'<candidate-wrist-feedback>','exec'),scope)
    return scope['_validated_green_move_held_wrist_with_feedback'],calls


def test_green_pose_inside_final_gate_confirms_with_short_command():
    function,calls=scenario([.010,.010])
    assert function(np.zeros(3),[1.,0.,0.,0.],0,early_angle_degrees=7.,early_position_m=.015)
    assert calls==[8,3]


def test_default_other_callers_still_use_original_tight_early_gate():
    function,calls=scenario([.010,.010])
    assert function(np.zeros(3),[1.,0.,0.,0.],0)
    assert calls==[8,32]


def test_outside_original_final_gate_cannot_pass():
    function,calls=scenario([.016,.016])
    assert not function(np.zeros(3),[1.,0.,0.,0.],0,early_position_m=.015)
    assert calls==[8,32]


def test_confirmation_drift_uses_remaining_budget_instead_of_claiming_success():
    function,calls=scenario([.010,.016,.010])
    assert function(np.zeros(3),[1.,0.,0.,0.],0,early_position_m=.015)
    assert calls==[8,3,29]


def test_contact_loss_stops_before_confirmation():
    function,calls=scenario([.010],drop=True)
    assert not function(np.zeros(3),[1.,0.,0.,0.],0,early_position_m=.015)
    assert calls==[8]


@pytest.mark.parametrize('threshold',[-.001,0.,.016,float('nan'),float('inf')])
def test_invalid_or_looser_than_final_early_gate_does_not_move(threshold):
    function,calls=scenario([.010])
    assert not function(np.zeros(3),[1.,0.,0.,0.],0,early_position_m=threshold)
    assert calls==[]


def test_angle_outside_existing_final_gate_is_not_accepted():
    function,calls=scenario([.010,.010],angle=8.)
    assert not function(np.zeros(3),[1.,0.,0.,0.],0,early_angle_degrees=7.,early_position_m=.015)
    assert calls==[8,32]
