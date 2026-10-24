import ast
from pathlib import Path
import numpy as np
import pytest

from scripts.manual.build_combo27_nearer_candidate import patch_extraction_reserve


def policy_functions(distance=.15):
    path=Path('/data-training/lyt/manual_code_archives/20261025_manual_code_cleanup/project_combo_skill_formal/task_27.py')
    code=patch_extraction_reserve(path.read_text(),distance)
    nodes=[n for n in ast.parse(code).body if isinstance(n,ast.FunctionDef)
           and n.name in {'combo27_extraction_profile','_fixed_lift_grasp_attempt'}]
    return compile(ast.Module(body=nodes,type_ignores=[]),'extraction_candidate','exec')


@pytest.mark.parametrize('distance',[.10,.15,.20])
def test_working_height_and_extraction_share_the_same_reserve(distance):
    scope={};exec(policy_functions(distance),scope)
    travel,working=scope['combo27_extraction_profile']('banana')
    assert travel==distance and working+travel<=.45
    assert working+travel<=.46  # Existing public policy lift helper upper bound.
    assert scope['combo27_extraction_profile']('Red Bull can')==(.10,.34)


@pytest.mark.parametrize('height,expected_phase,ik_called',[
    (.34,'no_carriage_lift_reserve',False),
    (.29,'fixed_lift_screen',True),
])
def test_measured_reserve_rejection_happens_before_gripper_or_arm_motion(height,expected_phase,ik_called):
    calls=[]
    def ik(*args,**kwargs):
        calls.append('ik');raise RuntimeError('stop_at_read_only_screen')
    scope=dict(np=np,get_current_joint_positions=lambda:[0.,0.,0.,height],solve_ik=ik)
    exec(policy_functions(),scope)
    held,result=scope['_fixed_lift_grasp_attempt']((None,None),(None,None),'banana',0,None)
    assert held is None and result['failure_phase']==expected_phase
    assert bool(calls)==ik_called


@pytest.mark.parametrize('distance',[float('nan'),float('inf'),.05,.30])
def test_invalid_extraction_is_rejected_before_candidate_is_written(distance):
    with pytest.raises(ValueError):policy_functions(distance)
